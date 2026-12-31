import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from typing import Any

from ab_sdk import points
from ab_sdk.events import FileRenamed, OrganizedFile, TorrentOrganized
from ab_sdk.rename import (
    ConflictDecision,
    ConflictRequest,
    FileKind,
    RenameInput,
    RenameSkipped,
    RevisionTask,
)
from module.conf import settings
from module.database import Database
from module.database.bangumi import (
    build_save_path_index,
    match_bangumi_in_list,
    normalize_save_path,
)
from module.downloader import (
    DownloadClient,
    RenameOutcome,
    RenameResult,
    downloader_ids,
)
from module.downloader.path import check_files, is_ep, path_to_bangumi
from module.models import EpisodeFile, Notification, SubtitleFile
from module.notification import (
    DownloaderUnavailableEvent,
    RenameSkippedEvent,
    SystemEvent,
)
from module.parser import TitleParser
from module.plugin import host as plugin_host
from module.plugin.registry import ProviderEntry

from .rename_strategies import NO_RENAME
from .revision_policy import (
    is_strict_upgrade,
    parse_revision_identity,
    revision_snapshot,
)
from .revision_saga import (
    _RENAMED_TAG,
    MediaRenameReport,
    PreparedMediaRename,
    RevisionSaga,
)

logger = logging.getLogger(__name__)

# Downloader instances unavailable last round: notify only once, on the
# "available → unavailable" transition
_unavailable: set[str] = set()
# Rename methods already logged as "not registered" (once per process, cleared on
# re-registration)
_missing_methods: set[str] = set()
# TorrentOrganized events already published (torrent hash → final files). Torrents
# without the ab:renamed tag (rename method none) are reprocessed every round and not
# republished while the files are unchanged; tagged torrents missing from here are
# re-published once (_republish_organized).
# ponytail: in-process dict, re-sent once after a restart (the event contract is
# at-least-once); entries grow with the number of torrents
_organized_published: dict[str, tuple[OrganizedFile, ...]] = {}
# (torrent hash, reason) pairs already sent a "file not renamed" notification
_skip_notified: set[tuple[str, str]] = set()


def _rename_strategy(method: str | ProviderEntry) -> ProviderEntry:
    """Get the rename strategy per slots.rename_strategy; if not registered (e.g. the
    rename plugin is not enabled), log once and treat as none. An already resolved
    strategy is returned as is: it is resolved only once per rename round, so
    disabling the plugin mid-round cannot make one torrent's file names and its
    ab:renamed tag come from different strategies."""
    if isinstance(method, ProviderEntry):
        return method
    strategies = plugin_host.get_registry().providers(points.RENAME_STRATEGY)
    entry = strategies.get(method)
    if entry is not None:
        _missing_methods.discard(method)
        return entry
    if method not in _missing_methods:
        _missing_methods.add(method)
        logger.warning(
            "[Renamer] Rename method %s is not registered (is the plugin providing "
            "it disabled?), keeping original file names",
            method,
        )
    return strategies[NO_RENAME]


def _valid_name(result: Any) -> bool:
    return isinstance(result, RenameSkipped) or (
        isinstance(result, str) and result != ""
    )


def _target_name(entry: ProviderEntry, f: RenameInput) -> str:
    """Call the rename strategy. Raise RenameSkipped when the strategy cannot produce
    a valid name.

    Plugin strategies are called through the runner: exceptions and invalid return
    values count toward the circuit breaker; a RenameSkipped raised deliberately by
    the strategy (problem with input or user config) does not.
    """

    def call(strategy: Any) -> str | RenameSkipped:
        try:
            return strategy.target_name(f)
        except RenameSkipped as e:
            return e

    ok, result = plugin_host.call_sync(entry, points.RENAME_STRATEGY, call, _valid_name)
    if isinstance(result, RenameSkipped):
        raise result
    if not ok:
        raise RenameSkipped(f"rename method {entry.id} failed, see the log")
    return result


def _downloader_path(save_path: str, name: str) -> str:
    """Absolute path from the downloader's point of view, using "/" as separator."""
    relative = name.replace("\\", "/")
    return f"{normalize_save_path(save_path)}/{relative}"


