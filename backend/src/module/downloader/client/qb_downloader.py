import asyncio
import hashlib
import json
import logging
import re
from typing import ClassVar

import httpx2

from module.ab_decorator import qb_connect_failed_wait
from module.downloader.base import (
    AddResult,
    DownloaderCapabilities,
    RenameOutcome,
    RenameResult,
)

logger = logging.getLogger(__name__)

_MAGNET_BTIH_RE = re.compile(r"xt=urn:btih:([0-9A-Fa-f]{40}|[A-Za-z2-7]{32})")


def _torrent_infohash(data: bytes) -> str | None:
    """Extract the v1 infohash (SHA-1 of the bencoded ``info`` dict) from .torrent
    bytes.

    qB ≤5.1 answers duplicate uploads with a bare "Fails.": confirming it "already
    exists" requires hashing the file and looking it up. A minimal hand-written
    bencode cursor (only the byte range of the info value is needed, no full
    decoding); returns None for corrupt / non-bencode input.
    """

    def _skip(i: int) -> int:
        """Return the end index (exclusive) of the bencode element starting at i."""
        c = data[i : i + 1]
        if c == b"i":
            return data.index(b"e", i) + 1
        if c in (b"l", b"d"):
            i += 1
            while data[i : i + 1] != b"e":
                i = _skip(i)
            return i + 1
        colon = data.index(b":", i)
        return colon + 1 + int(data[i:colon])

    try:
        if data[:1] != b"d":
            return None
        i = 1
        while data[i : i + 1] != b"e":
            colon = data.index(b":", i)
            key_len = int(data[i:colon])
            key = data[colon + 1 : colon + 1 + key_len]
            i = colon + 1 + key_len
            end = _skip(i)
            if key == b"info":
                if data[i : i + 1] != b"d":
                    return None
                return hashlib.sha1(data[i:end]).hexdigest()
            i = end
        return None
    except ValueError, IndexError:
        return None


