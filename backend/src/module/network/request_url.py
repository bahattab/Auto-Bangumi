import asyncio
import logging
import math
from collections.abc import Mapping
from typing import Any

import httpx2

from ab_sdk import points
from ab_sdk.ingest import HttpRequest
from module.conf import settings
from module.plugin import host as plugin_host

logger = logging.getLogger(__name__)

# Module-level shared client for connection reuse
_shared_client: httpx2.AsyncClient | None = None
_shared_client_proxy_key: str | None = None

# The RSS loop interval (900s) far exceeds server keep-alive timeouts (60-120s)
# keepalive_expiry=60 drops idle connections early, avoiding stale reuse
# max_connections=20 comfortably covers typical feed counts
_CONNECTION_LIMITS = httpx2.Limits(
    max_keepalive_connections=5,
    max_connections=20,
    keepalive_expiry=60.0,
)

# HTTP 429 backoff (#1052): default wait without Retry-After (or a non-numeric
# one), and the upper cap on a server-sent Retry-After
HTTP_429_FALLBACK_DELAY = 10.0
HTTP_429_MAX_RETRY_AFTER = 60.0


def _retry_after_delay(response: httpx2.Response) -> float:
    """Parse the wait in seconds from a 429; only numeric Retry-After, else default."""
    retry_after = response.headers.get("Retry-After")
    if retry_after is not None:
        try:
            value = float(retry_after)
        except ValueError:
            return HTTP_429_FALLBACK_DELAY
        # float("nan") parses, and min/max propagate NaN → asyncio.sleep(nan) never
        # wakes
        if math.isnan(value):
            return HTTP_429_FALLBACK_DELAY
        return min(max(value, 0.0), HTTP_429_MAX_RETRY_AFTER)
    return HTTP_429_FALLBACK_DELAY


def _proxy_config_key() -> str:
    if settings.proxy.enable:
        return f"{settings.proxy.type}:{settings.proxy.host}:{settings.proxy.port}:{settings.proxy.username}"
    return ""


def proxy_url() -> str | None:
    """Proxy URL for settings.proxy; None if disabled or of unknown type.

    socks5 is native to httpx2; the proxy resolves the hostname (old rdns=True).
    """
    proxy = settings.proxy
    if not proxy.enable:
        return None
    if "http" in proxy.type:
        scheme = "http"
    elif proxy.type == "socks5":
        scheme = "socks5"
    else:
        return None
    auth = f"{proxy.username}:{proxy.password}@" if proxy.username else ""
    return f"{scheme}://{auth}{proxy.host}:{proxy.port}"


async def get_shared_client() -> httpx2.AsyncClient:
    global _shared_client, _shared_client_proxy_key
    current_key = _proxy_config_key()
    if _shared_client is not None and _shared_client_proxy_key == current_key:
        return _shared_client
    if _shared_client is not None:
        await _shared_client.aclose()
    timeout = httpx2.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0)
    # follow_redirects=True: Mikan mirrors and some CDNs respond with 302 to the
    # canonical host; without this, raise_for_status treats the redirect as an
    # error and the RSS pull fails (#983).
    common_kwargs: dict[str, Any] = {
        "timeout": timeout,
        "limits": _CONNECTION_LIMITS,
        "follow_redirects": True,
    }
    _shared_client = httpx2.AsyncClient(proxy=proxy_url(), **common_kwargs)
    _shared_client_proxy_key = current_key
    return _shared_client


async def _replace_stale_client(stale: httpx2.AsyncClient) -> httpx2.AsyncClient:
    """#1104: httpcore2 leaks the tunnel connection when the HTTP proxy CONNECT
    succeeds but the TLS handshake fails; once the pool fills, PoolTimeout is
    permanent. Give later requests a new client; don't aclose the old one
    (other coroutines may still use it, see dc786a29); leave it to GC."""
    global _shared_client
    # ponytail: old connections are freed only by GC; httpcore2 2.15.1's start_tls
    # failure path still doesn't close the tunnel
    # (same as encode/httpcore#1087); once fixed, upgrade and delete this function
    if _shared_client is stale:
        _shared_client = None
    return await get_shared_client()


async def reset_shared_client():
    """Close and clear the shared client; the next request creates a new pool."""
    global _shared_client, _shared_client_proxy_key
    if _shared_client is not None:
        await _shared_client.aclose()
    _shared_client = None
    _shared_client_proxy_key = None


def _valid_http_request(request: HttpRequest) -> bool:
    """Request headers must map str → str, otherwise every GET fails."""
    return isinstance(request.headers, Mapping) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in request.headers.items()
    )


async def _apply_http_hooks(url: str, headers: dict) -> dict:
    """``http.request``: plugins modify headers by URL (private-site Cookie, UA
    etc.)."""
    runner = plugin_host.hook_runner(points.HTTP_REQUEST)
    if runner is None:
        return headers
    request = HttpRequest(method="GET", url=url, headers=dict(headers))
    result = await runner.transform(
        points.HTTP_REQUEST, request, expect=HttpRequest, check=_valid_http_request
    )
    # url / method must not be rewritten; only take the headers
    return dict(result.headers)


