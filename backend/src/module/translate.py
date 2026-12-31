"""Display-only machine translation of external text (titles, feed names, errors).

Translations are never stored: file names, rules and the database keep the
original text. Services, in order: the LibreTranslate-compatible server from
``settings.translator.base_url`` if one is set (and only that one), otherwise
the public Google endpoint with MyMemory as the fallback.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import httpx2

from module.conf import settings
from module.network.request_url import get_shared_client

logger = logging.getLogger(__name__)

Service = Callable[[httpx2.AsyncClient, str, str], Awaitable[str]]

# After a failure (rate limit, no network) a service is skipped for this long
_BACKOFF_SECONDS = 600
_MAX_CONCURRENCY = 4
_MAX_CACHE = 5000

# shortcut: in memory only, so a restart translates again; move it to SQLite if
# the public quotas become a problem
_cache: dict[tuple[str, str], str] = {}
_blocked_until: dict[str, float] = {}


def reset_cache() -> None:
    _cache.clear()
    _blocked_until.clear()


async def _google(client: httpx2.AsyncClient, text: str, target: str) -> str:
    # The keyless endpoint of the browser extension: undocumented and rate-limited
    response = await client.post(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t"},
        data={"q": text},
    )
    response.raise_for_status()
    return "".join(part[0] for part in response.json()[0] if part[0])


async def _mymemory(client: httpx2.AsyncClient, text: str, target: str) -> str:
    if len(text.encode()) > 500:
        raise ValueError("MyMemory accepts at most 500 bytes")
    response = await client.get(
        "https://api.mymemory.translated.net/get",
        params={"q": text, "langpair": f"autodetect|{target}"},
    )
    response.raise_for_status()
    result = response.json()["responseData"]["translatedText"]
    # An exhausted quota is reported inside the translated text
    if result.startswith("MYMEMORY WARNING"):
        raise PermissionError("MyMemory daily quota used up")
    return result


async def _libretranslate(client: httpx2.AsyncClient, text: str, target: str) -> str:
    config = settings.translator
    response = await client.post(
        f"{config.base_url.rstrip('/')}/translate",
        json={
            "q": text,
            "source": "auto",
            "target": target,
            "format": "text",
            **({"api_key": config.api_key} if config.api_key else {}),
        },
    )
    response.raise_for_status()
    return response.json()["translatedText"]


def _services() -> dict[str, Service]:
    if settings.translator.base_url:
        return {"libretranslate": _libretranslate}
    return {"google": _google, "mymemory": _mymemory}


async def _translate_one(text: str, target: str) -> str | None:
    key = (target, text)
    if key in _cache:
        return _cache[key]
    for name, service in _services().items():
        if _blocked_until.get(name, 0) > time.monotonic():
            continue
        try:
            result = await service(await get_shared_client(), text, target)
        except ValueError as e:
            if name == "mymemory" and "500 bytes" in str(e):
                continue
            failure: Exception = e
        except (httpx2.HTTPError, PermissionError, LookupError, TypeError) as e:
            failure = e
        else:
            if len(_cache) >= _MAX_CACHE:
                _cache.pop(next(iter(_cache)))
            _cache[key] = result
            return result
        _blocked_until[name] = time.monotonic() + _BACKOFF_SECONDS
        logger.warning(
            "Translation service %s failed, pausing it for %d s: %s",
            name,
            _BACKOFF_SECONDS,
            type(failure).__name__,
        )
    return None


async def translate(texts: list[str], target: str) -> list[str | None]:
    """Translate each text; ``None`` where no service gave a result."""
    if not settings.translator.enable:
        return [None] * len(texts)
    limit = asyncio.Semaphore(_MAX_CONCURRENCY)

    async def run(text: str) -> str | None:
        async with limit:
            return await _translate_one(text, target)

    return list(await asyncio.gather(*(run(text) for text in texts)))
