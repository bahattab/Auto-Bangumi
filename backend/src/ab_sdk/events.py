"""Event base class and the generic events published by the host.

Events are frozen dataclasses with ``kind`` as a class variable. Plugins may define and
publish their own; ``kind`` must be prefixed ``<plugin-id>.`` to avoid host events.
"""

from dataclasses import dataclass
from typing import ClassVar

from .rename import FileKind


@dataclass(frozen=True, slots=True)
class Event:
    kind: ClassVar[str] = "event"


@dataclass(frozen=True, slots=True)
class PluginLoaded(Event):
    kind: ClassVar[str] = "plugin.loaded"
    plugin_id: str
    version: str


@dataclass(frozen=True, slots=True)
class PluginDisabled(Event):
    """Published when a plugin fails to load or is tripped by repeated failures."""

    kind: ClassVar[str] = "plugin.disabled"
    plugin_id: str
    reason: str


# --- System events --------------------------------------------------------
#
# The host emits these through ``NotificationManager.send_event``: written to the
# notification center first, then published to the event bus (plugins may
# ``@subscribe(kind)``), finally pushed to external channels. ``kind`` keeps the 3.x
# values (the center stores and translates by kind), without a ``.`` prefix.


@dataclass(frozen=True, slots=True)
class SystemEvent(Event):
    """Base class of notifiable events: serves external push, the in-app notification
    center and the event bus.

    - ``describe()`` returns the default English (title, body), used for external push
      and as the notification center fallback;
    - ``i18n()`` returns (i18n key, params), which the frontend renders in the current
      language; the key looks like ``notifications.kind.<kind>`` with ``title`` /
      ``body`` entries under it;
    - ``severity`` is ``info`` / ``warning`` / ``error``;
    - ``once=True`` means a given ``dedup_key()`` is stored only once ever (e.g. "new
      version available").

    Plugins may also subclass it for their own notifiable events (``kind`` must start
    with ``<plugin-id>.``).
    """

    kind: ClassVar[str] = "system"
    severity: ClassVar[str] = "info"
    once: ClassVar[bool] = False

    def dedup_key(self) -> str | None:
        """Dedup key in the notification center; None creates a new entry each time."""
        return None

    def payload(self) -> dict:
        """Structured fields, stored as JSON and used as i18n interpolation params."""
        from dataclasses import fields

        return {f.name: getattr(self, f.name) for f in fields(self)}

    def describe(self) -> tuple[str, str]:
        """Default (title, body)."""
        return (self.kind, "")

    def i18n(self) -> tuple[str, dict]:
        """(i18n key, params). The default key is ``notifications.kind.<kind>``."""
        return f"notifications.kind.{self.kind}", self.payload()


@dataclass(frozen=True, slots=True)
class RssFailureEvent(SystemEvent):
    """An RSS feed connection went from healthy to failing (fires once on the state
    change, not every tick)."""

    kind: ClassVar[str] = "rss_failure"
    severity: ClassVar[str] = "error"
    once: ClassVar[bool] = False

    rss_name: str
    rss_url: str
    error: str

    def dedup_key(self) -> str | None:
        return f"rss_failure:{self.rss_url}"

    def payload(self) -> dict:
        return {"rss_name": self.rss_name, "rss_url": self.rss_url, "error": self.error}

    def describe(self) -> tuple[str, str]:
        """Return the default (title, body) of this event."""
        return (
            "RSS feed connection failed",
            f"Feed: {self.rss_name}\nURL: {self.rss_url}\nError: {self.error}",
        )


@dataclass(frozen=True, slots=True)
class DownloadFailureEvent(SystemEvent):
    """A matched torrent still failed to be added to the downloader (after the built-in
    HTTP retries)."""

    kind: ClassVar[str] = "download_failure"
    severity: ClassVar[str] = "error"
    once: ClassVar[bool] = False

    official_title: str
    torrent_name: str

    def dedup_key(self) -> str | None:
        return f"download_failure:{self.official_title}"

    def payload(self) -> dict:
        return {
            "official_title": self.official_title,
            "torrent_name": self.torrent_name,
        }

    def describe(self) -> tuple[str, str]:
        return (
            "Failed to add torrent",
            f"Series: {self.official_title}\nTorrent: {self.torrent_name}\n"
            "It still failed after retries. Check the downloader connection.",
        )