class Renamer(RevisionSaga):
    def __init__(self, client: DownloadClient):
        self.client = client
        self._parser = TitleParser()
        self.events: list[SystemEvent] = []
        # This round's applied renames (old path, new path, kind) per torrent and the
        # reasons for skips
        self._moves: dict[str, list[tuple[str, str, FileKind]]] = {}
        self._skipped: dict[str, str] = {}

    @staticmethod
    def gen_path(
        file_info: EpisodeFile | SubtitleFile,
        bangumi_name: str,
        method: str | ProviderEntry,
        episode_offset: int = 0,
    ) -> str:
        """Generate the target path within the torrent per the rename method.

        Raise RenameSkipped when the strategy cannot produce a valid name; the caller
        keeps the original file name.
        """
        # Season comes from the folder name which already includes the offset
        # (folder is now "Season {season + season_offset}")
        # So we use file_info.season directly without applying offset again
        # Note: group_tag only affects the qB RSS rule name (rule_name in
        # downloader/path.py) and is never written into renamed file names: file
        # names of existing seeding libraries must stay stable, otherwise an upgrade
        # triggers a bulk rename of the whole library, breaking Plex/Jellyfin indexes
        # and hardlinks
        f = RenameInput(
            kind="subtitle" if isinstance(file_info, SubtitleFile) else "media",
            media_path=file_info.media_path,
            title=file_info.title,
            bangumi_name=bangumi_name,
            season=file_info.season,
            episode=Renamer._adjust_episode(file_info.episode, episode_offset),
            suffix=file_info.suffix,
            episode_type=file_info.episode_type,
            language=(
                file_info.language if isinstance(file_info, SubtitleFile) else ""
            ),
            group=file_info.group,
        )
        return _target_name(_rename_strategy(method), f)

    def _prepare_media_rename(
        self,
        *,
        torrent_name: str,
        media_path: str,
        bangumi_name: str,
        method: str | ProviderEntry,
        season: int,
        episode_offset: int = 0,
        episode_type: str = "episode",
    ) -> PreparedMediaRename | None:
        ep = self._parser.torrent_parser(
            torrent_name=torrent_name,
            torrent_path=media_path,
            season=season,
            episode_type=episode_type,
        )
        if ep is None:
            return None
        return PreparedMediaRename(
            episode=ep,
            source_path=media_path,
            target_path=self.gen_path(
                ep,
                bangumi_name,
                method=method,
                episode_offset=episode_offset,
            ),
        )

    @staticmethod
    def _gen_movie_extra_path(new_path: str, media_path: str) -> str:
        """In multi-file movie torrents, non-primary files get the original file
        name stem appended to the clean name (Title (Year).ext) to tell them apart,
        so they do not generate the same target as the primary file and
        conflict/overwrite; a stem already prefixed "Title (Year) - " is stripped
        first, keeping the rename idempotent."""
        suffix = PurePath(new_path).suffix
        base = new_path[: -len(suffix)] if suffix else new_path
        stem = PurePath(media_path).stem
        prefix = f"{base} - "
        if stem.startswith(prefix):
            stem = stem[len(prefix) :]
        return f"{base} - {stem}{suffix}"

    def _skip(self, _hash: str, path: str, error: RenameSkipped) -> MediaRenameReport:
        """The strategy cannot produce a name: keep the original file name and record
        the reason (notify at the end of the round, do not tag)."""
        logger.warning("[Renamer] %s keeps its original name: %s", path, error)
        self._skipped.setdefault(_hash, str(error))
        return MediaRenameReport(
            result=RenameResult(RenameOutcome.RETRYABLE_FAILURE, detail=str(error))
        )

    async def rename_collection(
        self,
        media_list: list[str],
        bangumi_name: str,
        season: int,
        method: str | ProviderEntry,
        _hash: str,
        episode_offset: int = 0,
        episode_type: str = "episode",
        file_sizes: dict[str, int] | None = None,
        existing_tags: str | None = None,
        mark_complete: bool = True,
        torrent_info: dict | None = None,
        **kwargs,
    ):
        # Multi-file movie torrent (feature + extras/bonus): all files parse to the
        # same title, so pick the primary file (largest; the first if there is no
        # size info) and append a distinguishing stem to the others
        movie_primary: str | None = None
        if episode_type == "movie":
            ep_list = [p for p in media_list if is_ep(p)]
            if ep_list:
                if file_sizes:
                    movie_primary = max(ep_list, key=lambda p: file_sizes.get(p, 0))
                else:
                    movie_primary = ep_list[0]
        all_renamed = True
        for media_path in media_list:
            if is_ep(media_path):
                ep = self._parser.torrent_parser(
                    torrent_path=media_path,
                    season=season,
                    episode_type=episode_type,
                )
                if ep:
                    try:
                        new_path = self.gen_path(
                            ep,
                            bangumi_name,
                            method=method,
                            episode_offset=episode_offset,
                        )
                    except RenameSkipped as e:
                        self._skip(_hash, media_path, e)
                        all_renamed = False
                        continue
                    if (
                        movie_primary is not None
                        and media_path != movie_primary
                        and new_path != media_path
                    ):
                        # new_path == media_path means a pass-through method such as
                        # none; do not distinguish
                        new_path = self._gen_movie_extra_path(new_path, media_path)
                    if media_path != new_path:
                        prepared = PreparedMediaRename(
                            episode=ep,
                            source_path=media_path,
                            target_path=new_path,
                        )
                        if torrent_info is not None:
                            identity = parse_revision_identity(
                                torrent_info.get("name", ""),
                                bangumi_id=self._parse_bangumi_id_from_tags(
                                    torrent_info.get("tags")
                                ),
                                default_season=season,
                                episode_offset=episode_offset,
                            )
                            report = await self._run_ordinary_rename(
                                info=torrent_info,
                                prepared=prepared,
                                identity=identity,
                                bangumi_name=bangumi_name,
                                episode_offset=episode_offset,
                            )
                            result = report.result
                        else:
                            result = await self.client.rename_torrent_file(
                                _hash=_hash,
                                old_path=media_path,
                                new_path=new_path,
                            )
                            if result.outcome is RenameOutcome.RENAMED:
                                self._record_move(_hash, media_path, new_path, "media")
                        if not result.succeeded:
                            all_renamed = False
                            logger.warning(f"{media_path} rename failed")
                else:
                    # Media files that fail to parse are not renamed: processing
                    # cannot be considered complete
                    all_renamed = False
        if all_renamed and mark_complete and _rename_strategy(method).id != NO_RENAME:
            await self._mark_renamed(_hash, existing_tags)
        return all_renamed

    async def rename_subtitles(
        self,
        subtitle_list: list[str],
        torrent_name: str,
        bangumi_name: str,
        season: int,
        method: str | ProviderEntry,
        _hash,
        episode_offset: int = 0,
        episode_type: str = "episode",
        **kwargs,
    ):
        for subtitle_path in subtitle_list:
            sub = self._parser.torrent_parser(
                torrent_path=subtitle_path,
                torrent_name=torrent_name,
                season=season,
                file_type="subtitle",
                episode_type=episode_type,
            )
            if sub:
                try:
                    new_path = self.gen_path(
                        sub,
                        bangumi_name,
                        method=method,
                        episode_offset=episode_offset,
                    )
                except RenameSkipped as e:
                    self._skip(_hash, subtitle_path, e)
                    continue
                if subtitle_path != new_path:
                    # Skip verification for subtitles to reduce latency
                    renamed = await self.client.rename_torrent_file(
                        _hash=_hash,
                        old_path=subtitle_path,
                        new_path=new_path,
                        verify=False,
                    )
                    if renamed.outcome is RenameOutcome.RENAMED:
                        self._record_move(_hash, subtitle_path, new_path, "subtitle")
                    if not renamed:
                        logger.warning(f"{subtitle_path} rename failed")

    @staticmethod
    def _has_tag(tags: str | None, expected: str) -> bool:
        return expected in (tag.strip() for tag in (tags or "").split(","))

    async def _process_single_torrent(
        self,
        *,
        info: dict,
        files: list[dict],
        media_path: str,
        all_infos: list[dict],
        bangumi_name: str,
        season: int,
        method: str | ProviderEntry,
        episode_offset: int,
        episode_type: str,
        notify_unchanged: bool,
    ) -> MediaRenameReport:
        try:
            prepared = self._prepare_media_rename(
                torrent_name=info["name"],
                media_path=media_path,
                bangumi_name=bangumi_name,
                method=method,
                season=season,
                episode_offset=episode_offset,
                episode_type=episode_type,
            )
        except RenameSkipped as e:
            return self._skip(info["hash"], media_path, e)
        if prepared is None:
            logger.warning("%s parse failed", media_path)
            if settings.bangumi_manage.remove_bad_torrent:
                await self.client.delete_torrent(hashes=info["hash"])
            return MediaRenameReport(
                result=RenameResult(
                    RenameOutcome.RETRYABLE_FAILURE,
                    detail="media path could not be parsed",
                )
            )

        incoming_id = self._parse_bangumi_id_from_tags(info.get("tags"))
        identity = parse_revision_identity(
            info.get("name", ""),
            bangumi_id=incoming_id,
            default_season=season,
            episode_offset=episode_offset,
        )
        save_path = normalize_save_path(info.get("save_path", ""))
        async with Database() as db:
            active = await db.rename_operation.get_by_target(
                downloader_type=self._downloader_type(),
                save_path=save_path,
                target_path=prepared.target_path,
            )

        if active is not None:
            if active.new_task_id != info["hash"]:
                return MediaRenameReport(
                    result=RenameResult(
                        RenameOutcome.DESTINATION_EXISTS,
                        detail="canonical target is reserved by another operation",
                    ),
                    prepared=prepared,
                )
            if active.state == "conflict":
                await self._emit_conflict_once(
                    active,
                    torrent_name=info.get("name", ""),
                    reason=active.last_error or "target already exists",
                )
                return MediaRenameReport(
                    result=RenameResult(
                        RenameOutcome.DESTINATION_EXISTS,
                        detail=active.last_error,
                    ),
                    prepared=prepared,
                )
            if active.kind == "replacement" and active.state != "done":
                notification = await self._advance_replacement(
                    operation=active,
                    info=info,
                    prepared=prepared,
                    all_infos=all_infos,
                    bangumi_name=bangumi_name,
                    episode_offset=episode_offset,
                    existing_tags=info.get("tags"),
                )
                async with Database() as db:
                    refreshed = await db.rename_operation.get(active.id)
                finished = refreshed is not None and refreshed.state == "done"
                return MediaRenameReport(
                    result=RenameResult(
                        (
                            RenameOutcome.RENAMED
                            if finished
                            else RenameOutcome.RETRYABLE_FAILURE
                        ),
                        detail=(
                            None
                            if finished
                            else (refreshed.last_error if refreshed else None)
                        ),
                    ),
                    prepared=prepared,
                    notification=notification,
                )
            if active.state == "retry" and not self._retry_is_due(active.retry_at):
                return MediaRenameReport(
                    result=RenameResult(
                        RenameOutcome.RETRYABLE_FAILURE,
                        detail=active.last_error or "rename retry cooldown",
                    ),
                    prepared=prepared,
                )
            if active.state == "done":
                return MediaRenameReport(
                    result=RenameResult(RenameOutcome.ALREADY_APPLIED),
                    prepared=prepared,
                )

        incoming_identity, owners = await self._find_revision_owners(
            incoming=info,
            target_path=prepared.target_path,
            all_infos=all_infos,
            episode_offset=episode_offset,
        )
        if owners:
            owner = owners[0] if len(owners) == 1 else None
            decision = self._decide_conflict(
                ConflictRequest(
                    target_path=prepared.target_path,
                    incoming=RevisionTask(
                        info["hash"],
                        info.get("name", ""),
                        len(files),
                        revision_snapshot(incoming_identity),
                    ),
                    owners=tuple(
                        RevisionTask(
                            o.info["hash"],
                            o.info.get("name", ""),
                            len(o.files),
                            revision_snapshot(o.identity),
                        )
                        for o in owners
                    ),
                    strict_upgrade=bool(
                        owner is not None
                        and incoming_identity is not None
                        and owner.identity is not None
                        and is_strict_upgrade(owner.identity, incoming_identity)
                    ),
                )
            )
            # The replacement saga only supports "a single occupant, both sides
            # single-file, complete identity"
            if (
                decision.action == "replace"
                and owner is not None
                and len(files) == 1
                and len(owner.files) == 1
                and incoming_identity is not None
                and owner.identity is not None
            ):
                notification = await self._start_replacement(
                    info=info,
                    prepared=prepared,
                    identity=incoming_identity,
                    owner=owner,
                    all_infos=all_infos,
                    bangumi_name=bangumi_name,
                    episode_offset=episode_offset,
                    existing_tags=info.get("tags"),
                )
                async with Database() as db:
                    replacement = await db.rename_operation.get_by_target(
                        downloader_type=self._downloader_type(),
                        save_path=save_path,
                        target_path=prepared.target_path,
                    )
                finished = replacement is not None and replacement.state == "done"
                return MediaRenameReport(
                    result=RenameResult(
                        (
                            RenameOutcome.RENAMED
                            if finished
                            else RenameOutcome.RETRYABLE_FAILURE
                        ),
                        detail=(replacement.last_error if replacement else None),
                    ),
                    prepared=prepared,
                    notification=notification,
                )

            reason = decision.reason or "automatic replacement is not possible"
            await self._persist_conflict(
                info=info,
                prepared=prepared,
                identity=incoming_identity,
                owner=owner,
                reason=reason,
            )
            return MediaRenameReport(
                result=RenameResult(RenameOutcome.DESTINATION_EXISTS, detail=reason),
                prepared=prepared,
            )

        return await self._run_ordinary_rename(
            info=info,
            prepared=prepared,
            identity=identity,
            bangumi_name=bangumi_name,
            episode_offset=episode_offset,
            notify_unchanged=notify_unchanged,
        )

    def _finish_torrent(
        self,
        info: dict,
        media_list: list[str],
        subtitle_list: list[str],
        method: str,
        organized: bool,
    ) -> None:
        """Publish this torrent's file.renamed for the round; publish
        torrent.organized when organizing is complete; if some files keep their
        original names because the strategy could not name them, send a notification
        instead (once per reason)."""
        torrent_hash = info["hash"]
        save_path = info["save_path"]
        bangumi_id = self._parse_bangumi_id_from_tags(info.get("tags"))
        final: dict[str, str] = {}
        for old, new, kind in self._moves.pop(torrent_hash, []):
            final[old] = new
            plugin_host.publish(
                FileRenamed(
                    bangumi_id=bangumi_id,
                    old_path=_downloader_path(save_path, old),
                    new_path=_downloader_path(save_path, new),
                    file_kind=kind,
                    downloader_id=self.client.instance_id,
                )
            )
        reason = self._skipped.pop(torrent_hash, None)
        if reason is not None:
            if (torrent_hash, reason) not in _skip_notified:
                _skip_notified.add((torrent_hash, reason))
                self.events.append(
                    RenameSkippedEvent(
                        task_id=torrent_hash,
                        torrent_name=info["name"],
                        strategy=method,
                        reason=reason,
                    )
                )
            return
        if not organized:
            return
        kinds: tuple[tuple[list[str], FileKind], ...] = (
            (media_list, "media"),
            (subtitle_list, "subtitle"),
        )
        files = tuple(
            OrganizedFile(_downloader_path(save_path, final.get(name, name)), kind)
            for names, kind in kinds
            for name in names
        )
        # Always publish if any file was renamed this round: after re-downloading the
        # same torrent the final paths are unchanged (#1158)
        if not final and _organized_published.get(torrent_hash) == files:
            return
        _organized_published[torrent_hash] = files
        plugin_host.publish(
            TorrentOrganized(
                torrent_hash=torrent_hash,
                bangumi_id=bangumi_id,
                files=files,
                downloader_id=self.client.instance_id,
            )
        )

    @staticmethod
    def _decide_conflict(request: ConflictRequest) -> ConflictDecision:
        # When the selected strategy is not registered (plugin disabled or tripped),
        # raises, or returns an invalid value, treat it as hold so old versions are
        # not deleted by mistake; plugin failures are already counted by the breaker
        policies = plugin_host.get_registry().providers(points.CONFLICT_POLICY)
        hold = policies["hold"]
        entry = policies.get(settings.plugins.slots.conflict_policy) or hold
        ok, decision = plugin_host.call_sync(
            entry,
            points.CONFLICT_POLICY,
            lambda policy: policy.decide(request),
            lambda result: isinstance(result, ConflictDecision),
        )
        return decision if ok else hold.factory().decide(request)

    async def _republish_organized(self, infos: list[dict], method: str) -> None:
        """Torrents already tagged ab:renamed are not organized again, but this
        process has not yet published their torrent.organized (after a restart; the
        event published by the previous process may not have been handled by
        subscribers): re-publish once from the current file names, making delivery
        at-least-once. Without a bus publishing is a no-op and no files are
        queried."""
        if not infos or plugin_host.get_bus() is None:
            return
        all_files = await asyncio.gather(
            *[self.client.get_torrent_files(info["hash"]) for info in infos]
        )
        for info, files in zip(infos, all_files):
            media_list, subtitle_list = check_files(files)
            if media_list:
                self._finish_torrent(info, media_list, subtitle_list, method, True)

    async def _batch_lookup_offsets(
        self, torrents_info: list[dict]
    ) -> dict[str, tuple[int, str]]:
        """Batch lookup offsets for all torrents in a single database session.

        Returns a dict mapping torrent_hash to (episode_offset, episode_type).
        """
        result: dict[str, tuple[int, str]] = {}
        if not torrents_info:
            return result

        try:
            async with Database() as db:
                # Collect all hashes for batch query
                hashes = [info["hash"] for info in torrents_info]
                torrent_records = await db.torrent.search_by_qb_hashes(hashes)
                # When one hash has records on several instances, this instance's
                # record wins (sorted last, overwriting)
                torrent_records.sort(
                    key=lambda r: r.downloader_id == self.client.instance_id
                )
                hash_to_bangumi_id = {
                    r.qb_hash: r.bangumi_id for r in torrent_records if r.bangumi_id
                }

                # Collect unique bangumi IDs to fetch
                bangumi_ids_to_fetch = set(hash_to_bangumi_id.values())

                # Also collect bangumi IDs from tags
                tag_bangumi_ids = {}
                for info in torrents_info:
                    tags = info.get("tags", "")
                    bangumi_id = self._parse_bangumi_id_from_tags(tags)
                    if bangumi_id:
                        tag_bangumi_ids[info["hash"]] = bangumi_id
                        bangumi_ids_to_fetch.add(bangumi_id)

                # Batch fetch all bangumi records
                bangumi_map = {}
                if bangumi_ids_to_fetch:
                    bangumi_records = await db.bangumi.search_ids(
                        list(bangumi_ids_to_fetch)
                    )
                    bangumi_map = {
                        b.id: b for b in bangumi_records if b and not b.deleted
                    }

                # Resolve via qb_hash/tag first (both already batched above,
                # O(1) queries regardless of torrent count).
                unresolved: list[dict] = []
                for info in torrents_info:
                    torrent_hash = info["hash"]

                    # 1. Try by qb_hash
                    bangumi_id = hash_to_bangumi_id.get(torrent_hash)
                    if bangumi_id and bangumi_id in bangumi_map:
                        b = bangumi_map[bangumi_id]
                        result[torrent_hash] = (b.episode_offset, b.episode_type)
                        continue

                    # 2. Try by tag
                    bangumi_id = tag_bangumi_ids.get(torrent_hash)
                    if bangumi_id and bangumi_id in bangumi_map:
                        b = bangumi_map[bangumi_id]
                        result[torrent_hash] = (b.episode_offset, b.episode_type)
                        continue

                    unresolved.append(info)

                # 3./4. Fall back to name/save_path matching for whatever is
                # left. Load the full bangumi list once (same idiom as
                # RSSEngine.refresh_rss / auto_tag_torrents) and match every
                # remaining torrent in memory, instead of querying per torrent.
                if unresolved:
                    bangumi_list = await db.bangumi.search_all()
                    save_path_index = build_save_path_index(bangumi_list)
                    for info in unresolved:
                        torrent_hash = info["hash"]
                        torrent_name = info["name"]
                        save_path = info["save_path"]

                        bangumi = match_bangumi_in_list(torrent_name, bangumi_list)
                        if not bangumi:
                            # normalize_save_path() folds "\\" -> "/" and strips
                            # trailing slashes, so one lookup covers every variation.
                            bangumi = save_path_index.get(
                                normalize_save_path(save_path)
                            )

                        if bangumi:
                            result[torrent_hash] = (
                                bangumi.episode_offset,
                                bangumi.episode_type,
                            )
                        else:
                            # Default: no offset
                            result[torrent_hash] = (0, "episode")

        except Exception as e:
            missing = [
                info["hash"] for info in torrents_info if info["hash"] not in result
            ]
            logger.warning(
                "Batch offset lookup failed; skipping rename for %d "
                "torrent(s) this cycle: %s",
                len(missing),
                e,
            )
            # Leave the unresolved torrents out of the map entirely so
            # rename() skips them instead of silently defaulting to offset 0,
            # which would apply a wrong offset instead of no offset.

        return result

    async def rename(self) -> list[Notification]:
        logger.debug("Start rename process.")
        configured = settings.plugins.slots.rename_strategy
        strategy = _rename_strategy(configured)
        # When the selected strategy is not registered (reload window, breaker
        # tripped, invalid template) files keep their original names, but those are
        # not final: they are renamed once the strategy is restored, and publishing
        # torrent.organized now would make subscribers (e.g. hardlink) process both
        # file names once each
        final_names = strategy.id == configured
        pending_infos = await self.client.get_torrent_info()
        # Owner counting and Saga recovery must see tasks outside the normal
        # Bangumi/completed filter (collections, paused tasks, changed category).
        all_infos = await self.client.get_torrent_info(
            category=None, status_filter=None
        )
        info_by_hash = {info["hash"]: info for info in all_infos}
        for info in pending_infos:
            info_by_hash.setdefault(info["hash"], info)
        all_infos = list(info_by_hash.values())
        # With a single instance do not filter by instance: the key contains a host
        # hash, and in-flight transactions must still resume after the host address
        # changes (same downloader); with multiple instances resume only this one's
        instance_key = self._downloader_type() if len(downloader_ids()) > 1 else None
        async with Database() as db:
            active_replacements = await db.rename_operation.list_active_replacements(
                instance_key
            )
        active_replacement_ids = {
            operation.new_task_id for operation in active_replacements
        }
        for operation in active_replacements:
            if operation.new_task_id not in info_by_hash:
                incoming_exists = await self.client.torrent_exists(
                    operation.new_task_id
                )
                if incoming_exists is None or incoming_exists:
                    # A failed/incomplete bulk snapshot must never be treated
                    # as proof that the incoming task disappeared.
                    continue
                await self._recover_missing_replacement(operation, all_infos)
                continue
            if not any(
                info.get("hash") == operation.new_task_id for info in pending_infos
            ):
                pending_infos.append(info_by_hash[operation.new_task_id])
        # `ab:renamed` is a real terminal marker.  Filter it before file and
        # offset queries; a later V2 still sees it lazily as a possible owner.
        torrents_info = [
            info
            for info in pending_infos
            if info.get("hash") in active_replacement_ids
            or not self._has_tag(info.get("tags"), _RENAMED_TAG)
        ]
        await self._republish_organized(
            [
                info
                for info in all_infos
                if info["hash"] not in _organized_published
                and info["hash"] not in active_replacement_ids
                and self._has_tag(info.get("tags"), _RENAMED_TAG)
            ],
            strategy.id,
        )
        renamed_info: list[Notification] = []
        if not torrents_info:
            logger.debug("Rename process finished: no pending torrents")
            return renamed_info

        all_files = await asyncio.gather(
            *[self.client.get_torrent_files(info["hash"]) for info in torrents_info]
        )
        offset_map = await self._batch_lookup_offsets(torrents_info)
        for info, files in zip(torrents_info, all_files):
            torrent_hash = info["hash"]
            torrent_name = info["name"]
            save_path = info["save_path"]
            if torrent_hash not in offset_map:
                # Offset lookup failed for this torrent this cycle (see
                # _batch_lookup_offsets) -- skip renaming rather than
                # guessing offset 0, which could misname episodes.
                logger.warning(
                    "Skipping %s: offset lookup failed this cycle",
                    torrent_name,
                )
                continue
            media_list, subtitle_list = check_files(files)
            bangumi_name, season = path_to_bangumi(
                save_path, torrent_name, self.client.instance.path
            )
            episode_offset, episode_type = offset_map[torrent_hash]
            kwargs = {
                "torrent_name": torrent_name,
                "bangumi_name": bangumi_name,
                "method": strategy,
                "season": season,
                "_hash": torrent_hash,
                "episode_offset": episode_offset,
                "episode_type": episode_type,
                "existing_tags": info.get("tags"),
            }
            if len(media_list) == 1:
                report = await self._process_single_torrent(
                    info=info,
                    files=files,
                    media_path=media_list[0],
                    all_infos=all_infos,
                    bangumi_name=bangumi_name,
                    season=season,
                    method=strategy,
                    episode_offset=episode_offset,
                    episode_type=episode_type,
                    # Only when the strategy actually used this round is the selected
                    # one: when unregistered and fallen back to none, files keep
                    # their names with no record or notification; those happen in the
                    # round after it is restored
                    notify_unchanged=final_names,
                )
                if report.notification:
                    renamed_info.append(report.notification)
                if report.result.succeeded:
                    if subtitle_list:
                        await self.rename_subtitles(
                            subtitle_list=subtitle_list, **kwargs
                        )
                    if strategy.id != NO_RENAME and torrent_hash not in self._skipped:
                        await self._mark_renamed(torrent_hash, info.get("tags"))
                self._finish_torrent(
                    info,
                    media_list,
                    subtitle_list,
                    strategy.id,
                    report.result.succeeded and final_names,
                )
            elif len(media_list) > 1:
                logger.info("Start rename collection")
                file_sizes = {f["name"]: f.get("size") or 0 for f in files}
                collection_complete = await self.rename_collection(
                    media_list=media_list,
                    file_sizes=file_sizes,
                    mark_complete=False,
                    torrent_info=info,
                    **kwargs,
                )
                if collection_complete and subtitle_list:
                    await self.rename_subtitles(subtitle_list=subtitle_list, **kwargs)
                if collection_complete:
                    if strategy.id != NO_RENAME and torrent_hash not in self._skipped:
                        await self._mark_renamed(torrent_hash, info.get("tags"))
                    await self.client.set_category(torrent_hash, "BangumiCollection")
                self._finish_torrent(
                    info,
                    media_list,
                    subtitle_list,
                    strategy.id,
                    collection_complete and final_names,
                )
            else:
                logger.warning(f"{torrent_name} has no media file")
        async with Database() as db:
            await db.rename_operation.prune_done(
                datetime.now(UTC) - timedelta(days=30),
                live_task_ids=set(info_by_hash),
                downloader_type=instance_key,
            )
        logger.debug("Rename process finished.")
        return renamed_info


