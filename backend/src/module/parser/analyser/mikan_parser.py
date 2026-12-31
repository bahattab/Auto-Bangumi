import json
import logging
import re
from collections import OrderedDict
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from module.network import RequestContent
from module.utils import save_image

logger = logging.getLogger(__name__)

# In-memory cache for Mikan homepage lookups. Keyed by per-episode homepage
# URL, so it is bounded (LRU-ish, oldest-evicted) rather than unlimited.
_MIKAN_CACHE_MAX = 512
_mikan_cache: OrderedDict[str, tuple[str, str]] = OrderedDict()

# Cookie selecting the new UI; only new pages carry <script id="mikan-data">
_NEW_UI_HEADERS = {"Cookie": "mikan-ui=yuzu"}

# URL inside url() in the poster style; quotes optional
_POSTER_URL_RE = re.compile(r"url\(\s*['\"]?([^'\")\s]+)")


def reset_cache() -> None:
    """Clear the Mikan homepage parse cache. Must be called after a config reload, or
    results cached
    under the old config are returned."""
    _mikan_cache.clear()


def _cache_result(homepage: str, result: tuple[str, str]) -> tuple[str, str]:
    if len(_mikan_cache) >= _MIKAN_CACHE_MAX:
        _mikan_cache.popitem(last=False)
    _mikan_cache[homepage] = result
    return result


def _read_classic_page(soup: BeautifulSoup) -> tuple[str, str]:
    """Read the bangumi title and poster path from the old-style page.

    If the fetch failed or there is no linked bangumi the elements are missing; the
    caller handles the AttributeError.
    """
    poster_div = soup.find("div", {"class": "bangumi-poster"}).get("style")  # ty: ignore[missing-union-attribute]
    title = soup.select_one('p.bangumi-title a[href^="/Home/Bangumi/"]').text  # ty: ignore[missing-union-attribute]
    poster_match = _POSTER_URL_RE.search(str(poster_div)) if poster_div else None
    return title, poster_match.group(1).split("?")[0] if poster_match else ""


async def _fetch_page(req: RequestContent, homepage: str) -> tuple[str, str]:
    """Return page content and the root URL of the site that served it; empty content
    on fetch failure.

    mikanime.tv redirects to the main site: httpx drops the Cookie on redirect and the
    redirected path becomes lowercase,
    so images 404. Hence after a cross-domain redirect re-request on the target domain,
    and use it for later URLs too.
    """
    host = urlparse(homepage).hostname
    page = await req.get_url(homepage, headers=_NEW_UI_HEADERS)
    if page and page.url.host != host:
        host = page.url.host
        page = await req.get_url(str(page.url), headers=_NEW_UI_HEADERS)
    return page.text if page else "", f"https://{host}"


async def _read_page(req: RequestContent, content: str, root: str) -> tuple[str, str]:
    """Return the bangumi title and poster path, preferring the structured data embedded
    in new pages and Public API v1.

    While both UIs coexist the old one is still default; without structured data parse
    the old page.
    """
    soup = BeautifulSoup(content, "html.parser")
    data_tag = soup.find("script", id="mikan-data")
    episode = json.loads(data_tag.text) if data_tag else {}
    if not episode.get("bangumiId"):
        return _read_classic_page(soup)
    bangumi = await req.get_json(f"{root}/api/v1/bangumi/{episode['bangumiId']}")
    return episode["bangumiTitle"], (bangumi or {}).get("coverUrl") or ""


async def mikan_parser(homepage: str) -> tuple[str, str]:
    if homepage in _mikan_cache:
        return _mikan_cache[homepage]
    async with RequestContent() as req:
        content, root = await _fetch_page(req, homepage)
        title, poster_path = await _read_page(req, content, root)
        official_title = re.sub(r"第.*季", "", title).strip()
        if not poster_path:
            return _cache_result(homepage, ("", official_title))
        poster_url = f"{root}{poster_path}"
        img = await req.get_content(poster_url)
        suffix = poster_path.split(".")[-1]
        # save_image returns None when the image download fails (img is None)
        poster_link = await save_image(img, suffix, source_url=poster_url) or ""
        return _cache_result(homepage, (poster_link, official_title))


if __name__ == "__main__":
    import asyncio

    homepage = (
        "https://mikanani.me/Home/Episode/c89b3c6f0c1c0567a618f5288b853823c87a9862"
    )
    print(asyncio.run(mikan_parser(homepage)))