class QbDownloader:
    capabilities: ClassVar[DownloaderCapabilities] = DownloaderCapabilities(
        can_query=True,
        can_rename=True,
        can_manage=True,
        can_rss_rules=True,
    )

    def __init__(self, host: str, username: str, password: str, ssl: bool):
        if "://" not in host:
            scheme = "https" if ssl else "http"
            self.host = f"{scheme}://{host}"
        else:
            self.host = host
        self.username = username
        self.password = password
        self.ssl = ssl
        self._client: httpx2.AsyncClient | None = None
        self._authed = False
        # Reason of the last auth failure (unreachable | credentials | banned), for
        # callers (checker/startup wait loop) to tell them apart; cleared on success.
        self.last_auth_error: str | None = None
        # Single-flights the reactive 403 re-login below so concurrent
        # requests don't each fire their own login attempt and trip
        # qBittorrent's IP ban (#1046-adjacent).
        self._auth_lock = asyncio.Lock()
        # +1 per finished real login attempt: lets concurrent waiters behind the lock
        # see "a login was rejected while I waited" and not send their own POST.
        self._auth_generation = 0
        # qB 5.0 renamed torrents/pause|resume to stop|start with no alias (old names
        # 404), 4.x lacks the new ones. Remember which works; None = not probed yet.
        self._uses_stop_start: bool | None = None

    def _url(self, endpoint: str) -> str:
        return f"{self.host}/api/v2/{endpoint}"

    def _new_client(self) -> httpx2.AsyncClient:
        timeout = httpx2.Timeout(connect=5.0, read=10.0, write=10.0, pool=10.0)
        # Keepalive_expiry keeps idle TCP sockets short-lived so they can't
        # outlive a proxy / NAS idle-reap, which would otherwise surface as
        # "Server disconnected without sending a response" when the next
        # renamer cycle reuses the pool (#984). max_connections caps parallel
        # load on the downloader and anything fronting it.
        limits = httpx2.Limits(
            max_keepalive_connections=5,
            max_connections=10,
            keepalive_expiry=30.0,
        )
        # Never verify certificates - self-signed certs are the norm for
        # home-server / NAS / Docker qBittorrent setups.
        return httpx2.AsyncClient(timeout=timeout, limits=limits, verify=False)

    async def auth(self, retry=3):
        # Session reuse: a live, already-authenticated client short-circuits so
        # repeated operations don't re-login every cycle (#1039 / #900).
        if self._client is not None and self._authed:
            return True
        # Single flight: concurrent loop ticks calling auth() send one login POST;
        # failed concurrent logins each count towards qB's WebUI IP ban (default 5).
        generation = self._auth_generation
        async with self._auth_lock:
            if self._client is not None and self._authed:
                return True
            if (
                generation != self._auth_generation
                and self.last_auth_error == "credentials"
            ):
                # A real login was rejected while waiting for the lock: share that
                # result, send no POST of our own. Later fresh auth() calls (e.g. the
                # checker probing) are unaffected and clear the reason on success.
                return False
            return await self._locked_auth(retry)

    async def _locked_auth(self, retry=3):
        """Body of auth(); the caller must already hold ``_auth_lock``."""
        if self._client is not None and self._authed:
            return True
        try:
            return await self._login_attempt(retry)
        finally:
            # +1 only after the attempt: waiters queued during it captured the old
            # value, so on waking they know the result is in and share the failure.
            self._auth_generation += 1

    async def _login_attempt(self, retry=3):
        times = 0
        use_https = self.host.startswith("https://")
        if self._client is None:
            self._client = self._new_client()
        while times < retry:
            try:
                resp = await self._client.post(
                    self._url("auth/login"),
                    data={"username": self.username, "password": self.password},
                )
                # qBittorrent < 5.2 answers 200 + "Ok." / "Fails.";
                # qBittorrent >= 5.2 answers 204 with an empty body on success
                # (#1044). Keep the positive body check for 200 so a proxy or
                # non-qB service answering 200 + HTML is not mistaken for a
                # successful login.
                if (
                    resp.status_code == 200 and resp.text.startswith("Ok")
                ) or resp.status_code == 204:
                    self._authed = True
                    self.last_auth_error = None
                    return True
                elif (
                    resp.status_code == 200 and resp.text.startswith("Fails")
                ) or resp.status_code == 401:
                    # Retrying a wrong password only triggers qB's WebUI IP ban (5
                    # failures by default, then all 403): stop now and say so clearly.
                    self.last_auth_error = "credentials"
                    logger.error(
                        "qBittorrent rejected the username or password. "
                        "Check the downloader credentials in AutoBangumi settings; "
                        "not retrying to avoid a WebUI IP ban."
                    )
                    break
                elif resp.status_code == 403:
                    self.last_auth_error = "banned"
                    logger.error("Login refused by qBittorrent Server")
                    logger.info("Please release the IP in qBittorrent Server")
                    break
                else:
                    self.last_auth_error = "unreachable"
                    logger.error(
                        f"Can't login qBittorrent Server {self.host} by {self.username}, retry in 5 seconds."
                    )
                    await asyncio.sleep(5)
                    times += 1
            except httpx2.ConnectError as e:
                self.last_auth_error = "unreachable"
                if use_https:
                    logger.error(
                        "Cannot connect to qBittorrent Server via HTTPS. "
                        "If your qBittorrent uses plain HTTP, disable SSL in download settings."
                    )
                else:
                    logger.error("Cannot connect to qBittorrent Server")
                logger.info("Please check the IP and port in WebUI settings")
                logger.debug("Connection error detail: %s", e)
                await asyncio.sleep(10)
                times += 1
            except Exception as e:
                self.last_auth_error = "unreachable"
                if use_https and "ssl" in str(e).lower():
                    logger.error(
                        "TLS/SSL error connecting to qBittorrent. "
                        "If your qBittorrent uses plain HTTP, disable SSL in download settings."
                    )
                else:
                    logger.error(f"Unknown error: {e}")
                break
        return False

    async def _request(self, method: str, endpoint: str, **kwargs) -> httpx2.Response:
        """Issue a request, re-authenticating once if the session expired.

        qBittorrent answers 403 when the session cookie is no longer valid
        (e.g. the server restarted or reaped the session). Since we now keep one
        long-lived session, force a single re-login and retry the request once.
        The re-login is single-flighted behind ``_auth_lock`` so a burst of
        concurrent requests hitting 403 at once triggers one login attempt,
        not one per request (a login storm can get the caller's IP banned by
        qBittorrent). Only retry the original request if re-auth succeeded.
        """
        assert self._client is not None, "QbDownloader.auth() must run first"
        resp = await self._client.request(method, self._url(endpoint), **kwargs)
        if resp.status_code == 403:
            self._authed = False
            async with self._auth_lock:
                # Another waiter may have already refreshed the session while
                # we were blocked on the lock.
                if not self._authed:
                    await self._locked_auth()
            if not self._authed:
                raise ConnectionError(
                    f"Re-authentication to qBittorrent at {self.host} "
                    "failed; not retrying request to avoid a login storm."
                )
            resp = await self._client.request(method, self._url(endpoint), **kwargs)
        return resp

    async def _get(self, endpoint: str, **kwargs) -> httpx2.Response:
        return await self._request("GET", endpoint, **kwargs)

    async def _post(self, endpoint: str, **kwargs) -> httpx2.Response:
        return await self._request("POST", endpoint, **kwargs)

    async def logout(self):
        if self._client:
            try:
                await self._client.post(self._url("auth/logout"))
            except (
                httpx2.ConnectError,
                httpx2.RequestError,
                httpx2.TimeoutException,
            ) as e:
                logger.debug("Logout request failed (non-critical): %s", e)
            await self._client.aclose()
            self._client = None
        self._authed = False

    async def add_category(self, category):
        await self._post(
            "torrents/createCategory",
            data={"category": category, "savePath": ""},
        )

    @qb_connect_failed_wait
    async def torrents_info(self, status_filter, category, tag=None):
        params = {}
        # qB 5.0 renamed filter=paused to stopped, and unknown filter values silently
        # become All (every torrent): server filtering cannot span versions, so fetch
        # without a filter and filter by state locally. Others (completed...) unchanged.
        paused_filter = status_filter in ("paused", "stopped")
        if status_filter and not paused_filter:
            params["filter"] = status_filter
        if category:
            params["category"] = category
        if tag:
            params["tag"] = tag
        resp = await self._get("torrents/info", params=params)
        torrents = resp.json()
        if paused_filter:
            torrents = [
                t
                for t in torrents
                if t.get("state", "").startswith(("paused", "stopped"))
            ]
        return torrents

    async def torrent_exists(self, torrent_hash: str) -> bool | None:
        """Query one hash without confusing a failed request with absence."""

        try:
            resp = await self._get("torrents/info", params={"hashes": torrent_hash})
            if resp.status_code >= 300:
                logger.warning(
                    "Could not verify qBittorrent task %s: HTTP %s",
                    torrent_hash,
                    resp.status_code,
                )
                return None
            payload = resp.json()
        except (ConnectionError, OSError, ValueError, httpx2.RequestError) as e:
            logger.warning("Could not verify qBittorrent task %s: %s", torrent_hash, e)
            return None
        return isinstance(payload, list) and any(
            str(item.get("hash", "")).lower() == torrent_hash.lower()
            for item in payload
            if isinstance(item, dict)
        )

    @qb_connect_failed_wait
    async def torrents_files(self, torrent_hash: str):
        resp = await self._get("torrents/files", params={"hash": torrent_hash})
        # qB returns a plain-text 404 if the task was deleted between the info and
        # files requests: treat as no files, skip only that task, not the whole round
        if resp.status_code >= 300:
            logger.warning(
                "Could not list files of qBittorrent task %s: HTTP %s",
                torrent_hash,
                resp.status_code,
            )
            return []
        return resp.json()

    async def _urls_already_added(self, torrent_urls) -> bool:
        """Best effort to confirm "Fails." means the task exists: extract btih from
        magnet links and query qB.

        True only if every URL is a magnet with an extractable hash that is already
        in qB; .torrent URL hashes are unknown in advance, so False (failure).
        """
        urls = (
            torrent_urls
            if isinstance(torrent_urls, list)
            else [torrent_urls]
            if torrent_urls
            else []
        )
        if not urls:
            return False
        hashes: list[str] = []
        for url in urls:
            m = _MAGNET_BTIH_RE.search(url or "")
            if not m:
                return False
            btih = m.group(1)
            if len(btih) == 32:  # base32 -> hex
                import base64

                try:
                    btih = base64.b32decode(btih.upper()).hex()
                except ValueError:
                    return False
            hashes.append(btih.lower())
        return await self._hashes_all_present(hashes)

    async def _files_already_added(self, torrent_files) -> bool:
        """Best effort to confirm "Fails." means the task exists: compute the
        infohash of the .torrent bytes and query qB. True only if every file yields a
        hash already in qB; False (failure) if a hash cannot be computed."""
        if not torrent_files:
            return False
        file_list = (
            torrent_files if isinstance(torrent_files, list) else [torrent_files]
        )
        hashes: list[str] = []
        for f in file_list:
            infohash = _torrent_infohash(f)
            if infohash is None:
                return False
            hashes.append(infohash)
        return await self._hashes_all_present(hashes)

    async def _hashes_all_present(self, hashes: list[str]) -> bool:
        if not hashes:
            return False
        try:
            resp = await self._get("torrents/info", params={"hashes": "|".join(hashes)})
            found = {t.get("hash", "").lower() for t in resp.json()}
            return set(hashes) <= found
        except httpx2.RequestError, ValueError:
            return False

    @staticmethod
    def _parse_add_response_json(resp: httpx2.Response) -> dict | None:
        """qB >= 5.2 torrents/add returns JSON counts; older returns "Ok."/"Fails.".
        Returns None for other shapes (e.g. a proxy's HTML error page), falling back
        to the generic failure path."""
        try:
            data = resp.json()
        except ValueError:
            return None
        if isinstance(data, dict) and "success_count" in data:
            return data
        return None

    async def add_torrents(
        self, torrent_urls, torrent_files, save_path, category, tags=None
    ):
        data = {
            "savepath": save_path,
            "category": category,
            # qB 5.0 renamed the paused parameter to stopped; both sides silently
            # ignore unknown parameters, so send both to cover all versions.
            "paused": "false",
            "stopped": "false",
            "autoTMM": "false",
            "contentLayout": "NoSubfolder",
        }
        if tags:
            data["tags"] = tags
        files = {}
        if torrent_urls:
            if isinstance(torrent_urls, list):
                data["urls"] = "\n".join(torrent_urls)
            else:
                data["urls"] = torrent_urls
        if torrent_files:
            if isinstance(torrent_files, list):
                for i, f in enumerate(torrent_files):
                    files[f"torrents_{i}"] = (
                        f"torrent_{i}.torrent",
                        f,
                        "application/x-bittorrent",
                    )
            else:
                files["torrents"] = (
                    "torrent.torrent",
                    torrent_files,
                    "application/x-bittorrent",
                )

        max_retries = 3
        for attempt in range(max_retries):
            try:
                resp = await self._post(
                    "torrents/add",
                    data=data,
                    files=files if files else None,
                )
                if resp.status_code == 200 and resp.text == "Ok.":
                    return AddResult.ADDED
                if resp.status_code in (200, 202):
                    # qBittorrent >= 5.2 returns a per-torrent JSON result:
                    # {"added_torrent_ids": [...], "failure_count": 0,
                    #  "pending_count": 0, "success_count": 1}
                    # URL adds download asynchronously: qB answers 202 +
                    # pending_count>0, and accepted counts as success. Partial success
                    # is ADDED too, matching the old "Ok." (>=1 success) and the aria2
                    # client; otherwise added torrents would all be recorded as
                    # failed. All-zero counts mean nothing happened: not success.
                    counts = self._parse_add_response_json(resp)
                    if counts is not None and (
                        counts.get("success_count") or counts.get("pending_count")
                    ):
                        return AddResult.ADDED
                    # "Fails." (qB <= 5.1) and JSON failure_count > 0 cover every
                    # rejected add (duplicate, corrupt torrent, unparsable magnet...),
                    # so they cannot all be duplicates, or a corrupt torrent would be
                    # recorded as downloaded and never retried. Classify as duplicate
                    # only when the hash (magnet btih or .torrent infohash) confirms
                    # the task exists; otherwise raise so the caller retries.
                    if await self._urls_already_added(
                        torrent_urls
                    ) or await self._files_already_added(torrent_files):
                        return AddResult.DUPLICATE
                    raise ConnectionError(
                        "qBittorrent rejected torrent add "
                        f"({resp.status_code} {resp.text!r}) "
                        "and no matching torrent found"
                    )
                if resp.status_code == 409:
                    # qBittorrent >= 5.2: 409 Conflict when all are duplicates/failed
                    # with nothing pending (qbittorrent/qBittorrent#18361). File
                    # uploads are parsed synchronously and corrupt files give 415
                    # (BadData), so a file 409 is a duplicate; confirm magnets by hash
                    # where possible and raise otherwise, so a corrupt add is never
                    # recorded as downloaded and left unretried.
                    if torrent_files is not None or await self._urls_already_added(
                        torrent_urls
                    ):
                        return AddResult.DUPLICATE
                    raise ConnectionError(
                        "qBittorrent rejected torrent add (409 Conflict) "
                        "and no matching torrent found"
                    )
                raise ConnectionError(
                    "qBittorrent rejected torrent add: "
                    f"HTTP {resp.status_code} {resp.text!r}"
                )
            except (httpx2.ReadError, httpx2.ConnectError, httpx2.RequestError) as e:
                if attempt < max_retries - 1:
                    logger.warning(
                        f"Network error adding torrent (attempt {attempt + 1}/{max_retries}): {e}"
                    )
                    await asyncio.sleep(2)
                else:
                    logger.error(
                        f"Failed to add torrent after {max_retries} attempts: {e}"
                    )
                    raise

    @staticmethod
    def _normalize_hashes(hashes: str | list[str] | tuple[str, ...]) -> str:
        """qBittorrent expects one pipe-joined "hashes" field; a Python list
        would be form-encoded as repeated fields and silently ignored (#1046).
        Centralized here so every hashes-taking endpoint applies it the same
        way.
        """
        return "|".join(hashes) if isinstance(hashes, (list, tuple)) else hashes

    async def torrents_delete(self, hash, delete_files: bool = True) -> bool:
        hashes = self._normalize_hashes(hash)
        resp = await self._post(
            "torrents/delete",
            data={"hashes": hashes, "deleteFiles": str(delete_files).lower()},
        )
        # Since qB 5.2 empty bodies are 204, so ==200 cannot be used
        if resp.status_code >= 300:
            logger.error(
                "Failed to delete torrents %s: HTTP %s",
                hashes,
                resp.status_code,
            )
            return False
        return True

    async def _start_stop(
        self, hashes: str | list[str], modern: str, legacy: str
    ) -> None:
        """qB 5.0 renamed pause/resume to stop/start with no alias (old names 404);
        4.x lacks the new names. Try the last successful set (new by default), and on
        404 switch to the other and remember it. Idempotent, so resending is safe.
        """
        data = {"hashes": self._normalize_hashes(hashes)}
        prefer_modern = self._uses_stop_start is not False
        first, second = (modern, legacy) if prefer_modern else (legacy, modern)
        used = first
        resp = await self._post(f"torrents/{first}", data=data)
        if resp.status_code == 404:
            used = second
            resp = await self._post(f"torrents/{second}", data=data)
            if resp.status_code != 404:
                self._uses_stop_start = second == modern
        else:
            self._uses_stop_start = first == modern
        if resp.status_code >= 300:
            logger.error(
                "Failed to %s torrents %s: HTTP %s",
                used,
                data["hashes"],
                resp.status_code,
            )

    async def torrents_pause(self, hashes: str | list[str]):
        await self._start_stop(hashes, "stop", "pause")

    async def torrents_resume(self, hashes: str | list[str]):
        await self._start_stop(hashes, "start", "resume")

    async def torrents_rename_file(
        self, torrent_hash, old_path, new_path, verify: bool = True
    ) -> RenameResult:
        try:
            resp = await self._post(
                "torrents/renameFile",
                data={"hash": torrent_hash, "oldPath": old_path, "newPath": new_path},
            )
            if resp.status_code == 409:
                logger.debug("Conflict409Error: %s >> %s", old_path, new_path)
                return RenameResult(
                    RenameOutcome.DESTINATION_EXISTS,
                    detail="qBittorrent rejected rename with HTTP 409",
                )
            # qB 5.2 returns 204 for a successful renameFile (empty bodies became 204)
            if resp.status_code >= 300:
                return RenameResult(
                    RenameOutcome.RETRYABLE_FAILURE,
                    detail=f"qBittorrent rename returned HTTP {resp.status_code}",
                )

            if not verify:
                return RenameResult(RenameOutcome.RENAMED)

            # Verify the rename actually happened by checking file list
            # qBittorrent can return 200 but delay the actual rename (e.g., while seeding)
            # Use exponential backoff: 0.1s, 0.2s, 0.4s (max 3 attempts)
            for attempt in range(3):
                delay = 0.1 * (2**attempt)
                await asyncio.sleep(delay)
                files = await self.torrents_files(torrent_hash)
                if any(f.get("name") == new_path for f in files):
                    return RenameResult(RenameOutcome.RENAMED)
                # new_path not present (old name remains, or neither is listed) is
                # never success: returning True blindly would make the renamer rename
                # and notify every cycle (#754/#749). Return False so the caller backs
                # off via _PENDING_RENAME_COOLDOWN.
                if attempt == 2:
                    logger.debug(
                        "Rename API returned 200 but %s never appeared (rename of %s)",
                        new_path,
                        old_path,
                    )
            return RenameResult(
                RenameOutcome.RETRYABLE_FAILURE,
                detail="qBittorrent did not expose the target path after rename",
            )
        except (httpx2.ConnectError, httpx2.RequestError, httpx2.TimeoutException) as e:
            logger.warning(f"Failed to rename file {old_path}: {e}")
            return RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(e))

    async def rss_set_rule(self, rule_name, rule_def):
        await self._post(
            "rss/setRule",
            data={"ruleName": rule_name, "ruleDef": json.dumps(rule_def)},
        )

    async def move_torrent(self, hashes, new_location):
        await self._post(
            "torrents/setLocation",
            data={"hashes": self._normalize_hashes(hashes), "location": new_location},
        )

    async def set_category(self, _hash, category):
        hashes = self._normalize_hashes(_hash)
        resp = await self._post(
            "torrents/setCategory",
            data={"hashes": hashes, "category": category},
        )
        if resp.status_code == 409:
            logger.warning(f"Category {category} does not exist")
            await self.add_category(category)
            await self._post(
                "torrents/setCategory",
                data={"hashes": hashes, "category": category},
            )

    async def add_tag(self, _hash, tag):
        await self._post(
            "torrents/addTags",
            data={"hashes": _hash, "tags": tag},
        )
