import asyncio
import logging
import re
from collections import defaultdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from ab_sdk import points
from module.conf import settings
from module.database import Database
from module.database.bangumi import (
    _groups_are_similar,
    match_bangumi_in_list,
    release_fits_bangumi,
)
from module.downloader import (
    AddResult,
    DownloadClient,
    DownloaderPool,
    resolve_downloader_id,
)
from module.models import Bangumi, ResponseModel, RSSItem, Torrent
from module.network import RequestContent
from module.notification.events import (
    DownloadFailureEvent,
    RssFailureEvent,
    SystemEvent,
)
from module.parser.analyser.selector import (
    parse_configured_release_title,
    parser_engine_snapshot,
)
from module.parser.analyser.tokenizer import (
    MediaType,
    ParsedRelease,
)
from module.parser.release_policy import preference_identity, preference_revision
from module.parser.title_parser import _apply_title_hooks
from module.plugin import host as plugin_host
from module.plugin.views import bangumi_info, torrent_info
from module.utils.filter_pattern import compile_filter

if TYPE_CHECKING:
    from .analyser import RSSAnalyser

logger = logging.getLogger(__name__)

# Delay between consecutive requests to the same host. Firing all feeds of one
# site at once gets the whole batch rate-limited with HTTP 429 (#1026).
RSS_PER_HOST_DELAY = 2.0

_PreferenceKey = tuple[int, MediaType, int, int | float]
_PreferenceRank = tuple[int, int]


def _resolution_matches(candidate: str | None, preferred: str | None) -> bool:
    """Compare resolutions for equality ("1080p" and "1080" are the same)."""
    if not candidate or not preferred:
        return False
    normalized_candidate = re.sub(r"[pP]$", "", candidate.strip())
    normalized_preferred = re.sub(r"[pP]$", "", preferred.strip())
    return normalized_candidate == normalized_preferred


def _preference_score(release: ParsedRelease, bangumi: Bangumi) -> int:
    """Score a candidate against the series' group/resolution preference: +1 per hit."""
    score = 0
    if bangumi.preferred_group and _groups_are_similar(
        release.group, bangumi.preferred_group
    ):
        score += 1
    if bangumi.preferred_resolution and _resolution_matches(
        release.resolution, bangumi.preferred_resolution
    ):
        score += 1
    return score


