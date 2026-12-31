"""Builtin plugin: torrent filtering (``torrent.filter``).

The rule's own "exclude filter" is applied by the host; this plugin adds an "include
filter": when configured, only torrents whose name matches any expression are
downloaded. Nothing is filtered when unconfigured.
"""

import logging
import re

from pydantic import BaseModel, Field

from ab_sdk import Plugin, Verdict, hook, points
from ab_sdk.ingest import BangumiInfo, Release, TorrentInfo

logger = logging.getLogger(__name__)


class Options(BaseModel):
    include: list[str] = Field(
        default_factory=list,
        title="Include filter",
        description=(
            "Only download torrents whose name matches any expression (regex, "
            "case-insensitive), e.g. 1080p, 简体. Empty means no restriction. Applies "
            "to all subscriptions."
        ),
    )


def compile_terms(terms: list[str]) -> re.Pattern | None:
    """Combine expressions into one pattern; invalid regexes match literally (as the
    exclude filter does)."""
    cleaned = [t.strip() for t in terms if t.strip()]
    if not cleaned:
        return None
    try:
        return re.compile("|".join(cleaned), re.IGNORECASE)
    except re.error:
        logger.warning(
            "include filter %s is not a valid regex; matching literally", cleaned
        )
        return re.compile("|".join(re.escape(t) for t in cleaned), re.IGNORECASE)


class IngestFilters(Plugin[Options]):
    config_model = Options

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._include = compile_terms(self.config.include)

    @hook(points.TORRENT_FILTER, priority=50)
    def include_regex(
        self,
        torrent: TorrentInfo,
        release: Release | None,
        bangumi: BangumiInfo,
    ) -> Verdict:
        if self._include is None or self._include.search(torrent.name):
            return Verdict.ok()
        return Verdict.reject("does not match the include filter")
