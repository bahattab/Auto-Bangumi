"""Compile exclude filter words into a regex."""

import logging
import re
from collections.abc import Iterable

logger = logging.getLogger(__name__)


def compile_filter(terms: Iterable[str], flags: int = 0) -> re.Pattern[str] | None:
    """Compile exclude words into one alternation regex; ``None`` (exclude nothing)
    when there are no valid words.

    Blank words are dropped: the empty branch of ``"720|"`` matches any title and
    would exclude every torrent. Such empties arise easily, e.g. an extra blank line
    in settings or a trailing comma in a rule filter.
    If the whole isn't a valid regex, fall back to matching each word literally.
    """
    kept = [t for t in terms if t and t.strip()]
    if not kept:
        return None
    try:
        return re.compile("|".join(kept), flags)
    except re.error:
        logger.warning("Filter %s is not a valid regex, matching literally", kept)
        return re.compile("|".join(re.escape(t) for t in kept), flags)
