import asyncio
import hashlib
import logging

logger = logging.getLogger(__name__)


async def save_image(
    img: bytes | None, suffix: str, source_url: str | None = None
) -> str | None:
    """Save an image to the local cache. File writes block synchronously, so run in a
    thread pool to avoid blocking the event loop on async hot paths like RSS and
    notifications.

    With source_url, write a ``<name>.url`` sidecar next to the image recording it:
    notifiers (Telegram sendPhoto etc.) can send the URL for the server to fetch,
    skipping the local multipart upload (#1094).
    """
    if img is None:
        # Fetching the poster failed upstream; skip caching instead of
        # crashing on hashlib.md5(None).
        return None
    img_hash = hashlib.md5(img).hexdigest()[0:8]
    image_path = f"data/posters/{img_hash}.{suffix}"

    def _write() -> None:
        with open(image_path, "wb") as f:
            f.write(img)
        if source_url:
            with open(f"{image_path}.url", "w", encoding="utf-8") as f:
                f.write(source_url)

    await asyncio.to_thread(_write)
    return f"posters/{img_hash}.{suffix}"


async def load_image(img_path: str | None) -> bytes | None:
    """Read a cached image. File reads block synchronously, so run in a thread pool.
    A lost cache file (manual cleanup, partial migration) returns None instead of
    blowing up notification sending."""
    if not img_path:
        return None

    def _read() -> bytes | None:
        try:
            with open(f"data/{img_path}", "rb") as f:
                return f.read()
        except OSError:
            logger.warning("Cached poster %s is missing or unreadable.", img_path)
            return None

    return await asyncio.to_thread(_read)


async def load_poster_url(img_path: str | None) -> str | None:
    """Read the source URL sidecar of a cached image; None for old caches without."""
    if not img_path:
        return None

    def _read() -> str | None:
        try:
            with open(f"data/{img_path}.url", encoding="utf-8") as f:
                return f.read().strip() or None
        except OSError:
            return None

    return await asyncio.to_thread(_read)
