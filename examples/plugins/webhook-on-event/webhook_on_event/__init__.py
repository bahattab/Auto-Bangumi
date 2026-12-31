"""Example plugin: event webhook.

Subscribes to all events (``@subscribe("*")``) and POSTs only the ``kind`` values
listed in the config to ``url``. The body is ``{"kind": ..., "data": {...}}``; when
``secret`` is configured, the header ``X-AB-Signature`` carries the HMAC-SHA256 (hex)
of the body.

An unreachable receiver is only logged: a webhook is an external service, and its
failure should not trip the plugin's circuit breaker.
"""

import hashlib
import hmac
import json
from collections.abc import Callable
from dataclasses import asdict

import httpx2
from pydantic import BaseModel, Field

from ab_sdk import Event, Plugin, secret_field, subscribe


class Options(BaseModel):
    url: str = Field("", title="Webhook URL", description="Nothing is sent if empty")
    events: list[str] = Field(
        default_factory=lambda: ["torrent.organized"],
        title="Events",
        description=(
            "Event kinds to send, e.g. torrent.organized, rss_failure; * means all"
        ),
    )
    secret: str = secret_field(
        title="Signing secret",
        description="If set, X-AB-Signature carries the HMAC-SHA256 of the body",
    )


def encode(event: Event) -> bytes:
    """Events are frozen dataclasses; ``default=str`` covers non-JSON types (Path)."""
    body = {"kind": event.kind, "data": asdict(event)}  # type: ignore[call-overload]
    return json.dumps(body, ensure_ascii=False, default=str).encode()


class WebhookOnEvent(Plugin[Options]):
    config_model = Options

    # Tests can replace this with a client that uses MockTransport
    client_factory: Callable[[], httpx2.AsyncClient] = staticmethod(
        lambda: httpx2.AsyncClient(timeout=10)
    )

    def wants(self, event: Event) -> bool:
        cfg = self.config
        return bool(cfg.url) and ("*" in cfg.events or event.kind in cfg.events)

    @subscribe("*")
    async def on_event(self, event: Event) -> None:
        if not self.wants(event):
            return
        body = encode(event)
        headers = {"Content-Type": "application/json"}
        if self.config.secret:
            mac = hmac.new(self.config.secret.encode(), body, hashlib.sha256)
            headers["X-AB-Signature"] = mac.hexdigest()
        try:
            async with self.client_factory() as client:
                resp = await client.post(self.config.url, content=body, headers=headers)
        except httpx2.HTTPError as e:
            self.ctx.log.warning("Webhook request failed: %s", e)
            return
        if not resp.is_success:
            self.ctx.log.warning("Webhook returned HTTP %s", resp.status_code)
