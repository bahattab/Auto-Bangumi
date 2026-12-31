"""Example plugin: Slack notification channel.

POSTs ``{"text": "*title*\\nbody"}`` (Slack mrkdwn) to an Incoming Webhook. With a
poster it also adds ``blocks``: a text section and an image, keeping ``text`` as the
summary in phone notifications. Slack returns HTTP 200 with the body ``ok`` on
success, and 4xx with an error code (e.g. ``invalid_token``) on failure.
If Slack cannot fetch the poster image it rejects the whole message (HTTP 400
``invalid_blocks``); only in that case is it retried once without ``blocks``, as
text only. Other failures such as an invalid token or rate limiting are not retried,
to avoid sending duplicates.
"""

from collections.abc import Callable
from typing import Any

import httpx2
from pydantic import BaseModel

from ab_sdk import Plugin, points, provider, secret_field
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings


class Options(BaseModel):
    webhook_url: str = secret_field(
        title="Webhook URL",
        description=(
            "Incoming Webhook URL of the Slack app, like "
            "https://hooks.slack.com/services/..."
        ),
    )


def escape(text: str) -> str:
    """mrkdwn only requires escaping these three (& is common in anime names)."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_body(message: NotificationMessage) -> dict[str, Any]:
    text = f"*{escape(message.title)}*\n{escape(message.body)}"
    body: dict[str, Any] = {"text": text}
    if message.poster_url:
        body["blocks"] = [
            {"type": "section", "text": {"type": "mrkdwn", "text": text}},
            {
                "type": "image",
                "image_url": message.poster_url,
                "alt_text": message.title,
            },
        ]
    return body


def _ok(resp: httpx2.Response) -> bool:
    return resp.is_success and resp.text == "ok"


def _blocks_rejected(resp: httpx2.Response) -> bool:
    """Slack rejected the blocks (e.g. image not downloadable).

    ``invalid_blocks_format`` belongs to the same category.
    """
    return resp.status_code == 400 and "invalid_blocks" in resp.text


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
        if not self.options.webhook_url:
            return False
        body = slack_body(message)
        try:
            async with self.client_factory() as client:
                resp = await client.post(self.options.webhook_url, json=body)
                if "blocks" in body and _blocks_rejected(resp):
                    resp = await client.post(
                        self.options.webhook_url, json={"text": body["text"]}
                    )
        except httpx2.HTTPError:
            return False
        return _ok(resp)

    async def test(self) -> tuple[bool, str]:
        ok = await self.send(
            NotificationMessage(
                kind="event", title="AutoBangumi", body="Notification test"
            )
        )
        return ok, "ok" if ok else "Send failed"


class SlackNotifier(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    @provider(points.NOTIFIER, id="slack")
    def channel(self) -> NotifierFactory:
        return lambda settings: Channel(self.config, settings, self.client_factory)