@dataclass(frozen=True, slots=True)
class OffsetReviewEvent(SystemEvent):
    """A bangumi was flagged as needing manual season/episode offset confirmation."""

    kind: ClassVar[str] = "offset_review"
    severity: ClassVar[str] = "warning"
    once: ClassVar[bool] = False

    official_title: str
    reason: str

    def dedup_key(self) -> str | None:
        return f"offset_review:{self.official_title}"

    def payload(self) -> dict:
        return {"official_title": self.official_title, "reason": self.reason}

    def describe(self) -> tuple[str, str]:
        return (
            "Episode offset needs review",
            f"Series: {self.official_title}\nReason: {self.reason}\n"
            "Confirm the offset on the settings page.",
        )


@dataclass(frozen=True, slots=True)
class DownloaderUnavailableEvent(SystemEvent):
    """Downloader unavailable: unreachable, wrong username/password, or IP banned.

    ``reason`` goes only into the payload, not dedup_key: when one downloader flips from
    unreachable to credentials it merges into one entry (latest content), not two.
    """

    kind: ClassVar[str] = "downloader_unavailable"
    severity: ClassVar[str] = "error"
    once: ClassVar[bool] = False

    host: str
    reason: str  # unreachable | credentials | banned
    instance_id: str = "default"  # downloader instance id (plugins.instances)

    def dedup_key(self) -> str | None:
        return f"downloader:{self.instance_id}"

    def payload(self) -> dict:
        return {"host": self.host, "reason": self.reason, "instance": self.instance_id}

    def describe(self) -> tuple[str, str]:
        details = {
            "credentials": (
                "Wrong username or password. "
                "Check the downloader credentials in Settings."
            ),
            "banned": (
                "IP banned by the downloader. "
                "Unban it in the downloader WebUI or restart it."
            ),
            "unreachable": (
                "Cannot reach the downloader. Check the address, port and network."
            ),
        }
        detail = details.get(self.reason, details["unreachable"])
        return (
            "Downloader connection failed",
            f"Downloader: {self.instance_id} ({self.host})\n{detail}",
        )


@dataclass(frozen=True, slots=True)
class UpdateAvailableEvent(SystemEvent):
    """A new version was found."""

    kind: ClassVar[str] = "update_available"
    severity: ClassVar[str] = "info"
    once: ClassVar[bool] = True

    current: str
    latest: str
    channel: str
    notes: str = ""

    def dedup_key(self) -> str | None:
        return f"update_available:{self.latest}"

    def payload(self) -> dict:
        return {
            "current": self.current,
            "latest": self.latest,
            "channel": self.channel,
            "notes": self.notes,
        }

    def describe(self) -> tuple[str, str]:
        return (
            "New version available",
            f"Current: {self.current}\nLatest: {self.latest} ({self.channel} channel)\n"
            "Upgrade in Settings → Software Update.",
        )


@dataclass(frozen=True, slots=True)
class UpdateAppliedEvent(SystemEvent):
    """Result of applying an update (success or failure). Each is stored, no dedup."""

    once: ClassVar[bool] = False

    version: str
    success: bool
    message: str = ""

    # kind / severity depend on the result, so properties override the class variables
    @property
    def kind(self) -> str:  # ty: ignore[incompatible-property-override]
        return "update_applied" if self.success else "update_failed"

    @property
    def severity(self) -> str:  # ty: ignore[incompatible-property-override]
        return "info" if self.success else "error"

    def dedup_key(self) -> str | None:
        return None

    def payload(self) -> dict:
        return {"version": self.version, "message": self.message}

    def describe(self) -> tuple[str, str]:
        if self.success:
            return (
                "Update complete",
                f"Updated to {self.version}. It takes effect after a restart.",
            )
        return ("Update failed", f"Version: {self.version}\nReason: {self.message}")


@dataclass(frozen=True, slots=True)
class LLMAuthFailureEvent(SystemEvent):
    """A subscription LLM provider's credentials expired (refresh failed); the user
    must reconnect."""

    kind: ClassVar[str] = "llm_auth_failure"
    severity: ClassVar[str] = "error"
    once: ClassVar[bool] = False

    provider_id: str
    account_label: str = ""
    message: str = ""

    def dedup_key(self) -> str | None:
        return f"llm_auth:{self.provider_id}"

    def payload(self) -> dict:
        return {
            "provider_id": self.provider_id,
            "account_label": self.account_label,
            "message": self.message,
        }

    def describe(self) -> tuple[str, str]:
        account = f"（{self.account_label}）" if self.account_label else ""
        return (
            "LLM provider credentials expired",
            f"Provider: {self.provider_id}{account}\n{self.message}\n"
            "Reconnect in Settings → LLM Parser.",
        )


