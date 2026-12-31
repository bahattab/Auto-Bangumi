"""Example plugin: Synology Chat notification channel.

Sends the form field ``payload=<JSON>`` to a Chat incoming webhook (the only format
Synology Chat accepts). The JSON is ``{"text": ...}``, plus ``file_url`` when there
is a poster. Chat often returns HTTP 200 even when it rejects a request and reports
the result in ``success`` in the body, so both are checked.
"""

import json
from collections.abc import Callable

import httpx2
from pydantic import BaseModel

from ab_sdk import Plugin, points, provider, secret_field
from ab_sdk.notify import NotificationMessage, NotifierFactory, NotifierSettings


class Options(BaseModel):
    webhook_url: str = secret_field(
        title="Webhook URL",
        description=(
            "URL from Chat → Integration → Incoming Webhooks, includes the token"
        ),
    )


def accepted(resp: httpx2.Response) -> bool:
    """2xx and, if the body is JSON, its success is not false."""
    if not resp.is_success:
        return False
    try:
        body = resp.json()
    except ValueError:
        return True
    return not isinstance(body, dict) or body.get("success", True) is not False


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
        payload: dict[str, str] = {"text": f"{message.title}\n{message.body}"}
        if message.poster_url:
            payload["file_url"] = message.poster_url
        data = {"payload": json.dumps(payload, ensure_ascii=False)}
        try:
            async with self.client_factory() as client:
                resp = await client.post(self.options.webhook_url, data=data)
        except httpx2.HTTPError:
            return False
        return accepted(resp)

    async def test(self) -> tuple[bool, str]:
        ok = await self.send(
            NotificationMessage(
                kind="event", title="AutoBangumi", body="Notification test"
            )
        )
        return ok, "ok" if ok else "Send failed"


class SynologyChatNotifier(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    @provider(points.NOTIFIER, id="synology-chat")
    def channel(self) -> NotifierFactory:
        return lambda settings: Channel(self.config, settings, self.client_factory)
