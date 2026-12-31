"""Downloader contract: the host download facade (DownloadClient) drives concrete
downloaders through it.

A third-party downloader plugin returns a :data:`DownloaderFactory` with
``@provider(points.DOWNLOADER, id="...")``: it takes connection settings and returns an
object implementing :class:`DownloaderClient` (at least
:class:`CoreDownloaderClient`). Downloaders differ in abilities, declared by the
``capabilities`` class attribute; the facade skips unsupported operations instead of
failing. Users enable it by setting a downloader instance's ``provider`` to that id.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import ClassVar, Protocol, runtime_checkable


class AddResult(Enum):
    """Torrent-add result shared by concrete clients and the facade."""

    ADDED = "added"
    DUPLICATE = "duplicate"
    FAILED = "failed"


class RenameOutcome(str, Enum):
    """Downloader-independent outcome of a single file rename."""

    RENAMED = "renamed"
    ALREADY_APPLIED = "already_applied"
    DESTINATION_EXISTS = "destination_exists"
    RETRYABLE_FAILURE = "retryable_failure"


@dataclass(frozen=True)
class RenameResult:
    """Structured rename result preserved across the downloader facade.

    ``bool(result)`` deliberately keeps the old success/failure behaviour while
    callers migrate to inspecting :attr:`outcome`.  It must never make a
    collision or retryable failure truthy.
    """

    outcome: RenameOutcome
    detail: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.outcome in {
            RenameOutcome.RENAMED,
            RenameOutcome.ALREADY_APPLIED,
        }

    def __bool__(self) -> bool:
        return self.succeeded


@dataclass(frozen=True)
class DownloaderCapabilities:
    """What a concrete download client can do.

    can_query     -- torrents_info / torrents_files
    can_rename    -- torrents_rename_file
    can_manage    -- delete / pause / resume / move / category / tags
    can_rss_rules -- qB-native RSS feeds + auto-download rules + prefs
    """

    can_query: bool
    can_rename: bool
    can_manage: bool
    can_rss_rules: bool


@runtime_checkable
class CoreDownloaderClient(Protocol):
    """The minimum every backend must implement: authenticate and add torrents."""

    capabilities: ClassVar[DownloaderCapabilities]

    async def auth(self, retry: int = 3) -> bool: ...

    async def logout(self) -> None: ...

    async def add_torrents(
        self, torrent_urls, torrent_files, save_path, category, tags=None
    ) -> AddResult: ...


@runtime_checkable
class DownloaderClient(Protocol):
    """The full async surface `DownloadClient` delegates to.

    A backend that satisfies this protocol supports every facade operation. A
    backend that only satisfies `CoreDownloaderClient` is limited to auth and
    adding torrents; the facade guards the rest with `capabilities`.
    """

    capabilities: ClassVar[DownloaderCapabilities]

    # Session lifecycle / connectivity
    async def auth(self, retry: int = 3) -> bool: ...

    async def logout(self) -> None: ...

    # Preferences / setup

    async def add_category(self, category: str) -> None: ...

    # Torrent lifecycle
    async def add_torrents(
        self, torrent_urls, torrent_files, save_path, category, tags=None
    ) -> AddResult: ...

    async def torrents_info(self, status_filter, category, tag=None) -> list[dict]: ...

    async def torrent_exists(self, torrent_hash: str) -> bool | None: ...

    async def torrents_files(self, torrent_hash: str) -> list[dict]: ...

    async def torrents_delete(self, hash, delete_files: bool = True) -> bool: ...

    async def torrents_pause(self, hashes: str) -> None: ...

    async def torrents_resume(self, hashes: str) -> None: ...

    async def torrents_rename_file(
        self, torrent_hash, old_path, new_path, verify: bool = True
    ) -> RenameResult: ...

    async def move_torrent(self, hashes, new_location) -> None: ...

    async def set_category(self, _hash, category) -> None: ...

    # Tagging
    async def add_tag(self, _hash, tag) -> None: ...

    # RSS auto-download rules
    async def rss_set_rule(self, rule_name, rule_def) -> None: ...


@dataclass(frozen=True)
class DownloaderConnection:
    """Connection settings from the "Downloader" section of the settings page."""

    host: str
    username: str
    password: str
    ssl: bool
    # Instance id (``plugins.instances[].id``), for downloaders keeping per-instance
    # local state
    instance_id: str = "default"


DownloaderFactory = Callable[[DownloaderConnection], CoreDownloaderClient]
