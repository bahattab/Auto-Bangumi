import asyncio
import hashlib
import logging
import os
import shutil
from typing import ClassVar

import httpx2

from module.database import Database
from module.database.aria2 import Aria2RenameIntent
from module.downloader.base import (
    AddResult,
    DownloaderCapabilities,
    RenameOutcome,
    RenameResult,
)

logger = logging.getLogger(__name__)

# Default timeout (s) per JSON-RPC call; probes during auth() pass a shorter one.
_DEFAULT_CALL_TIMEOUT = 10.0

# Maps qBittorrent-style status_filter -> set of aria2 statuses. Unknown values other
# than None (no filter) are treated as "no filter" rather than returning an empty list.
_STATUS_FILTER_MAP: dict[str, set[str]] = {
    "completed": {"complete"},
    "downloading": {"active"},
    "active": {"active"},
    "paused": {"paused"},
    "errored": {"error"},
}


def _map_qb_state(aria2_status: str, finished: bool) -> str:
    """aria2 status -> qB state vocabulary. The WebUI status badges/labels only know
    qB values; passing aria2 words through would show raw untranslated strings."""
    if aria2_status == "active":
        return "uploading" if finished else "downloading"
    if aria2_status == "waiting":
        return "queuedUP" if finished else "queuedDL"
    if aria2_status == "paused":
        return "pausedUP" if finished else "pausedDL"
    if aria2_status == "complete":
        return "pausedUP"
    if aria2_status in ("error", "removed"):
        return "error"
    return aria2_status


class Aria2RpcError(Exception):
    """Business error from aria2 JSON-RPC (the server got the request but refused)."""

    def __init__(self, code: int | None, message: str):
        self.code = code
        self.message = message
        super().__init__(f"aria2 RPC error {code}: {message}")


class Aria2ConnectionError(Exception):
    """No valid response from the aria2 server (network / timeout / JSON parse)."""


