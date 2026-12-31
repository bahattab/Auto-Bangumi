"""Single-tick logic of the periodic tasks.

Each function is the loop body from the former ``sub_thread.py``, with the ``self``
dependency removed in favor of explicit parameter injection. Exceptions are caught
uniformly by :class:`PeriodicTask`, so there is no top-level try here.
"""

import asyncio
import logging

from module.conf import settings
from module.database import Database
from module.downloader import DownloaderPool
from module.manager import TorrentManager, eps_complete
from module.manager.renamer import rename_all
from module.notification import NotificationManager, UpdateAvailableEvent
from module.rss import RSSAnalyser, RSSEngine
from module.update.updater import updater

from .offset_scanner import OffsetScanner

logger = logging.getLogger(__name__)


async def rss_tick(analyser: RSSAnalyser, notifier: NotificationManager) -> None:
    """Analyse aggregate RSS feeds and refresh the RSS engine once."""
    async with DownloaderPool() as downloaders, Database() as db:
        # Each subscription is fetched only once per round; aggregate analysis and
        # download matching share the result (#1026)
        events = await RSSEngine(db).refresh_rss(downloaders, analyser=analyser)
    if events:
        # The notification center requires events to always reach the notifier
        # (send_event stores them first, then decides whether to send them out per
        # settings.notification.enable).
        # One provider's exception never blocks another event (send_event
        # itself gathers across providers); gathering across events too
        # means a tick with several RSS failures doesn't serialize their
        # notification latency (#1026 fallout: many feeds can fail in the
        # same tick when a whole host is unreachable).
        await asyncio.gather(*[notifier.send_event(e) for e in events])
    if settings.bangumi_manage.eps_complete:
        await eps_complete()


async def rename_tick(notifier: NotificationManager) -> None:
    """Rename completed downloads on every downloader instance and notify."""
    renamed_info, rename_events = await rename_all()
    if rename_events:
        await asyncio.gather(*[notifier.send_event(event) for event in rename_events])
    if settings.notification.enable and renamed_info:
        # Gather across renamed items so a batch rename (e.g. first import of
        # a season) doesn't serialize N notification round-trips.
        await asyncio.gather(*[notifier.send_all(info) for info in renamed_info])


async def offset_scan_tick(notifier: NotificationManager) -> None:
    """Scan all bangumi for season/episode offset mismatches."""
    # Scan results are logged by OffsetScanner.scan_all itself; no second line here
    scanner = OffsetScanner()
    events = await scanner.scan_all()
    if events:
        await asyncio.gather(*[notifier.send_event(e) for e in events])


async def update_check_tick(notifier: NotificationManager) -> None:
    """Check GitHub Releases once a day; write to the notification center when a new
    version is found.

    ``UpdateAvailableEvent.once=True`` (deduplicated by latest version), so each
    version is announced only once ever; check failures (network/rate limit) are
    skipped silently to avoid false reports every day.
    """
    result = await updater.check_update(settings.update.channel, force=False)
    if result.error:
        logger.debug("Update check failed: %s", result.error)
        return
    if not result.has_update:
        return
    await notifier.send_event(
        UpdateAvailableEvent(
            current=result.current,
            latest=result.latest or "",
            channel=result.channel,
            notes=result.notes or "",
        )
    )


async def calendar_tick() -> None:
    """Refresh bangumi calendar metadata."""
    async with Database() as db:
        manager = TorrentManager(db)
        resp = await manager.refresh_calendar()
        # Success is already logged by TorrentManager.refresh_calendar (with the
        # update count)
        if not resp.status:
            logger.warning("Calendar refresh failed: %s", resp.msg_en)
