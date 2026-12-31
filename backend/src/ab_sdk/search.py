"""Search site contract."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SearchSite:
    """A search site that returns RSS.

    ``%s`` in ``url`` is replaced with the keywords (joined with ``+``). ``parser``
    selects the metadata source completing results: ``mikan`` or ``tmdb``. A site of
    the same name configured in search settings takes precedence over the plugin's.
    """

    url: str
    parser: str = "tmdb"