@dataclass(frozen=True, slots=True)
class LLMPluginInstallFailedEvent(SystemEvent):
    """LLM provider plugin install failed (download / signature / compatibility)."""

    kind: ClassVar[str] = "llm_plugin_install_failed"
    severity: ClassVar[str] = "error"
    once: ClassVar[bool] = False

    plugin_id: str
    version: str = ""
    message: str = ""

    def dedup_key(self) -> str | None:
        return f"llm_plugin_install:{self.plugin_id}"

    def payload(self) -> dict:
        return {
            "plugin_id": self.plugin_id,
            "version": self.version,
            "message": self.message,
        }

    def describe(self) -> tuple[str, str]:
        return (
            "LLM plugin installation failed",
            f"Plugin: {self.plugin_id} {self.version}\nReason: {self.message}",
        )


@dataclass(frozen=True, slots=True)
class RenameConflictEvent(SystemEvent):
    """A media file rename hit a target path conflict that cannot be auto-resolved."""

    kind: ClassVar[str] = "rename_conflict"
    severity: ClassVar[str] = "warning"
    once: ClassVar[bool] = False

    task_id: str
    torrent_name: str
    target_path: str
    reason: str

    def dedup_key(self) -> str | None:
        return f"rename_conflict:{self.task_id}:{self.target_path}"

    def payload(self) -> dict:
        return {
            "task_id": self.task_id,
            "torrent_name": self.torrent_name,
            "target_path": self.target_path,
            "reason": self.reason,
        }

    def describe(self) -> tuple[str, str]:
        return (
            "Media file rename conflict",
            f"Torrent: {self.torrent_name}\nTarget: {self.target_path}\n"
            f"Reason: {self.reason}",
        )


@dataclass(frozen=True, slots=True)
class RenameSkippedEvent(SystemEvent):
    """The rename strategy could not name a file of the torrent (e.g. template render
    failure); the file keeps its original name.

    Notified once per torrent and reason per process; retried next round after the
    config is fixed.
    """

    kind: ClassVar[str] = "rename_skipped"
    severity: ClassVar[str] = "warning"
    once: ClassVar[bool] = False

    task_id: str
    torrent_name: str
    strategy: str
    reason: str

    def dedup_key(self) -> str | None:
        return f"rename_skipped:{self.task_id}"

    def payload(self) -> dict:
        return {
            "task_id": self.task_id,
            "torrent_name": self.torrent_name,
            "strategy": self.strategy,
            "reason": self.reason,
        }

    def describe(self) -> tuple[str, str]:
        return (
            "File not renamed",
            f"Torrent: {self.torrent_name}\nRename method: {self.strategy}\n"
            f"Reason: {self.reason}\n"
            "The file kept its original name. It is retried once fixed.",
        )


# --- organize pipeline events (event bus only, not the notification center) -------
#
# Paths are absolute as the downloader sees them: save directory and torrent-relative
# path joined with "/" (Windows downloaders' "\" is normalized to "/"). If AutoBangumi
# and the downloader see different filesystems (container mounts), subscribers must map
# paths themselves.


@dataclass(frozen=True, slots=True)
class FileRenamed(Event):
    """A downloader file was renamed to its canonical name (video or subtitle)."""

    kind: ClassVar[str] = "file.renamed"
    bangumi_id: int | None  # from the torrent's ab:<id> tag; old torrents may lack it
    old_path: str
    new_path: str
    file_kind: FileKind
    downloader_id: str = "default"


@dataclass(frozen=True, slots=True)
class OrganizedFile:
    path: str
    kind: FileKind


@dataclass(frozen=True, slots=True)
class TorrentOrganized(Event):
    """A torrent finished organizing: all top-level videos are at their final location
    (the original one when the rename method is none).

    ``files`` are the final paths of videos and subtitles. Delivery is "at least once":
    organized torrents in the downloader (including ones tagged ``ab:renamed``) are
    republished after each process restart, so subscribers must be idempotent. Not
    published when the selected rename method is unregistered: the original name is
    not the final filename.
    """

    kind: ClassVar[str] = "torrent.organized"
    torrent_hash: str
    bangumi_id: int | None
    files: tuple[OrganizedFile, ...]
    downloader_id: str = "default"
