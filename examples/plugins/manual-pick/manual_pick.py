"""Example plugin: manual torrent pick (acceptance demo for the frontend slot
``bangumi.detail.tab``).

The frontend component (``web/index.js``) lists the torrents of a rule through the
host's read-only API. The pick is saved to the plugin's key-value store through this
plugin's own route ``/api/v1/plugins/manual-pick/picks/<bangumi_id>``, which then
publishes the ``manual-pick.picked`` event; open detail pages receive it through
``host.events.on`` and refresh. SDK 0.x has no API to make the downloader download a
specific torrent, so this only records the pick and does not start a download.
"""

from dataclasses import dataclass
from typing import ClassVar

from fastapi import APIRouter
from pydantic import BaseModel

from ab_sdk import Event, Plugin, points, provider


@dataclass(frozen=True, slots=True)
class Picked(Event):
    kind: ClassVar[str] = "manual-pick.picked"

    bangumi_id: int
    torrent_id: int


class Pick(BaseModel):
    torrent_id: int


class ManualPick(Plugin):
    @provider(points.API_ROUTER, id="api")
    def api(self) -> APIRouter:
        router = APIRouter()

        @router.get("/picks/{bangumi_id}")
        async def get_pick(bangumi_id: int) -> dict[str, int | None]:
            return {"torrent_id": await self.ctx.kv.get(f"pick:{bangumi_id}")}

        @router.put("/picks/{bangumi_id}")
        async def put_pick(bangumi_id: int, body: Pick) -> dict[str, int]:
            await self.ctx.kv.set(f"pick:{bangumi_id}", body.torrent_id)
            self.ctx.bus.publish(
                Picked(bangumi_id=bangumi_id, torrent_id=body.torrent_id)
            )
            return {"torrent_id": body.torrent_id}

        return router
