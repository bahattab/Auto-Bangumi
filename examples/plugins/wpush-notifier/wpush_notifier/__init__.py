"""WPUSH notification channel.

POSTs JSON to the WPUSH API; success requires HTTP 2xx and ``code == 0`` in the
returned JSON.
API docs: https://wpush.cn/docs
"""

from collections.abc import Callable

import httpx2
from pydantic import BaseModel, Field

from ab_sdk import Plugin, points, provider, secret_field
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings

API_URL = "https://api.wpush.cn/api/v1/send"


class Options(BaseModel):
    apikey: str = secret_field(
        title="API Key", description="The apikey from the WPUSH console"
    )
    channel: str = Field(
        "wechat",
        title="Push channel",
        description="E.g. wechat, sms, mail; see the WPUSH docs",
    )
    topic_code: str = Field(
        "",
        title="Topic code",
        description="Optional: set topic_code to push to a group",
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
        if not opts.apikey:
            return False, "apikey is not set"
        payload = {
            "apikey": opts.apikey,
            "title": message.title,
            "content": message.body,
            "channel": opts.channel.strip() or "wechat",
        }
        if opts.topic_code.strip():
            payload["topic_code"] = opts.topic_code.strip()
        try:
            async with self.client_factory() as client:
                resp = await client.post(API_URL, json=payload)
        except httpx2.HTTPError as e:
            return False, f"Request failed: {e}"
        try:
            body = resp.json()
        except ValueError:
            body = None
        if resp.is_success and isinstance(body, dict) and body.get("code") == 0:
            return True, "ok"
        detail = body.get("message") if isinstance(body, dict) else None
        if not resp.is_success:
            # A gateway's error page is not JSON, so report the HTTP status first
            detail = f"HTTP {resp.status_code}" + (f", {detail}" if detail else "")
        return False, (
            f"WPUSH returned an error: {detail or 'response is not the expected JSON'}"
        )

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


class WPushNotifier(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    @provider(points.NOTIFIER, id="wpush")
    def channel(self) -> NotifierFactory:
        return lambda settings: Channel(self.config, settings, self.client_factory)
