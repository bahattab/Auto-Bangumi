import logging

from module.database import Database
from module.database.bangumi import release_fits_bangumi
from module.downloader import (
    AddResult,
    DownloadClient,
    DownloaderPool,
    resolve_downloader_id,
)
from module.models import Bangumi, ResponseModel
from module.network import RequestContent
from module.rss import RSSEngine
from module.searcher import SearchTorrent

logger = logging.getLogger(__name__)


async def _ensure_bangumi_id(db: Database, data: Bangumi) -> bool:
    """Ensure ``data.id`` is usable: a new bangumi is inserted to get an id, a
    duplicate resolves to the existing row's id.

    ``add()`` returns False without filling in the id both for exact duplicates
    (title_raw+group_name) and semantic duplicates (merged into aliases). Without
    resolving the existing row, add_torrent's ab:<id> tag and the torrent row's
    bangumi_id link would both be lost and the torrent recorded as an orphan.

    A soft-deleted (disabled) row that is resolved gets re-enabled: explicitly
    subscribing/collecting a disabled rule can only mean the user wants it back;
    otherwise the torrent is either orphaned or attached to a row invisible to all
    downstream queries. An incoming id pointing to a row that no longer exists is
    cleared, so torrents do not hang on a dangling foreign key. Returns whether a
    new row was inserted (the caller uses it to decide whether to roll back by
    deleting on failure).
    """
    if await db.bangumi.add(data):
        return True
    existing = await db.bangumi.find_duplicate(data)
    if existing is None:
        existing = await db.bangumi.find_semantic_duplicate(data)
    if existing is not None:
        if existing.deleted:
            await db.bangumi.restore_one(existing.id)
        data.id = existing.id
    elif data.id is not None and await db.bangumi.search_id(data.id) is None:
        data.id = None  # ty: ignore[invalid-assignment]
    return False


class SeasonCollector:
    def __init__(self, client: DownloadClient):
        self.client = client

    async def collect_season(self, bangumi: Bangumi, link: str | None = None):
        logger.info(
            f"Start collecting {bangumi.official_title} Season {bangumi.season}..."
        )
        st = SearchTorrent()
        if not link:
            torrents = await st.search_season(bangumi)
        else:
            async with RequestContent() as req:
                torrents = await req.get_torrents(
                    link, bangumi.filter.replace(",", "|")
                )
            torrents = [t for t in torrents if release_fits_bangumi(t.name, bangumi)]
        # Manual season collection and eps_complete also go through torrent.filter
        torrents = [t for t in torrents if await RSSEngine.plugin_accepts(t, bangumi)]
        async with Database() as db:
            # The bangumi must be stored first to get an id: add_torrent uses it for
            # the ab:<id> tag, and torrent rows use it to link bangumi_id; otherwise
            # torrents are recorded as orphans and the track_orphans switch has no
            # effect at all on these "matched" torrents.
            # update() returns False when no existing row matches
            # bangumi.id (i.e. this is a brand-new bangumi), in which
            # case it needs to be inserted (or resolved to the existing
            # duplicate row) instead.
            inserted = False
            if bangumi.id is None or not await db.bangumi.update(bangumi):
                inserted = await _ensure_bangumi_id(db, bangumi)
            else:
                # update also succeeds with a payload carrying a disabled row's id:
                # explicit collection means the user wants it re-enabled, otherwise
                # torrents hang on an invisible row
                await db.bangumi.restore_one(bangumi.id)
            if await self.client.add_torrent(torrents, bangumi) is AddResult.ADDED:
                logger.info(
                    f"Collections of {bangumi.official_title} Season {bangumi.season} completed."
                )
                for torrent in torrents:
                    torrent.downloaded = True
                    torrent.bangumi_id = bangumi.id
                bangumi.eps_collect = True
                # Update only the single eps_collect field: when resolved to an
                # existing row, a whole-row update would overwrite the user's tuned
                # offset/filter with freshly parsed defaults
                if bangumi.id is not None:
                    await db.bangumi.mark_eps_collect(bangumi.id)
                await db.torrent.add_all(torrents)
                return ResponseModel(
                    status=True,
                    status_code=200,
                    msg_en=f"Collections of {bangumi.official_title} Season {bangumi.season} completed.",
                    msg_zh=f"收集 {bangumi.official_title} 第 {bangumi.season} 季完成。",
                )
            else:
                if inserted and bangumi.id is not None:
                    # On collection failure roll back the just-inserted row, leaving
                    # no ghost subscription rule
                    await db.bangumi.delete_one(bangumi.id)
                    bangumi.id = None  # ty: ignore[invalid-assignment]
                logger.warning(
                    f"Already collected {bangumi.official_title} Season {bangumi.season}."
                )
                return ResponseModel(
                    status=False,
                    status_code=406,
                    msg_en=f"Collection of {bangumi.official_title} Season {bangumi.season} failed.",
                    msg_zh=f"收集 {bangumi.official_title} 第 {bangumi.season} 季失败, 种子已经添加。",
                )

    @staticmethod
    async def subscribe_season(data: Bangumi, parser: str = "mikan"):
        async with Database() as db:
            engine = RSSEngine(db)
            data.added = True
            data.eps_collect = True
            await engine.add_rss(
                rss_link=data.rss_link,
                name=data.official_title,
                aggregate=False,
                parser=parser,
            )
            # Store first to get an id (resolving the existing row's id on duplicate
            # subscription): both add_torrent's ab:<id> tag and the torrent rows'
            # bangumi_id link in download_bangumi depend on it
            await _ensure_bangumi_id(db, data)
            return await engine.download_bangumi(data)


async def eps_complete():
    async with Database() as db:
        datas = await db.bangumi.not_complete()
        if datas:
            logger.info("Start collecting full season...")
            async with DownloaderPool() as downloaders:
                for data in datas:
                    if not data.eps_collect:
                        try:
                            client = await downloaders.get(
                                resolve_downloader_id(data.downloader_id)
                            )
                        except ConnectionError as e:
                            # Instance unavailable: skip this rule, retry next round
                            logger.warning(
                                "Skip collecting %s: %s", data.official_title, e
                            )
                            continue
                        await SeasonCollector(client).collect_season(data)
                    data.eps_collect = True
            await db.bangumi.update_all(datas)
