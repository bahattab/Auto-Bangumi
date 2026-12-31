"""OneBot v11 notification channel.

POSTs JSON to ``{url}/send_private_msg`` or ``{url}/send_group_msg``; the message is
an array of message segments. The text is sent first; if it succeeds, posters are
enabled and the host provides a poster URL, the image is sent as a separate message.
Success requires HTTP 2xx and a response with ``status == "ok"`` or
``retcode == 0``. The send result reflects the text only: if the OneBot
implementation cannot fetch the poster, only the image is lost, and the delivered
text is not resent.
Protocol docs: https://github.com/botuniverse/onebot-11
"""

from collections.abc import Callable
from contextlib import suppress
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, Field

from ab_sdk import Plugin, points, provider, secret_field
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings


class Options(BaseModel):
    url: str = Field(
        "",
        title="API URL",
        description="OneBot v11 HTTP API URL, e.g. http://napcat:3000",
    )
    access_token: str = secret_field(
        title="Access Token", description="Optional: sent as Authorization: Bearer"
    )
    message_type: Literal["private", "group"] = Field("private", title="Message type")
    target: int = Field(
        0,
        title="Target",
        description="QQ number for private chat, group number for group chat",
    )
    send_poster: bool = Field(
        True,
        title="Send poster",
        description=(
            "Set base_url in the notification settings so that the host can provide "
            "a reachable poster URL"
        ),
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
        if not opts.url or not opts.target:
            return False, "API URL or target is not set"
        # The body of an episode notification already has the anime name; system
        # events keep title and body apart, so join them
        text = (
            message.body
            if message.kind == "episode"
            else f"{message.title}\n{message.body}"
        )
        try:
            async with self.client_factory() as client:
                ok, detail = await self._send(
                    client, [{"type": "text", "data": {"text": text}}]
                )
                # The SDK only gives a public poster URL (no local path), which the
                # OneBot implementation downloads itself; an image failure (including
                # a request error) does not affect the delivered text
                if ok and opts.send_poster and message.poster_url:
                    image = {"type": "image", "data": {"file": message.poster_url}}
                    with suppress(httpx2.HTTPError):
                        await self._send(client, [image])
        except httpx2.HTTPError as e:
            return False, f"Request failed: {e}"
        return ok, detail

    async def _send(
        self, client: httpx2.AsyncClient, segments: list[dict[str, Any]]
    ) -> tuple[bool, str]:
        opts = self.options
        id_key = "group_id" if opts.message_type == "group" else "user_id"
        headers = {}
        if opts.access_token:
            headers["Authorization"] = f"Bearer {opts.access_token}"
        resp = await client.post(
            f"{opts.url.rstrip('/')}/send_{opts.message_type}_msg",
            json={id_key: opts.target, "message": segments},
            headers=headers,
        )
        try:
            body = resp.json()
        except ValueError:
            body = None
        if (
            resp.is_success
            and isinstance(body, dict)
            and (body.get("status") == "ok" or body.get("retcode") == 0)
        ):
            return True, "ok"
        detail = (
            (body.get("wording") or body.get("msg")) if isinstance(body, dict) else None
        )
        if not resp.is_success:
            # A reverse proxy's error page is not JSON, so report the HTTP status first
            detail = f"HTTP {resp.status_code}" + (f", {detail}" if detail else "")
        return False, (
            f"OneBot returned an error: {detail or 'response is not the expected JSON'}"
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


class OneBotNotifier(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    @provider(points.NOTIFIER, id="onebot")
    def channel(self) -> NotifierFactory:
        return lambda settings: Channel(self.config, settings, self.client_factory)