class RequestURL:
    # More complete User-Agent to avoid Cloudflare blocking
    DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    def __init__(self):
        self.header = {"User-Agent": self.DEFAULT_UA, "Accept": "application/xml"}
        self._client: httpx2.AsyncClient | None = None

    def _get_headers(self, url: str) -> dict:
        """Get appropriate headers based on URL type."""
        base_headers = {
            "User-Agent": self.DEFAULT_UA,
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
        # For torrent files, use different Accept header
        if url.endswith(".torrent") or "/download/" in url:
            base_headers["Accept"] = (
                "application/x-bittorrent, application/octet-stream, */*"
            )
        else:
            base_headers["Accept"] = "application/xml, text/xml, */*"
        return base_headers

    async def get_url(self, url, retry=3, headers: dict[str, str] | None = None):
        assert self._client is not None, (
            "RequestURL must be used as an async context manager"
        )
        try_time = 0
        headers = await _apply_http_hooks(url, self._get_headers(url) | (headers or {}))
        while True:
            try:
                req = await self._client.get(url=url, headers=headers)
                logger.debug(
                    "Successfully connected to %s. Status: %s",
                    url,
                    req.status_code,
                )
                req.raise_for_status()
                return req
            except httpx2.HTTPStatusError as e:
                logger.warning(f"HTTP {e.response.status_code} from {url}")
                if e.response.status_code != 429:
                    break
                # 429 rate limit: back off per Retry-After, then retry (#1052)
                try_time += 1
                if try_time >= retry:
                    break
                delay = _retry_after_delay(e.response)
                logger.warning(
                    f"Rate limited by {url}, retrying in {delay:.0f}s "
                    f"({try_time}/{retry})"
                )
                await asyncio.sleep(delay)
            except httpx2.RequestError as e:
                logger.warning(
                    f"Request error for {url}: {type(e).__name__}. Retry {try_time + 1}/{retry}"
                )
                if isinstance(e, httpx2.PoolTimeout):
                    self._client = await _replace_stale_client(self._client)
                try_time += 1
                if try_time >= retry:
                    break
                # Retry on the same shared client without closing it: other
                # concurrent tasks may still have in-flight requests on this
                # pool, and aclose()-ing it out from under them kills those
                # requests too. The shared client is only replaced/closed on
                # shutdown or settings reload (see AppContext).
                await asyncio.sleep(5)
            except Exception as e:
                logger.warning(f"Unexpected error for {url}: {e}")
                break
        logger.error(f"Unable to connect to {url}, Please check your network settings")
        return None

    async def post_url(self, url: str, data: dict, retry=3):
        assert self._client is not None, (
            "RequestURL must be used as an async context manager"
        )
        try_time = 0
        while True:
            try:
                req = await self._client.post(url=url, headers=self.header, data=data)
                req.raise_for_status()
                return req
            except httpx2.HTTPStatusError as e:
                # A server rejection is not a connection failure; retrying is pointless.
                # Log status code and body (e.g. Telegram's JSON description) to aid
                # debugging (#1094).
                logger.warning(
                    "HTTP %s from %s: %s",
                    e.response.status_code,
                    url,
                    e.response.text[:200],
                )
                break
            except httpx2.RequestError as e:
                logger.warning(f"Cannot connect to {url}. Wait for 5 seconds.")
                if isinstance(e, httpx2.PoolTimeout):
                    self._client = await _replace_stale_client(self._client)
                try_time += 1
                if try_time >= retry:
                    break
                # Retry on the same shared client; see comment in get_url().
                await asyncio.sleep(5)
            except Exception as e:
                logger.debug(e)
                break
        logger.error(f"Failed connecting to {url}")
        logger.warning("Please check DNS/Connection settings")
        return None

    async def post_form(self, url: str, data: dict, files):
        assert self._client is not None, (
            "RequestURL must be used as an async context manager"
        )
        try:
            req = await self._client.post(
                url=url, headers=self.header, data=data, files=files
            )
            req.raise_for_status()
            return req
        except httpx2.HTTPStatusError as e:
            # Don't misreport a server rejection (4xx/5xx) as a connection failure: the
            # body usually states the reason (e.g. Telegram's JSON description), key for
            # #1094.
            logger.warning(
                "HTTP %s from %s: %s",
                e.response.status_code,
                url,
                e.response.text[:200],
            )
            return None
        except httpx2.RequestError:
            logger.warning(f"Cannot connect to {url}.")
            return None

    async def post_json(self, url: str, json_data: dict, headers: dict | None = None):
        """POST a JSON body (httpx2 ``json=``, not form-encoded ``data=``).

        Used by JSON-body notification providers (Discord, Webhook, Gotify,
        Bark) that reject form-encoded requests.
        """
        assert self._client is not None, (
            "RequestURL must be used as an async context manager"
        )
        try:
            req = await self._client.post(
                url=url, headers=headers or self.header, json=json_data
            )
            req.raise_for_status()
            return req
        except httpx2.RequestError, httpx2.HTTPStatusError:
            logger.warning(f"Cannot connect to {url}.")
            return None

    async def __aenter__(self):
        self._client = await get_shared_client()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        # Client is shared and torn down independently (shutdown() /
        # reset_shared_client()), so there is nothing to release here. Do NOT
        # reset self._client to None: callers that keep one long-lived
        # RequestContent/provider instance around (e.g. NotificationManager's
        # providers) may have several overlapping `async with` blocks on the
        # *same* instance in flight concurrently (see loops.py gathering
        # notifications), and nulling the pointer on the first one to finish
        # would break the others mid-request.
        pass
