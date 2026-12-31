"""Plugin contract of the ingest pipeline (RSS → parse → match → filter → metadata →
add torrent).

Hooks and Providers receive read-only snapshots (frozen dataclasses), not database
objects: plugins cannot and should not modify host ORM instances. To change something,
return a new copy with :func:`dataclasses.replace`.

Extension points (constants in :mod:`ab_sdk.points`):

- ``torrent.filter`` (filter): ``accept(torrent, release, bangumi) -> Verdict``
- ``title.parsed`` (transform): ``fix(release) -> release``
- ``torrent.adding`` (transform): ``adjust(request: AddRequest) -> AddRequest``
- ``http.request`` (transform): ``adjust(request: HttpRequest) -> HttpRequest``
- ``metadata_provider`` (Provider): returns a :class:`MetadataProvider`
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True, slots=True)
class TorrentInfo:
    """One torrent from RSS."""

    name: str
    url: str
    homepage: str | None = None
    rss_id: int | None = None


@dataclass(frozen=True, slots=True)
class BangumiInfo:
    """Read-only view of a bangumi rule (subscription)."""

    id: int | None
    official_title: str
    title_raw: str
    season: int
    group_name: str | None = None
    episode_type: str = "episode"
    rss_link: str = ""
    save_path: str | None = None
    # The rule's exclude filter (comma separated), already applied before torrent.filter
    filter: str = ""


class Release(Protocol):
    """Read-only view of the title parse result (``ParsedRelease``).

    The host passes a frozen dataclass; ``title.parsed`` hooks return a modified copy
    via ``dataclasses.replace(release, group=...)``. Attributes beyond the fields below
    (``media_type``, ``release_kind``, ``codecs``, etc.) are readable too, but not
    guaranteed stable before SDK 1.0.
    """

    @property
    def raw(self) -> str: ...

    @property
    def title_en(self) -> str | None: ...

    @property
    def title_zh(self) -> str | None: ...

    @property
    def title_jp(self) -> str | None: ...

    @property
    def group(self) -> str | None: ...

    @property
    def season(self) -> int | None: ...

    @property
    def episode(self) -> int | float | None: ...

    @property
    def resolution(self) -> str | None: ...

    @property
    def source(self) -> str | None: ...

    @property
    def subtitle(self) -> str | None: ...

    @property
    def year(self) -> int | None: ...


@dataclass(frozen=True, slots=True)
class AddRequest:
    """Add request about to go to the downloader; ``torrent.adding`` hooks may return a
    modified copy.

    Note:

    - Organizing/renaming scans only torrents in the ``Bangumi`` category; changing
      ``category`` means AB no longer organizes them.
    - The ``ab:<id>`` tag locates the bangumi when renaming; the host restores it if a
      hook removes it.
    - Renaming infers bangumi and season from the ``<name>/Season N`` structure of
      ``save_path``; keep it when modifying.
    """

    bangumi: BangumiInfo
    torrents: tuple[TorrentInfo, ...]
    save_path: str
    category: str
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HttpRequest:
    """A GET request sent by the host (RSS, torrent files, site pages).

    ``http.request`` hooks may return a copy with modified ``headers``, e.g. adding a
    Cookie or replacing User-Agent for a private site::

        return replace(req, headers={**req.headers, "Cookie": "uid=1"})
    """

    method: str
    url: str
    headers: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Metadata:
    """Display metadata of a bangumi/movie."""

    official_title: str
    season: int = 1
    year: str | None = None
    poster_link: str | None = None


@dataclass(frozen=True, slots=True)
class MetadataRequest:
    """Metadata completion request before a new rule is stored.

    ``current`` is the parser's value. Providers return a complete new
    :class:`Metadata` (usually ``replace(request.current, ...)``), or None for no
    change.
    """

    kind: Literal["bangumi", "movie"]
    torrent: TorrentInfo
    language: str
    episode_type: str
    current: Metadata


class MetadataProvider(Protocol):
    """Metadata source, selected by the RSS subscription's "parser"
    (``RSSItem.parser``)."""

    async def enrich(self, request: MetadataRequest) -> Metadata | None: ...
