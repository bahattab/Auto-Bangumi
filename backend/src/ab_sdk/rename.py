"""Plugin contract of the organize pipeline (download done → classify → rename →
post-process).

Extension points (constants in :mod:`ab_sdk.points`):

- ``rename_strategy`` (Provider): returns a :class:`RenameStrategy`
- ``media_files`` (Provider): returns a :class:`MediaFiles`, classifying torrent files
- ``conflict_policy`` (Provider): returns a :class:`ConflictPolicy`, deciding keep or
  replace when the target path is taken by another torrent

All three pick the Provider id from the same-named key in ``plugins.slots``. The host
ships ``none`` (rename), :data:`CORE_ID` (file classification) and ``hold`` /
``replace`` (conflict policy); an unregistered selected id (plugin disabled or tripped)
falls back to the host implementation.

After organizing, the host publishes :class:`ab_sdk.events.FileRenamed` and
:class:`ab_sdk.events.TorrentOrganized`, received by plugins with ``@subscribe``.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

FileKind = Literal["media", "subtitle"]
MediaKind = Literal["media", "subtitle", "ignore"]
ConflictAction = Literal["hold", "replace"]

# Id of the host's media_files implementation
CORE_ID = "default"


def pad(value: int | float, width: int = 2) -> str:
    """Zero-pad the integer part of a season / episode number to ``width`` digits,
    keeping the fraction.

    ``pad(5) == "05"``, ``pad(12) == "12"``, ``pad(9.5) == "09.5"``,
    ``pad(12.0) == "12"``. Half episodes such as recaps (12.5) must keep the fraction
    or they would overwrite the integer episode of the season (#667). Used by builtin
    pn / advance and the template ``pad`` filter.
    """
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    whole, dot, fraction = str(value).partition(".")
    return whole.zfill(width) + dot + fraction


@dataclass(frozen=True, slots=True)
class RenameInput:
    """A file awaiting rename.

    ``episode`` already has the bangumi's episode offset applied; ``season`` comes from
    the save directory (season offset included). ``title`` is parsed from the filename,
    ``bangumi_name`` is the bangumi folder name of the save directory (``Title (Year)``
    for movies). Both are single path components; the host does not sanitize reserved
    characters.
    """

    kind: FileKind
    media_path: str  # original relative path inside the torrent
    title: str
    bangumi_name: str
    season: int
    episode: int | float
    suffix: str  # includes the dot, e.g. ".mkv"
    episode_type: str = "episode"  # episode | movie | special
    language: str = ""  # subtitle language (kind == "subtitle"), e.g. "zh", "zh-tw"
    group: str | None = None


class RenameSkipped(Exception):
    """Raised when a strategy cannot name the file: the host keeps the original name and
    sends one notification for the torrent.

    Unlike other exceptions it means "bad input or user config" and does not count
    towards the breaker.
    """


class RenameStrategy(Protocol):
    def target_name(self, f: RenameInput) -> str:
        """Return the new relative path inside the torrent (usually just a filename,
        moving the file to the torrent root).

        Returning ``f.media_path`` means no rename. Must be a non-empty string, else it
        counts as a plugin failure (breaker) and the original name is kept.
        """
        ...


class MediaFiles(Protocol):
    def classify(self, path: str) -> MediaKind:
        """Category of a torrent file: ``media`` is renamed as video, ``subtitle`` with
        the video, ``ignore`` untouched."""
        ...


@dataclass(frozen=True, slots=True)
class Revision:
    """Strictly parsed release identity; only a higher version of the same identity is a
    version upgrade."""

    bangumi_id: int
    media_type: str
    season: int
    episode: int | float
    group: str
    resolution: str
    revision: int


@dataclass(frozen=True, slots=True)
class RevisionTask:
    """A torrent task in the downloader."""

    hash: str
    name: str
    file_count: int
    revision: Revision | None  # None if the title did not parse completely


@dataclass(frozen=True, slots=True)
class ConflictRequest:
    """The canonical target path of a new torrent (``incoming``) is taken by other
    tasks (``owners``)."""

    target_path: str
    incoming: RevisionTask
    owners: tuple[RevisionTask, ...]
    # The sole owner is the same release as the new torrent with a lower version
    strict_upgrade: bool


@dataclass(frozen=True, slots=True)
class ConflictDecision:
    action: ConflictAction
    reason: str = ""  # reason shown to the user on hold


class ConflictPolicy(Protocol):
    def decide(self, request: ConflictRequest) -> ConflictDecision:
        """``replace`` deletes the old task and its files. The host only replaces when
        there is a sole owner, both are single-file torrents and both identities are
        complete; otherwise it treats it as ``hold``."""
        ...