class Aria2Downloader:
    # aria2 exposes real query/rename/management over JSON-RPC (tellActive/tellFiles/
    # changeOption etc.), only lacking qBittorrent's native RSS rules, so
    # can_rss_rules stays False and the rest are True per actual support.
    capabilities: ClassVar[DownloaderCapabilities] = DownloaderCapabilities(
        can_query=True,
        can_rename=True,
        can_manage=True,
        can_rss_rules=False,
    )

    def __init__(self, host: str, username: str, password: str, instance_id: str):
        self.host = host
        # gid is unique only within an aria2 instance; local mapping is per instance id
        self.instance_id = instance_id
        self.secret = password
        self._client: httpx2.AsyncClient | None = None
        self._authed = False
        self._rpc_url = f"{host}/jsonrpc"
        self._id = 0

    async def _call(
        self,
        method: str,
        params: list | None = None,
        timeout: float = _DEFAULT_CALL_TIMEOUT,
    ):
        assert self._client is not None, "Aria2Downloader.auth() must run first"
        self._id += 1
        full_params = [f"token:{self.secret}"] + (params or [])
        payload = {
            "jsonrpc": "2.0",
            "id": self._id,
            "method": f"aria2.{method}",
            "params": full_params,
        }
        try:
            resp = await self._client.post(self._rpc_url, json=payload, timeout=timeout)
        except httpx2.TimeoutException as e:
            raise Aria2ConnectionError(f"aria2 RPC '{method}' timed out: {e}") from e
        except httpx2.RequestError as e:
            raise Aria2ConnectionError(
                f"aria2 RPC '{method}' request failed: {e}"
            ) from e
        try:
            result = resp.json()
        except ValueError as e:
            raise Aria2ConnectionError(
                f"aria2 RPC '{method}' returned invalid JSON: {e}"
            ) from e
        if "error" in result:
            err = result["error"] or {}
            raise Aria2RpcError(err.get("code"), err.get("message", str(err)))
        return result.get("result")

    async def auth(self, retry: int = 3) -> bool:
        if self._client is not None and self._authed:
            return True
        if self._client is None:
            self._client = httpx2.AsyncClient(
                timeout=httpx2.Timeout(connect=3.1, read=10.0, write=10.0, pool=10.0)
            )
        times = 0
        while times < retry:
            try:
                await self._call("getVersion")
                self._authed = True
                return True
            except (Aria2RpcError, Aria2ConnectionError) as e:
                logger.warning(
                    f"Can't login Aria2 Server {self.host}, retry in 5 seconds. Error: {e}"
                )
                await asyncio.sleep(5)
                times += 1
        return False

    async def logout(self) -> None:
        self._authed = False
        if self._client:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_hashes(hashes: str | list[str] | tuple[str, ...]) -> list[str]:
        if isinstance(hashes, (list, tuple)):
            return list(hashes)
        return hashes.split("|") if "|" in hashes else [hashes]

    @staticmethod
    def _parse_bangumi_id_from_tag(tags: str | None) -> int | None:
        """Parse bangumi_id from an 'ab:<id>' tag/tags (same convention as Renamer)."""
        if not tags:
            return None
        for tag in tags.split(","):
            tag = tag.strip()
            if tag.startswith("ab:"):
                try:
                    return int(tag[3:])
                except ValueError:
                    pass
        return None

    @staticmethod
    def _is_duplicate_error(e: Aria2RpcError) -> bool:
        msg = e.message.lower()
        return "already" in msg or "duplicate" in msg

    @staticmethod
    def _is_not_found_error(e: Aria2RpcError) -> bool:
        msg = e.message.lower()
        return "not found" in msg or "is not found" in msg

    @staticmethod
    def _extract_name(download: dict) -> str:
        bt_info = (download.get("bittorrent") or {}).get("info") or {}
        if bt_info.get("name"):
            return bt_info["name"]
        files = download.get("files") or []
        if files and files[0].get("path"):
            return os.path.basename(files[0]["path"])
        return download.get("gid", "")

    @staticmethod
    def _extract_followed_by_gid(status: dict | None) -> str | None:
        if not isinstance(status, dict):
            return None
        followed_by = (status or {}).get("followedBy") or []
        if isinstance(followed_by, list) and followed_by:
            return str(followed_by[0])
        return None

    @staticmethod
    def _translate_renamed_path(path: str, renamed_paths: dict[str, str]) -> str:
        seen = set()
        while path in renamed_paths and path not in seen:
            seen.add(path)
            path = renamed_paths[path]
        return path

    @staticmethod
    def _move_file(old_abs: str, new_abs: str) -> None:
        """Move one file; refuse to overwrite if the target exists and is another file.

        If a multi-file torrent maps several files to one name, overwriting would
        destroy an already renamed file, so block it explicitly.
        """
        if (
            os.path.exists(old_abs)
            and os.path.exists(new_abs)
            and os.path.samefile(old_abs, new_abs)
        ):
            return
        if os.path.exists(new_abs) and not (
            os.path.exists(old_abs) and os.path.samefile(old_abs, new_abs)
        ):
            raise FileExistsError(f"destination already exists: {new_abs}")
        os.makedirs(os.path.dirname(new_abs), exist_ok=True)
        shutil.move(old_abs, new_abs)

    @staticmethod
    def _rename_intent(
        old_path: str, new_path: str, source_stat: os.stat_result
    ) -> Aria2RenameIntent:
        return Aria2RenameIntent(
            old_path=old_path,
            new_path=new_path,
            st_dev=source_stat.st_dev,
            st_ino=source_stat.st_ino,
            st_size=source_stat.st_size,
            st_mtime_ns=source_stat.st_mtime_ns,
        )

    @staticmethod
    def _intent_matches_stat(
        intent: Aria2RenameIntent, target_stat: os.stat_result
    ) -> bool:
        return (
            intent.st_dev == target_stat.st_dev
            and intent.st_ino == target_stat.st_ino
            and intent.st_size == target_stat.st_size
            and intent.st_mtime_ns == target_stat.st_mtime_ns
        )

    @staticmethod
    def _move_files(files: list[dict], old_dir: str, new_dir: str) -> None:
        old_dir = os.path.normpath(old_dir)
        for f in files:
            path = f.get("path")
            if not path or not os.path.exists(path):
                continue
            rel = os.path.relpath(path, old_dir)
            dest = os.path.join(new_dir, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(path, dest)

    @staticmethod
    def _remove_file_and_empty_dirs(path: str, boundary: str) -> None:
        """Delete one file and prune emptied parent directories up to, but not
        including, boundary.

        boundary is usually aria2's ``dir`` (the bangumi season directory), possibly
        shared by several gids, so it and anything outside it are never deleted.
        """
        if os.path.exists(path):
            os.remove(path)
        boundary = os.path.normpath(boundary)
        parent = os.path.dirname(path)
        while os.path.normpath(parent) != boundary and (
            os.path.normpath(parent).startswith(boundary + os.sep)
        ):
            try:
                os.rmdir(parent)
            except OSError:
                break
            parent = os.path.dirname(parent)

    # ------------------------------------------------------------------
    # Adding
    # ------------------------------------------------------------------

    async def _dedup_record_is_stale(self, db: Database, gid: str) -> bool | None:
        """After a dedup hit, check the gid still exists in aria2; if stale, delete
        the record and return True.

        The local aria2_gid table can drift from aria2 (user deleted the task in the
        aria2 UI, or aria2 restarted without --save-session); without this check a
        stale record would mark the torrent "already added" forever.

        - RPC says not found, or status "removed" → stale: delete, return True;
        - aria2 unreachable (connection error) → cannot tell: keep it, return None;
        - other RPC errors → also keep it, return None.
        """
        try:
            status = await self._call("tellStatus", [gid, ["status"]])
        except Aria2RpcError as e:
            if self._is_not_found_error(e):
                logger.info(
                    "Stale dedup record: gid %s no longer exists, "
                    "removing and re-adding",
                    gid,
                )
                await db.aria2(self.instance_id).delete(gid)
                return True
            logger.debug("Cannot verify gid %s, keeping record: %s", gid, e)
            return None
        except Aria2ConnectionError as e:
            # Unreachable aria2 != stale record: never delete local records for that.
            logger.debug(
                "aria2 unreachable while verifying gid %s, keeping record: %s",
                gid,
                e,
            )
            return None
        if (status or {}).get("status") == "removed":
            logger.info(
                "Stale dedup record: gid %s was removed in aria2, "
                "removing and re-adding",
                gid,
            )
            await db.aria2(self.instance_id).delete(gid)
            return True
        return False

    async def _add_uri(self, url: str, options: dict) -> tuple[AddResult, str | None]:
        try:
            return AddResult.ADDED, await self._call("addUri", [[url], options])
        except Aria2RpcError as e:
            if self._is_duplicate_error(e):
                logger.debug("addUri reports duplicate: %s", e.message)
                return AddResult.DUPLICATE, None
            else:
                logger.error("addUri failed for %s: %s", url, e)
                return AddResult.FAILED, None
        except Aria2ConnectionError as e:
            logger.error("addUri connection error for %s: %s", url, e)
            return AddResult.FAILED, None

    async def _add_torrent_file(
        self, data: bytes, options: dict
    ) -> tuple[AddResult, str | None]:
        import base64

        b64 = base64.b64encode(data).decode()
        try:
            return AddResult.ADDED, await self._call("addTorrent", [b64, [], options])
        except Aria2RpcError as e:
            if self._is_duplicate_error(e):
                logger.debug("addTorrent reports duplicate: %s", e.message)
                return AddResult.DUPLICATE, None
            else:
                logger.error("addTorrent failed: %s", e)
                return AddResult.FAILED, None
        except Aria2ConnectionError as e:
            logger.error("addTorrent connection error: %s", e)
            return AddResult.FAILED, None

    async def _resolve_followed_by_gid(self, gid: str) -> str:
        try:
            status = await self._call("tellStatus", [gid, ["followedBy"]])
        except (Aria2RpcError, Aria2ConnectionError) as e:
            logger.debug("Could not resolve followedBy for %s: %s", gid, e)
            return gid
        return self._extract_followed_by_gid(status) or gid

    async def add_torrents(
        self, torrent_urls, torrent_files, save_path, category, tags=None
    ) -> AddResult:
        """Add downloads, returning a three-state added / duplicate / failed result.

        Dedup relies first on the local dedup_key (url or torrent content hash); aria2
        RPC errors containing already/duplicate also count as duplicates (see
        ``_is_duplicate_error``), so the caller (DownloadClient.add_torrent) can
        tell "added" from "added before" like with qBittorrent.
        """
        bangumi_id = self._parse_bangumi_id_from_tag(tags)
        options = {"dir": save_path}
        added_any = False
        duplicate_any = False
        failed_any = False
        async with Database() as db:
            if torrent_urls:
                urls = (
                    torrent_urls if isinstance(torrent_urls, list) else [torrent_urls]
                )
                for url in urls:
                    dedup_key = f"url:{url}"
                    existing_gid = await db.aria2(self.instance_id).find_by_dedup_key(
                        dedup_key
                    )
                    if existing_gid:
                        stale = await self._dedup_record_is_stale(db, existing_gid)
                        if stale is None:
                            failed_any = True
                            continue
                        if not stale:
                            logger.debug("Skip already-added url: %s", url)
                            duplicate_any = True
                            continue
                    result, gid = await self._add_uri(url, options)
                    if result is AddResult.DUPLICATE:
                        duplicate_any = True
                        continue
                    if result is AddResult.FAILED or gid is None:
                        failed_any = True
                        continue
                    gid = await self._resolve_followed_by_gid(gid)
                    await db.aria2(self.instance_id).upsert(
                        gid, bangumi_id, category, dedup_key
                    )
                    added_any = True
            if torrent_files:
                files = (
                    torrent_files
                    if isinstance(torrent_files, list)
                    else [torrent_files]
                )
                for f in files:
                    dedup_key = f"file:{hashlib.sha1(f).hexdigest()}"
                    existing_gid = await db.aria2(self.instance_id).find_by_dedup_key(
                        dedup_key
                    )
                    if existing_gid:
                        stale = await self._dedup_record_is_stale(db, existing_gid)
                        if stale is None:
                            failed_any = True
                            continue
                        if not stale:
                            logger.debug("Skip already-added torrent file")
                            duplicate_any = True
                            continue
                    result, gid = await self._add_torrent_file(f, options)
                    if result is AddResult.DUPLICATE:
                        duplicate_any = True
                        continue
                    if result is AddResult.FAILED or gid is None:
                        failed_any = True
                        continue
                    gid = await self._resolve_followed_by_gid(gid)
                    await db.aria2(self.instance_id).upsert(
                        gid, bangumi_id, category, dedup_key
                    )
                    added_any = True
        # Partial success reports ADDED (same as qB batch semantics): tasks that
        # really started must be stored by the caller or they drift from aria2 state;
        # only total failure is FAILED.
        if added_any:
            return AddResult.ADDED
        if failed_any:
            return AddResult.FAILED
        if duplicate_any:
            return AddResult.DUPLICATE
        return AddResult.FAILED

    # ------------------------------------------------------------------
    # Querying
    # ------------------------------------------------------------------

    async def torrents_info(self, status_filter, category, tag=None) -> list[dict]:
        try:
            active = await self._call("tellActive") or []
            waiting = await self._call("tellWaiting", [0, 1000]) or []
            stopped = await self._call("tellStopped", [0, 1000]) or []
        except (Aria2RpcError, Aria2ConnectionError) as e:
            logger.error("Failed to query downloads: %s", e)
            raise
        raw = [*active, *waiting, *stopped]
        followed_by: dict[str, str] = {}
        for d in raw:
            gid = d.get("gid")
            follower = self._extract_followed_by_gid(d)
            if gid and follower:
                followed_by[gid] = follower
        gids = [followed_by.get(d["gid"], d["gid"]) for d in raw if d.get("gid")]
        async with Database() as db:
            for old_gid, new_gid in followed_by.items():
                await db.aria2(self.instance_id).replace_gid(old_gid, new_gid)
            meta = await db.aria2(self.instance_id).get_many(gids)

        allowed_statuses = (
            _STATUS_FILTER_MAP.get(status_filter) if status_filter else None
        )
        result = []
        for d in raw:
            gid = d.get("gid", "")
            aria2_status = d.get("status", "")
            if gid in followed_by:
                # Magnet metadata stub: the real download is the followedBy gid. The
                # stub's status is "complete"; unless skipped it would appear as done,
                # the rename loop would treat the metadata file as an episode, and the
                # UI would show duplicate entries.
                continue
            if allowed_statuses is not None and aria2_status not in allowed_statuses:
                continue
            info = meta.get(followed_by.get(gid, gid))
            torrent_category = info.category if info else None
            if category and torrent_category != category:
                continue
            tags_str = f"ab:{info.bangumi_id}" if info and info.bangumi_id else ""
            if tag and tag != tags_str:
                continue
            # aria2 JSON-RPC numbers are all strings ("0" is truthy), so convert to
            # int first, or totalLength "0" during magnet metadata divides by zero.
            total = int(d.get("totalLength", 0) or 0)
            completed = int(d.get("completedLength", 0) or 0)
            dlspeed = int(d.get("downloadSpeed", 0) or 0)
            num_seeds = int(d.get("numSeeders", 0) or 0)
            connections = int(d.get("connections", 0) or 0)
            finished = total > 0 and completed >= total
            # ETA follows qB: 8640000 = unknown/infinite (shown as "-" in the UI).
            if finished:
                eta = 0
            elif dlspeed > 0 and total > 0:
                eta = (total - completed) // dlspeed
            else:
                eta = 8640000
            result.append(
                {
                    "hash": gid,
                    "name": self._extract_name(d),
                    "save_path": d.get("dir", ""),
                    "tags": tags_str,
                    "category": torrent_category or "",
                    "state": _map_qb_state(aria2_status, finished),
                    "size": total,
                    "progress": completed / total if total > 0 else 0.0,
                    "dlspeed": dlspeed,
                    "upspeed": int(d.get("uploadSpeed", 0) or 0),
                    "num_seeds": num_seeds,
                    # qB num_leechs ≈ non-seed connections; aria2 gives only a total.
                    "num_leechs": max(connections - num_seeds, 0),
                    "eta": eta,
                    # aria2 does not record add time; approximate with the local gid
                    # mapping's insert time (UI sorts by added_on); 0 (last) if absent.
                    "added_on": (
                        int(info.created_at.timestamp())
                        if info and info.created_at
                        else 0
                    ),
                }
            )
        return result

    async def torrent_exists(self, gid: str) -> bool | None:
        """Return False only when aria2 explicitly confirms a gid is absent."""
        try:
            await self._call("tellStatus", [gid, ["status"]])
        except Aria2RpcError as e:
            if self._is_not_found_error(e):
                return False
            logger.warning("Cannot confirm whether aria2 gid %s exists: %s", gid, e)
            return None
        except Aria2ConnectionError as e:
            logger.warning("Cannot confirm whether aria2 gid %s exists: %s", gid, e)
            return None
        return True

    async def torrents_files(self, torrent_hash: str) -> list[dict]:
        try:
            files = await self._call("getFiles", [torrent_hash])
        except (Aria2RpcError, Aria2ConnectionError) as e:
            logger.error("Failed to get files for %s: %s", torrent_hash, e)
            return []
        save_dir = ""
        try:
            status = await self._call("tellStatus", [torrent_hash, ["dir"]])
            save_dir = (status or {}).get("dir", "")
        except (Aria2RpcError, Aria2ConnectionError) as e:
            logger.debug("Could not resolve dir for %s: %s", torrent_hash, e)
        async with Database() as db:
            renamed_paths = await db.aria2(self.instance_id).get_renamed_paths(
                torrent_hash
            )
        result = []
        for f in files or []:
            path = f.get("path", "")
            rel = os.path.relpath(path, save_dir) if save_dir and path else path
            rel = self._translate_renamed_path(rel, renamed_paths)
            result.append({"name": rel, "size": int(f.get("length", 0) or 0)})
        return result

    # ------------------------------------------------------------------
    # Rename (filesystem move -- aria2 downloads land in a known local dir)
    # ------------------------------------------------------------------

    async def torrents_rename_file(
        self, torrent_hash, old_path, new_path, verify: bool = True
    ) -> RenameResult:
        try:
            status = await self._call("tellStatus", [torrent_hash, ["dir"]])
        except (Aria2RpcError, Aria2ConnectionError) as e:
            logger.warning(
                "Rename failed, cannot resolve save dir for %s: %s",
                torrent_hash,
                e,
            )
            return RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(e))
        save_dir = (status or {}).get("dir", "")
        if not save_dir:
            return RenameResult(
                RenameOutcome.RETRYABLE_FAILURE,
                detail="aria2 returned no download directory",
            )
        old_abs = os.path.join(save_dir, old_path)
        new_abs = os.path.join(save_dir, new_path)
        old_exists, new_exists = await asyncio.gather(
            asyncio.to_thread(os.path.exists, old_abs),
            asyncio.to_thread(os.path.exists, new_abs),
        )
        async with Database() as db:
            persisted_intent = await db.aria2(self.instance_id).get_rename_intent(
                torrent_hash
            )

        if not old_exists:
            matching_intent = (
                persisted_intent
                if persisted_intent is not None
                and persisted_intent.old_path == old_path
                and persisted_intent.new_path == new_path
                else None
            )
            if not new_exists:
                if matching_intent is not None:
                    async with Database() as db:
                        await db.aria2(self.instance_id).clear_rename_intent(
                            torrent_hash, matching_intent
                        )
                return RenameResult(
                    RenameOutcome.RETRYABLE_FAILURE,
                    detail=f"rename source is missing: {old_abs}",
                )
            if matching_intent is None:
                return RenameResult(
                    RenameOutcome.DESTINATION_EXISTS,
                    detail=(
                        "destination exists without a matching durable rename "
                        f"intent: {new_abs}"
                    ),
                )
            try:
                target_stat = await asyncio.to_thread(os.stat, new_abs)
            except OSError as e:
                return RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(e))
            if not self._intent_matches_stat(matching_intent, target_stat):
                async with Database() as db:
                    await db.aria2(self.instance_id).clear_rename_intent(
                        torrent_hash, matching_intent
                    )
                return RenameResult(
                    RenameOutcome.DESTINATION_EXISTS,
                    detail=f"destination does not match durable rename intent: {new_abs}",
                )
            async with Database() as db:
                finalized = await db.aria2(self.instance_id).finalize_rename_intent(
                    torrent_hash, matching_intent
                )
            if not finalized:
                return RenameResult(
                    RenameOutcome.RETRYABLE_FAILURE,
                    detail="durable rename intent changed before recovery commit",
                )
            return RenameResult(RenameOutcome.ALREADY_APPLIED)

        try:
            source_stat = await asyncio.to_thread(os.stat, old_abs)
        except OSError as e:
            return RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(e))
        intent = self._rename_intent(old_path, new_path, source_stat)
        async with Database() as db:
            await db.aria2(self.instance_id).set_rename_intent(torrent_hash, intent)
        try:
            await asyncio.to_thread(self._move_file, old_abs, new_abs)
        except FileExistsError:
            async with Database() as db:
                await db.aria2(self.instance_id).clear_rename_intent(
                    torrent_hash, intent
                )
            logger.warning(
                "Refusing to overwrite existing file %s, rename of %s skipped",
                new_abs,
                old_abs,
            )
            return RenameResult(
                RenameOutcome.DESTINATION_EXISTS,
                detail=f"destination already exists: {new_abs}",
            )
        except OSError as e:
            async with Database() as db:
                await db.aria2(self.instance_id).clear_rename_intent(
                    torrent_hash, intent
                )
            logger.warning("Failed to rename file %s -> %s: %s", old_abs, new_abs, e)
            return RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(e))
        try:
            target_stat = await asyncio.to_thread(os.stat, new_abs)
        except OSError as e:
            logger.debug("Rename reported success but %s cannot be verified", new_abs)
            # Keep the intent: the move may have completed and a later retry can
            # still reconcile it if the target becomes visible.
            return RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(e))
        if not self._intent_matches_stat(intent, target_stat):
            async with Database() as db:
                await db.aria2(self.instance_id).clear_rename_intent(
                    torrent_hash, intent
                )
            return RenameResult(
                RenameOutcome.DESTINATION_EXISTS,
                detail=f"renamed target identity changed unexpectedly: {new_abs}",
            )
        async with Database() as db:
            finalized = await db.aria2(self.instance_id).finalize_rename_intent(
                torrent_hash, intent
            )
        if not finalized:
            return RenameResult(
                RenameOutcome.RETRYABLE_FAILURE,
                detail="durable rename intent changed before sidecar commit",
            )
        return RenameResult(RenameOutcome.RENAMED)

    # ------------------------------------------------------------------
    # Management
    # ------------------------------------------------------------------

    async def torrents_delete(self, hash, delete_files: bool = True) -> bool:
        gids = self._normalize_hashes(hash)
        ok = True
        async with Database() as db:
            for gid in gids:
                if delete_files:
                    try:
                        status = await self._call("tellStatus", [gid, ["dir"]])
                        save_dir = (status or {}).get("dir")
                        if not save_dir:
                            raise Aria2ConnectionError(
                                f"aria2 returned no download directory for {gid}"
                            )
                        files = await self._call("getFiles", [gid])
                    except Aria2RpcError as e:
                        if self._is_not_found_error(e):
                            # The task disappeared after a previous successful
                            # cleanup (or was removed externally).  There is no
                            # downloader-owned file list left to resolve.
                            await db.aria2(self.instance_id).delete(gid)
                            continue
                        logger.warning(
                            "Cannot safely delete current files for %s: %s", gid, e
                        )
                        ok = False
                        continue
                    except Aria2ConnectionError as e:
                        # If the current paths cannot be enumerated safely, do
                        # not remove the task or its sidecar.  A later retry can
                        # still reconcile the staged files.
                        logger.warning(
                            "Cannot safely delete current files for %s: %s", gid, e
                        )
                        ok = False
                        continue

                    renamed_paths = await db.aria2(self.instance_id).get_renamed_paths(
                        gid
                    )
                    files_removed = True
                    for f in files or []:
                        raw_path = f.get("path")
                        if not raw_path:
                            continue
                        relative_path = os.path.relpath(raw_path, save_dir)
                        current_relative_path = self._translate_renamed_path(
                            relative_path, renamed_paths
                        )
                        current_path = os.path.normpath(
                            os.path.join(save_dir, current_relative_path)
                        )
                        boundary = os.path.normpath(save_dir)
                        try:
                            within_boundary = (
                                os.path.commonpath([boundary, current_path]) == boundary
                            )
                        except ValueError:
                            within_boundary = False
                        if not within_boundary:
                            logger.warning(
                                "Refusing to delete aria2 path outside save dir: %s",
                                current_path,
                            )
                            files_removed = False
                            continue
                        try:
                            await asyncio.to_thread(
                                self._remove_file_and_empty_dirs,
                                current_path,
                                save_dir,
                            )
                        except OSError as e:
                            logger.warning(
                                "Failed to delete current file %s: %s", current_path, e
                            )
                            files_removed = False
                    if not files_removed:
                        ok = False
                        continue

                removed = False
                try:
                    await self._call("forceRemove", [gid])
                    removed = True
                except Aria2RpcError as e:
                    if self._is_not_found_error(e):
                        removed = True
                    else:
                        logger.error("Failed to remove %s: %s", gid, e)
                        ok = False
                except Aria2ConnectionError as e:
                    logger.error("Failed to remove %s: %s", gid, e)
                    ok = False

                # The local mapping is recovery state.  Keep it whenever aria2
                # may still own the task; delete only after confirmed removal
                # or an explicit not-found response.
                if removed:
                    await db.aria2(self.instance_id).delete(gid)
        return ok

    async def torrents_pause(self, hashes: str | list[str]) -> None:
        for gid in self._normalize_hashes(hashes):
            try:
                await self._call("forcePause", [gid])
            except (Aria2RpcError, Aria2ConnectionError) as e:
                logger.warning("Failed to pause %s: %s", gid, e)

    async def torrents_resume(self, hashes: str | list[str]) -> None:
        for gid in self._normalize_hashes(hashes):
            try:
                await self._call("unpause", [gid])
            except (Aria2RpcError, Aria2ConnectionError) as e:
                logger.warning("Failed to resume %s: %s", gid, e)

    async def move_torrent(self, hashes, new_location) -> None:
        for gid in self._normalize_hashes(hashes):
            try:
                status = await self._call("tellStatus", [gid, ["dir"]])
            except (Aria2RpcError, Aria2ConnectionError) as e:
                logger.warning("Cannot move %s, status lookup failed: %s", gid, e)
                continue
            old_dir = (status or {}).get("dir")
            if not old_dir or os.path.normpath(old_dir) == os.path.normpath(
                new_location
            ):
                continue
            try:
                files = await self._call("getFiles", [gid])
            except (Aria2RpcError, Aria2ConnectionError) as e:
                logger.warning("Cannot move %s, file list failed: %s", gid, e)
                continue
            try:
                await asyncio.to_thread(
                    self._move_files, files or [], old_dir, new_location
                )
            except OSError as e:
                logger.warning("Failed to move files for %s: %s", gid, e)
                continue
            try:
                await self._call("changeOption", [gid, {"dir": new_location}])
            except (Aria2RpcError, Aria2ConnectionError) as e:
                logger.debug("changeOption dir failed for %s (non-fatal): %s", gid, e)

    async def set_category(self, _hash, category) -> None:
        async with Database() as db:
            for gid in self._normalize_hashes(_hash):
                await db.aria2(self.instance_id).set_category(gid, category)

    async def add_tag(self, _hash: str, tag: str) -> None:
        """Only 'ab:<bangumi_id>' tags are recognized (offset association); others
        are ignored."""
        bangumi_id = self._parse_bangumi_id_from_tag(tag)
        if bangumi_id is None:
            logger.debug("Ignoring unsupported tag: %s", tag)
            return
        async with Database() as db:
            await db.aria2(self.instance_id).upsert(_hash, bangumi_id=bangumi_id)
