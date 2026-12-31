"""Example plugin: ntfy notification channel.

The channel credentials live in the plugin's own config (``server``, ``topic``,
``token``); the channel entry only carries the generic template. ``send`` returns
``False``, without raising, when the backend rejects a message.
"""

from collections.abc import Callable

import httpx2
from pydantic import BaseModel, Field

from ab_sdk import Plugin, points, provider, secret_field
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings


class Options(BaseModel):
    server: str = Field("https://ntfy.sh", title="Server")
    topic: str = Field("", title="Topic")
    token: str = secret_field(
        title="Access token", description="Bearer token for private topics"
    )


class Channel:
    def __init__(
        self,
        options: Options,
        settings: NotifierSettings,
        client_factory: Callable[[], httpx2.AsyncClient],
    ) -> None:
        self.options = options
        self.settings = settings
        self.client_factory = client_factory

    async def send(self, message: NotificationMessage) -> bool:
        opts = self.options
        if not opts.topic:
            return False
        # Titles can contain Chinese: httpx2 str header values must be ASCII, so
        # send UTF-8 as bytes
        headers = {b"Title": message.title.encode("utf-8")}
        if opts.token:
            headers[b"Authorization"] = f"Bearer {opts.token}".encode()
        try:
            async with self.client_factory() as client:
                resp = await client.post(
                    f"{opts.server.rstrip('/')}/{opts.topic}",
                    content=message.body.encode("utf-8"),
                    headers=headers,
                )
        except httpx2.HTTPError:
            return False
        return resp.is_success

    async def test(self) -> tuple[bool, str]:
        ok = await self.send(
            NotificationMessage(
                kind="event", title="AutoBangumi", body="Notification test"
            )
        )
        return ok, "ok" if ok else "Send failed"


class NtfyNotifier(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    @provider(points.NOTIFIER, id="ntfy")
    def channel(self) -> NotifierFactory:
        return lambda settings: Channel(self.config, settings, self.client_factory)
