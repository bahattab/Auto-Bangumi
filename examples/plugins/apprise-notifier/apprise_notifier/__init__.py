"""Apprise notification channel.

Does not depend on the apprise library. It calls a self-hosted Apprise API server
(the caronc/apprise image):

- With ``urls`` set: a stateless ``POST {server}/notify/`` whose body carries the
  Apprise URLs;
- Otherwise ``config_key``: ``POST {server}/notify/{config_key}``, with the URLs
  stored on the server.

Any HTTP 2xx is success. API docs: https://github.com/caronc/apprise-api
"""

from collections.abc import Callable
from typing import Any

import httpx2
from pydantic import BaseModel, Field

from ab_sdk import Plugin, points, provider, secret_field
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings


class Options(BaseModel):
    server: str = Field(
        "http://apprise:8000",
        title="Server",
        description="Apprise API server address",
    )
    # The URLs contain tokens, so they are masked as a secret field
    urls: str = secret_field(
        title="Apprise URL",
        description="Separate multiple Apprise URLs with commas or newlines",
    )
    config_key: str = Field(
        "",
        title="Config key",
        description="Server-side config to use when no Apprise URL is set",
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

    async def _post(self, message: NotificationMessage) -> tuple[bool, str]:
        opts = self.options
        server = opts.server.rstrip("/")
        payload: dict[str, Any] = {"title": message.title, "body": message.body}
        urls = [u.strip() for u in opts.urls.replace("\n", ",").split(",")]
        urls = [u for u in urls if u]
        if urls:
            url = f"{server}/notify/"
            # Apprise accepts a comma-separated URL string
            payload["urls"] = ",".join(urls)
        elif opts.config_key:
            url = f"{server}/notify/{opts.config_key}"
        else:
            return False, "Enter an Apprise URL or a config key"
        try:
            async with self.client_factory() as client:
                resp = await client.post(url, json=payload)
        except httpx2.HTTPError as e:
            return False, f"Request failed: {e}"
        if resp.is_success:
            return True, "ok"
        return False, f"Apprise returned HTTP {resp.status_code}: {resp.text[:200]}"

    async def send(self, message: NotificationMessage) -> bool:
        ok, _ = await self._post(message)
        return ok

    async def test(self) -> tuple[bool, str]:
        return await self._post(
            NotificationMessage(
                kind="event",
                title="AutoBangumi notification test",
                body="Test successful!",
            )
        )


class AppriseNotifier(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    @provider(points.NOTIFIER, id="apprise")
    def channel(self) -> NotifierFactory:
        return lambda settings: Channel(self.config, settings, self.client_factory)
