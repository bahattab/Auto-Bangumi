"""Builtin plugin: tell the media server to refresh its library after a torrent is
organized (subscribes ``torrent.organized``).

After the first event it waits ``delay`` seconds; all torrents organized meanwhile
are merged into one refresh request. Also subscribes to the hardlink plugin's
``hardlink.linked``: refresh again once files are in the library.
Does nothing without a server URL or API key, so being enabled by default is harmless.

``torrent.organized`` is delivered "at least once": organized torrents in the
downloader are republished after each process restart, so when configured there is at
most one extra (merged) refresh after a restart.
"""

import asyncio
import contextlib
from collections.abc import Callable
from typing import Literal

import httpx2
from pydantic import BaseModel, Field

from ab_sdk import Plugin, PluginContext, secret_field, subscribe
from ab_sdk.events import Event, TorrentOrganized

ServerType = Literal["jellyfin", "emby", "plex"]


class Options(BaseModel):
    server: ServerType = Field(default="jellyfin", title="Server type")
    url: str = Field(
        default="",
        title="Server URL",
        description=(
            "e.g. http://192.168.1.10:8096 (Plex default port 32400); "
            "empty disables refresh"
        ),
    )
    api_key: str = secret_field(
        title="API Key",
        description="Jellyfin / Emby API key, or Plex X-Plex-Token",
    )
    delay: float = Field(
        default=30,
        ge=0,
        le=3600,
        title="Delay (seconds)",
        description=(
            "How long to wait after an organized event before refreshing; events in "
            "between are merged into one refresh"
        ),
    )


def build_request(options: Options) -> tuple[str, str, dict[str, str]]:
    """Return (HTTP method, URL, headers)."""
    base = options.url.strip().rstrip("/")
    key = options.api_key
    if options.server == "plex":
        return "GET", f"{base}/library/sections/all/refresh", {"X-Plex-Token": key}
    if options.server == "emby":
        return "POST", f"{base}/emby/Library/Refresh", {"X-Emby-Token": key}
    return (
        "POST",
        f"{base}/Library/Refresh",
        {"Authorization": f'MediaBrowser Token="{key}"'},
    )


class MediaServerRefresh(Plugin[Options]):
    config_model = Options

    def __init__(self, ctx: PluginContext) -> None:
        super().__init__(ctx)
        self._pending: asyncio.Task[None] | None = None
        # Events arrived after the refresh was sent: schedule another one after it
        self._again = False
        # Tests may swap in a client with MockTransport
        self.client_factory: Callable[[], httpx2.AsyncClient] = lambda: (
            httpx2.AsyncClient(timeout=10)
        )

    @property
    def configured(self) -> bool:
        return bool(self.config.url.strip() and self.config.api_key)

    async def teardown(self) -> None:
        if self._pending is not None and not self._pending.done():
            self._pending.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pending
        self._pending = None

    @subscribe(TorrentOrganized.kind)
    async def on_organized(self, event: TorrentOrganized) -> None:
        self._schedule(event.kind)

    # Published by the hardlink plugin after placing files; a cross-disk copy can take
    # longer than delay, so refresh again when done (events in between merge too)
    @subscribe("hardlink.linked")
    async def on_linked(self, event: Event) -> None:
        self._schedule(event.kind)

    def _schedule(self, kind: str) -> None:
        if not self.configured:
            return
        if self._pending is None or self._pending.done():
            self.ctx.log.debug("received %s, scheduling a library refresh", kind)
            self._pending = asyncio.create_task(self._refresh_later())
        else:
            self._again = True

    async def _refresh_later(self) -> None:
        again = True
        while again:
            await asyncio.sleep(self.config.delay)
            # Events arriving during the wait are covered by this refresh
            self._again = False
            try:
                await self.refresh()
            except Exception as e:
                self.ctx.log.warning("Library refresh failed: %s", e)
            again = self._again

    async def refresh(self) -> bool:
        method, url, headers = build_request(self.config)
        async with self.client_factory() as client:
            resp = await client.request(method, url, headers=headers)
        if resp.is_success:
            self.ctx.log.info("Asked %s to refresh the library", self.config.server)
            return True
        self.ctx.log.warning(
            "%s library refresh failed: HTTP %s", self.config.server, resp.status_code
        )
        return False
