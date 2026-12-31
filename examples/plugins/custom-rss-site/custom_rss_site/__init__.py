"""Example plugin: custom RSS site.

- ``search_site``: adds the site ``my-tracker`` to the search box. ``%s`` is
  replaced with the keyword.
- ``http.request``: attaches a cookie to the GET requests the host sends to this
  site (RSS, torrent files), for private sites that require login. Only requests to
  this site are changed; all others pass through unmodified.
"""

from dataclasses import replace
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from ab_sdk import Plugin, hook, points, provider, secret_field
from ab_sdk.ingest import HttpRequest
from ab_sdk.search import SearchSite


class Options(BaseModel):
    url: str = Field(
        "https://tracker.example.org/rss?search=%s",
        title="Search URL",
        description="RSS search URL, %s stands for the keyword",
    )
    parser: str = Field("tmdb", title="Metadata source", pattern="^(mikan|tmdb)$")
    cookie: str = secret_field(
        title="Cookie", description="Cookie of a logged-in private site session"
    )


class CustomRssSite(Plugin[Options]):
    config_model = Options

    @provider(points.SEARCH_SITE, id="my-tracker")
    def site(self) -> SearchSite:
        return SearchSite(url=self.config.url, parser=self.config.parser)

    @hook(points.HTTP_REQUEST)
    def add_cookie(self, request: HttpRequest) -> HttpRequest | None:
        cfg = self.config
        host = urlparse(cfg.url.replace("%s", "x")).hostname
        if not cfg.cookie or urlparse(request.url).hostname != host:
            return None  # None means no change
        return replace(request, headers={**request.headers, "Cookie": cfg.cookie})