class RSSEngine:
    def __init__(self, db: Database):
        self.db = db
        self._filter_cache: dict[str, re.Pattern[str] | None] = {}

    @staticmethod
    async def _get_torrents(rss: RSSItem) -> list[Torrent]:
        async with RequestContent() as req:
            torrents = await req.get_torrents(rss.url)
            # Add RSS ID
            for torrent in torrents:
                torrent.rss_id = rss.id
        return torrents

    async def get_rss_torrents(self, rss_id: int) -> list[Torrent]:
        rss = await self.db.rss.search_id(rss_id)
        if rss:
            return await self.db.torrent.search_rss(rss_id)
        else:
            return []

    async def add_rss(
        self,
        rss_link: str,
        name: str | None = None,
        aggregate: bool = True,
        parser: str = "mikan",
        downloader_id: str | None = None,
    ):
        if not name:
            async with RequestContent() as req:
                name = await req.get_rss_title(rss_link)
                if not name:
                    return ResponseModel(
                        status=False,
                        status_code=406,
                        msg_en="Failed to get RSS title.",
                        msg_zh="无法获取 RSS 标题。",
                    )
        rss_data = RSSItem(
            name=name,
            url=rss_link,
            aggregate=aggregate,
            parser=parser,
            downloader_id=downloader_id,
        )
        if await self.db.rss.add(rss_data):
            return ResponseModel(
                status=True,
                status_code=200,
                msg_en="RSS added successfully.",
                msg_zh="RSS 添加成功。",
            )
        else:
            return ResponseModel(
                status=False,
                status_code=406,
                msg_en="RSS added failed.",
                msg_zh="RSS 添加失败。",
            )

    async def disable_list(self, rss_id_list: list[int]):
        await self.db.rss.disable_batch(rss_id_list)
        return ResponseModel(
            status=True,
            status_code=200,
            msg_en="Disable RSS successfully.",
            msg_zh="禁用 RSS 成功。",
        )

    async def enable_list(self, rss_id_list: list[int]):
        await self.db.rss.enable_batch(rss_id_list)
        return ResponseModel(
            status=True,
            status_code=200,
            msg_en="Enable RSS successfully.",
            msg_zh="启用 RSS 成功。",
        )

    async def delete_list(self, rss_id_list: list[int]):
        for rss_id in rss_id_list:
            await self.db.rss.delete(rss_id)
        return ResponseModel(
            status=True,
            status_code=200,
            msg_en="Delete RSS successfully.",
            msg_zh="删除 RSS 成功。",
        )

    async def _pull_rss_with_status(
        self, rss_item: RSSItem
    ) -> tuple[list[Torrent], str | None]:
        """Fetch all feed items (no dedup); aggregate analysis and download matching
        share it."""
        try:
            torrents = await self._get_torrents(rss_item)
            return torrents, None
        except Exception as e:
            logger.warning(f"Failed to fetch RSS {rss_item.name}: {e}")
            return [], str(e)

    def _get_filter_pattern(self, filter_str: str) -> re.Pattern[str] | None:
        if filter_str not in self._filter_cache:
            self._filter_cache[filter_str] = compile_filter(
                filter_str.split(","), re.IGNORECASE
            )
        return self._filter_cache[filter_str]

    def match_torrent(
        self, torrent: Torrent, bangumi_list: list[Bangumi]
    ) -> Bangumi | None:
        matched = match_bangumi_in_list(torrent.name, bangumi_list)
        if matched:
            # Only torrents passing the exclude filter get a bangumi_id: filtered-out
            # torrents must not be attached to the series, or OffsetScanner would
            # compute offset suggestions from episodes the user explicitly excluded.
            if matched.filter == "":
                torrent.bangumi_id = matched.id
                return matched
            pattern = self._get_filter_pattern(matched.filter)
            if pattern is None or not pattern.search(torrent.name):
                torrent.bangumi_id = matched.id
                return matched
        return None

    @staticmethod
    async def plugin_accepts(torrent: Torrent, bangumi: Bangumi) -> bool:
        """``torrent.filter``: after the rule's own exclude filter, plugins decide
        whether to download.

        Without plugin hooks, accept immediately with no extra parsing.
        """
        runner = plugin_host.hook_runner(points.TORRENT_FILTER)
        if runner is None:
            return True
        try:
            release = parse_configured_release_title(torrent.name)
        except Exception as e:
            # A parse failure must not abort the whole refresh in filtering; hooks get
            # None
            logger.debug("Cannot parse %s for plugin filters: %s", torrent.name, e)
            release = None
        if release is not None:
            # As when creating rules: filter hooks get the title.parsed-corrected result
            release = await _apply_title_hooks(release)
        verdict = await runner.filter(
            points.TORRENT_FILTER,
            torrent_info(torrent),
            release,
            bangumi_info(bangumi),
        )
        if not verdict.accept:
            logger.debug(
                "Plugin filter rejected %s: %s", torrent.name, verdict.reason or ""
            )
        return verdict.accept

    async def _apply_plugin_filters(
        self, torrents: list[Torrent], matches: list[Bangumi | None]
    ) -> list[Bangumi | None]:
        if plugin_host.hook_runner(points.TORRENT_FILTER) is None:
            return matches
        result: list[Bangumi | None] = []
        for torrent, matched in zip(torrents, matches):
            if matched is not None and not await self.plugin_accepts(torrent, matched):
                # Same as the exclude filter: rejected torrents aren't linked (see
                # match_torrent)
                torrent.bangumi_id = None
                matched = None
            result.append(matched)
        return result

    @staticmethod
    def _select_preference_skips(
        matched: list[tuple[Torrent, Bangumi]],
        preference_bangumi: dict[int, Bangumi],
        existing_downloaded: dict[int, list[Torrent]],
    ) -> set[int]:
        """Dedup by the series' group/resolution preference: per episode, keep only the
        best-matching release.

        Only affects series with ``preferred_group`` or ``preferred_resolution`` set;
        series without preferences are unaffected (old behavior: every subtitle group
        downloads all episodes).

        Rules:
        - Content identity includes media type, normalized season and episode, so main
          episodes, other seasons and specials don't collide.
        - If a version of the content is already downloaded, a new one is kept only with
          a higher preference score, or an equal score and a higher revision; preference
          match always outranks revision.
        - With several candidates for the same content in a batch, keep only the
        top-ranked one.
        - Candidates without a safe single-episode identity are not deduped and always
          kept (conservative fallback, so a parse failure or treating a
          Movie/batch/PV as a single episode doesn't cause missed downloads).

        Returns the ids of torrent objects to skip (``id(torrent)``), for the caller to
        filter within this ``refresh_rss`` run; nothing persists across requests.
        """
        skip_ids: set[int] = set()
        candidate_ids = {b.id for _, b in matched if b.id in preference_bangumi}
        if not candidate_ids:
            # No preferred-series candidates in this batch: skip parsing downloaded ones
            return skip_ids

        # Downloaded versions: best (preference score, revision) per content identity.
        # Only parse series that have candidates in this batch.
        existing_best: dict[_PreferenceKey, _PreferenceRank] = {}
        for bangumi_id, torrents in existing_downloaded.items():
            bangumi = preference_bangumi.get(bangumi_id)
            if not bangumi or bangumi_id not in candidate_ids:
                continue
            for torrent in torrents:
                release = parse_configured_release_title(torrent.name)
                if release is None:
                    continue
                identity = preference_identity(release, default_season=bangumi.season)
                if identity is None:
                    continue
                key = (bangumi_id, identity[0], identity[1], identity[2])
                rank = (
                    _preference_score(release, bangumi),
                    preference_revision(release),
                )
                previous = existing_best.get(key)
                if previous is None or rank > previous:
                    existing_best[key] = rank

        # This batch's candidates, grouped by (bangumi_id, media_type, season, episode).
        batch_groups: dict[_PreferenceKey, list[tuple[Torrent, _PreferenceRank]]] = (
            defaultdict(list)
        )
        for torrent, bangumi in matched:
            if bangumi.id is None or bangumi.id not in preference_bangumi:
                continue
            release = parse_configured_release_title(torrent.name)
            if release is None:
                continue
            identity = preference_identity(release, default_season=bangumi.season)
            if identity is None:
                continue
            key = (bangumi.id, identity[0], identity[1], identity[2])
            rank = (
                _preference_score(release, bangumi),
                preference_revision(release),
            )
            batch_groups[key].append((torrent, rank))

        for key, candidates in batch_groups.items():
            best_rank = max(rank for _, rank in candidates)
            best_torrent = next(t for t, rank in candidates if rank == best_rank)
            prior_best = existing_best.get(key)
            keep_best = prior_best is None or best_rank > prior_best
            for torrent, _rank in candidates:
                if torrent is best_torrent and keep_best:
                    continue
                skip_ids.add(id(torrent))

        return skip_ids

    async def refresh_rss(
        self,
        downloaders: DownloaderPool,
        rss_id: int | None = None,
        analyser: RSSAnalyser | None = None,
    ) -> list[SystemEvent]:
        """Refresh feeds with one parser engine for the complete workflow.

        Matched torrents go to the rule's downloader instance, else the feed's, else
        the default instance.
        With ``analyser``, the same fetch first generates new rules for aggregate feeds.
        """
        with parser_engine_snapshot():
            return await self._refresh_rss(downloaders, rss_id, analyser)

    async def _analyse_aggregate(
        self,
        analyser: RSSAnalyser,
        item_results: list[tuple[RSSItem, tuple[list[Torrent], str | None]]],
        bangumi_list: list[Bangumi],
    ) -> list[Bangumi]:
        """Generate new rules for aggregate feeds; return the list to match against."""
        for rss_item, (torrents, error) in item_results:
            if not rss_item.aggregate or error:
                continue
            try:
                if await analyser.rss_to_data(rss_item, torrents, self, bangumi_list):
                    # New rules must be matchable by later feeds and this round's
                    # downloads
                    bangumi_list = await self.db.bangumi.search_all()
            except Exception:
                # Expected only if the RSS really was deleted via the API during
                # iteration; other exceptions may be real bugs and need a full traceback
                # at WARNING.
                if await self.db.rss.search_id(rss_item.id) is None:
                    logger.debug(
                        "Skipping RSS id=%s, deleted during iteration",
                        rss_item.id,
                    )
                else:
                    logger.warning(
                        "Error analysing RSS id=%s (%s)",
                        rss_item.id,
                        rss_item.url,
                        exc_info=True,
                    )
        return bangumi_list

    async def _refresh_rss(
        self,
        downloaders: DownloaderPool,
        rss_id: int | None = None,
        analyser: RSSAnalyser | None = None,
    ) -> list[SystemEvent]:
        # Get All RSS Items
        if not rss_id:
            rss_items: list[RSSItem] = await self.db.rss.search_active()
        else:
            rss_item = await self.db.rss.search_id(rss_id)
            rss_items = [rss_item] if rss_item else []
        # From RSS Items, fetch all torrents: parallel across hosts, serial
        # (with a delay) within one host so the site never sees a burst (#1026).
        logger.debug("Get %s RSS items", len(rss_items))
        semaphore = asyncio.Semaphore(5)

        async def _pull_host_group(items: list[RSSItem]):
            group_results = []
            for i, item in enumerate(items):
                if i and RSS_PER_HOST_DELAY:
                    await asyncio.sleep(RSS_PER_HOST_DELAY)
                async with semaphore:
                    group_results.append(await self._pull_rss_with_status(item))
            return group_results

        host_groups: dict[str, list[RSSItem]] = defaultdict(list)
        for item in rss_items:
            host_groups[urlparse(item.url).netloc].append(item)
        group_lists = list(host_groups.values())
        grouped_results = await asyncio.gather(
            *[_pull_host_group(items) for items in group_lists]
        )
        item_results = [
            (item, result)
            for items, results in zip(group_lists, grouped_results)
            for item, result in zip(items, results)
        ]
        now = datetime.now(UTC).isoformat()
        # Load the active bangumi list once per refresh cycle and match every
        # torrent against it in memory (this is the job the old module-level
        # TTL cache existed to do).
        bangumi_list = await self.db.bangumi.search_all()
        if analyser is not None:
            bangumi_list = await self._analyse_aggregate(
                analyser, item_results, bangumi_list
            )
        events: list[SystemEvent] = []

        # Bangumi with a release-group/resolution preference need per-episode
        # dedup; everyone else keeps the old "download every match" behavior.
        preference_bangumi = {
            b.id: b
            for b in bangumi_list
            if b.id is not None and (b.preferred_group or b.preferred_resolution)
        }

        # First pass: match every torrent against the bangumi list (this also
        # tags torrent.bangumi_id as a side effect) without downloading yet,
        # so preference dedup can see the whole batch before anything is
        # added to the download client.
        item_matches: list[
            tuple[RSSItem, list[Torrent], str | None, list[Bangumi | None]]
        ] = []
        for rss_item, (torrents, error) in item_results:
            try:
                new_torrents = await self.db.torrent.check_new(torrents)
            except Exception as e:
                # A DB query error fails only this feed; other feeds proceed as usual
                logger.warning(f"Failed to dedup RSS {rss_item.name}: {e}")
                new_torrents, error = [], str(e)
            matches = [self.match_torrent(t, bangumi_list) for t in new_torrents]
            matches = await self._apply_plugin_filters(new_torrents, matches)
            item_matches.append((rss_item, new_torrents, error, matches))

        matched_pairs = [
            (torrent, matched)
            for _, new_torrents, _, matches in item_matches
            for torrent, matched in zip(new_torrents, matches)
            if matched is not None
        ]
        # Load downloaded versions only for preferred series with candidates in this
        # batch; no query without candidates
        candidate_ids = {
            b.id
            for _, b in matched_pairs
            if b.id is not None and b.id in preference_bangumi
        }
        existing_downloaded: dict[int, list[Torrent]] = {}
        if candidate_ids:
            existing_downloaded = (
                await self.db.torrent.search_downloaded_by_bangumi_ids(
                    list(candidate_ids)
                )
            )
        skip_ids = self._select_preference_skips(
            matched_pairs, preference_bangumi, existing_downloaded
        )

        # Process results sequentially (DB operations)
        for rss_item, new_torrents, error, matches in item_matches:
            # Update connection status. Only notify on the working->error
            # transition (previous_status read before it's overwritten below),
            # not on every tick a feed stays broken.
            previous_status = rss_item.connection_status
            rss_item.connection_status = "error" if error else "healthy"
            rss_item.last_checked_at = now
            rss_item.last_error = error
            self.db.add(rss_item)
            if error and previous_status != "error":
                events.append(
                    RssFailureEvent(
                        rss_name=rss_item.name or rss_item.url,
                        rss_url=rss_item.url,
                        error=error,
                    )
                )
            failed_ids: set[int] = set()
            for torrent, matched_data in zip(new_torrents, matches):
                if matched_data:
                    if id(torrent) in skip_ids:
                        logger.debug(
                            "Skip %s: worse/duplicate release for an "
                            "already-downloaded episode of %s",
                            torrent.name,
                            matched_data.official_title,
                        )
                        continue
                    try:
                        client = await downloaders.get(
                            resolve_downloader_id(
                                matched_data.downloader_id, rss_item.downloader_id
                            )
                        )
                    except ConnectionError as e:
                        # Instance unavailable: don't store, retry next round; the
                        # rename round reports the unavailability
                        logger.warning("Skip %s: %s", torrent.name, e)
                        failed_ids.add(id(torrent))
                        continue
                    result = await client.add_torrent(torrent, matched_data)
                    if result is AddResult.FAILED:
                        # Delivery failed: don't store (check_new dedups by URL, so a
                        # stored one would never be processed again); next refresh the
                        # torrent is still in the feed, gets rematched and retried; also
                        # send a failure notification.
                        failed_ids.add(id(torrent))
                        events.append(
                            DownloadFailureEvent(
                                official_title=matched_data.official_title,
                                torrent_name=torrent.name,
                            )
                        )
                    else:
                        # ADDED and DUPLICATE (same torrent already in the downloader)
                        # both count as success; no failure notification for a healthy
                        # duplicate.
                        logger.debug(
                            "Add torrent %s to client (%s)",
                            torrent.name,
                            result.value,
                        )
                        torrent.downloaded = True
            # Add all torrents to database (except failed deliveries, left for retry)
            to_persist = [t for t in new_torrents if id(t) not in failed_ids]
            if not settings.bangumi_manage.track_orphans:
                # Don't record unmatched torrents: check_new sees them every round and
                # they are rematched in memory (cheap), so a later rule immediately
                # catches old episodes still in the feed
                to_persist = [t for t in to_persist if t.bangumi_id is not None]
            await self.db.torrent.add_all(to_persist)
        await self.db.commit()
        return events

    async def download_bangumi(self, bangumi: Bangumi):
        async with RequestContent() as req:
            torrents = await req.get_torrents(
                bangumi.rss_link, bangumi.filter.replace(",", "|")
            )
            torrents = [t for t in torrents if release_fits_bangumi(t.name, bangumi)]
            if plugin_host.hook_runner(points.TORRENT_FILTER) is not None:
                torrents = [
                    t for t in torrents if await self.plugin_accepts(t, bangumi)
                ]
            if torrents:
                async with DownloadClient(
                    resolve_downloader_id(bangumi.downloader_id)
                ) as client:
                    result = await client.add_torrent(torrents, bangumi)
                    if result is AddResult.FAILED:
                        return ResponseModel(
                            status=False,
                            status_code=502,
                            msg_en=(f"Download {bangumi.official_title} failed."),
                            msg_zh=f"下载 {bangumi.official_title} 失败。",
                        )
                    for torrent in torrents:
                        torrent.downloaded = True
                        # Link bangumi_id so matched torrents aren't recorded as orphans
                        if bangumi.id is not None:
                            torrent.bangumi_id = bangumi.id
                    await self.db.torrent.add_all(torrents)
                    return ResponseModel(
                        status=True,
                        status_code=200,
                        msg_en=f"Download {bangumi.official_title} successfully.",
                        msg_zh=f"下载 {bangumi.official_title} 成功。",
                    )
            else:
                return ResponseModel(
                    status=False,
                    status_code=406,
                    msg_en=f"Download {bangumi.official_title} failed.",
                    msg_zh=f"下载 {bangumi.official_title} 失败。",
                )
