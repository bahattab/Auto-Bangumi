"""Persistence sink of the in-app notification center.

``record_event`` stores a SystemEvent (``async with Database()``,
session-per-operation); ``inbox_revision`` is an in-process monotonic revision,
bumped by every store/read/delete, which publishes :class:`InboxChanged` on the
event bus. SSE connections subscribe to it and query the DB for the unread count
only then (replacing the old 3s revision-comparison polling).
AB is a single process, so an in-process counter suffices.
"""

import json
import logging
from dataclasses import dataclass
from typing import ClassVar

from ab_sdk import Event
from module.database import Database
from module.notification.events import SystemEvent
from module.plugin.host import publish

logger = logging.getLogger(__name__)

INBOX_KEEP = 500

_revision: int = 1


@dataclass(frozen=True, slots=True)
class InboxChanged(Event):
    """The notification center changed (new, read, deleted); ``revision`` is new."""

    kind: ClassVar[str] = "inbox.changed"
    revision: int


def inbox_revision() -> int:
    return _revision


def bump_inbox_revision() -> None:
    global _revision
    _revision += 1
    publish(InboxChanged(revision=_revision))


async def record_event(event: SystemEvent) -> int:
    """Store the event, return the message id; 0 if skipped by once-dedup."""
    title, body = event.describe()
    async with Database() as db:
        message = await db.inbox.upsert(
            kind=event.kind,
            severity=event.severity,
            title=title,
            body=body,
            payload=json.dumps(event.payload(), ensure_ascii=False),
            dedup_key=event.dedup_key(),
            once=event.once,
            keep=INBOX_KEEP,
        )
    if message is None:
        return 0
    bump_inbox_revision()
    return message.id