async def rename_all() -> tuple[list[Notification], list[SystemEvent]]:
    """Run one rename round per downloader instance.

    Instances that cannot be reached (connection failure, rejected credentials,
    unregistered Provider) are skipped without affecting others; a transition from
    available to unavailable produces one :class:`DownloaderUnavailableEvent`.
    """
    renamed: list[Notification] = []
    events: list[SystemEvent] = []
    for instance_id in downloader_ids():
        client: DownloadClient | None = None
        try:
            client = DownloadClient(instance_id)
            await client.__aenter__()
        except Exception as e:
            logger.warning("Downloader %s unavailable, skipped: %s", instance_id, e)
            if instance_id not in _unavailable:
                _unavailable.add(instance_id)
                events.append(
                    DownloaderUnavailableEvent(
                        host=settings.downloader_instance(instance_id).host,
                        reason=(client.last_auth_error if client else None)
                        or "unreachable",
                        instance_id=instance_id,
                    )
                )
            continue
        _unavailable.discard(instance_id)
        renamer: Renamer | None = None
        try:
            renamer = Renamer(client)
            renamed += await renamer.rename()
        except Exception:
            # One failing instance must not take down renaming on the others
            logger.exception("Rename failed on downloader %s, skipped", instance_id)
        finally:
            if renamer is not None:
                events += renamer.events
            await client.__aexit__(None, None, None)
    return renamed, events
