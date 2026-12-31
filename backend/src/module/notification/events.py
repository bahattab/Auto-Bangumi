"""Typed event payloads for notifications other than "new episode".

Deliberately separate from ``Notification`` (module/models/bangumi.py, which only
describes "new episode downloaded"): RSS feed failures, failed download adds,
pending offset reviews etc. carry fields unrelated to episode notifications, and
forcing them into ``Notification`` would only create meaningless season/episode
placeholders.

Since 4.0 the event classes live in ``ab_sdk.events`` (plugins must import them to
subscribe); this module only re-exports them so host import paths are unchanged.
Each event serves three consumers:

- external push (Telegram/Bark etc.): ``describe() -> (title, body)`` renders the
  English text, which plugins can rewrite via the ``message_template`` hook;
- in-app notification center: ``kind``/``severity``/``once``/``dedup_key()``/
  ``payload()`` provide structured fields; the frontend renders multilingual text
  from kind + payload (``i18n()`` gives the key), with the describe() text as the
  fallback for unknown kinds. ``once=True`` means a dedup_key is stored only once
  ever (e.g. "new version available" isn't repeated after being read);
- event bus: ``NotificationManager.send_event`` publishes the event to the plugin
  event bus.

``SystemEvent`` changed from a closed Union to a base class: notifiable events
defined by plugins can be passed to ``send_event`` too.
"""

from ab_sdk.events import (
    DownloaderUnavailableEvent,
    DownloadFailureEvent,
    LLMAuthFailureEvent,
    LLMPluginInstallFailedEvent,
    OffsetReviewEvent,
    RenameConflictEvent,
    RenameSkippedEvent,
    RssFailureEvent,
    SystemEvent,
    UpdateAppliedEvent,
    UpdateAvailableEvent,
)

__all__ = [
    "DownloadFailureEvent",
    "DownloaderUnavailableEvent",
    "LLMAuthFailureEvent",
    "LLMPluginInstallFailedEvent",
    "OffsetReviewEvent",
    "RenameConflictEvent",
    "RenameSkippedEvent",
    "RssFailureEvent",
    "SystemEvent",
    "UpdateAppliedEvent",
    "UpdateAvailableEvent",
]
