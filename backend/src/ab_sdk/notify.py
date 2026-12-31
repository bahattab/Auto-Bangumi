"""Notification channel contract.

A plugin returns a :data:`NotifierFactory` with
``@provider(points.NOTIFIER, id="mychannel")``. When the user adds a channel of that
``type`` in notification settings, the host builds a :class:`Notifier` from the entry.
Put channel credentials etc. in the plugin's own ``config_model`` (read via
``self.config``); the channel entry only carries templates and extra fields on it.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class NotifierSettings:
    """One channel entry in notification settings."""

    # Episode notification template ({{title}}/{{season}}/{{episode}}/{{poster_url}}),
    # may be empty
    template: str | None = None
    # Other fields on the channel entry beyond the common ones
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NotificationMessage:
    kind: Literal["episode", "event"]
    title: str
    body: str
    # The following are set only when kind == "episode"
    official_title: str | None = None
    season: int | None = None
    episode: int | float | None = None
    # Publicly accessible poster URL when notification.base_url is configured
    poster_url: str | None = None


class Notifier(Protocol):
    async def send(self, message: NotificationMessage) -> bool:
        """Deliver one message; return True on success."""
        ...

    async def test(self) -> tuple[bool, str]:
        """Send a test message; return (success, detail)."""
        ...


NotifierFactory = Callable[[NotifierSettings], Notifier]


@dataclass(frozen=True)
class RenderedMessage:
    """Message processed by ``message_template`` hooks: title and body of a system
    event before push.

    Initial values come from the event's ``describe()``; a hook returns a new
    RenderedMessage to rewrite it, or None for no change. Multiple hooks run by
    priority, each receiving the previous result.
    """

    title: str
    body: str
