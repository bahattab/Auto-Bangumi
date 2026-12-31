"""Example plugin: STRM writer.

Subscribes to ``torrent.organized``. For each media file in the event, strips the
path prefix ``media_root`` to get the relative path ``rel``, and writes
``<strm_root>/<rel with .strm suffix>`` containing ``url_prefix + rel``. Emby /
Jellyfin read that address directly when playing a ``.strm``, so the media files can
live on a cloud drive or in object storage.

- ``media_root`` and the event paths are both as the downloader sees them, so no
  path mapping is needed; ``strm_root`` is the local directory AutoBangumi sees.
- A ``url_prefix`` containing ``://`` is treated as a URL and each path segment is
  percent-encoded; otherwise (a local path) it is concatenated as is.
- Delivery is at-least-once: identical content is not rewritten; a changed
  ``url_prefix`` is applied on the next event.
"""

import asyncio
import posixpath
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel, Field

from ab_sdk import Plugin, subscribe
from ab_sdk.events import TorrentOrganized


class Options(BaseModel):
    strm_root: str = Field(
        "",
        title="STRM directory",
        description="Directory for .strm files (path in AutoBangumi)",
    )
    url_prefix: str = Field(
        "",
        title="URL prefix",
        description=(
            "Prepended to the relative path, e.g. http://nas:8096/media/ or the local "
            "path /mnt/cloud/"
        ),
    )
    media_root: str = Field(
        "",
        title="Media root",
        description=(
            "Path prefix to strip, as seen by the downloader, e.g. /downloads/Bangumi; "
            "the directory structure below it is mirrored"
        ),
    )


def relative(path: str, media_root: str) -> str | None:
    """Return None if ``path`` is not under ``media_root`` (or is it)."""
    # For media_root "/", root is empty and the prefix "/" still matches every
    # absolute path
    root = media_root.rstrip("/")
    if not media_root or not path.startswith(root + "/"):
        return None
    rel = posixpath.normpath(path[len(root) + 1 :])
    # "." would write <strm_root>.strm, which is outside strm_root
    if rel in (".", "..") or rel.startswith("../"):
        return None
    return rel


def strm_target(rel: str, options: Options) -> tuple[Path, str]:
    """(.strm path, file content)."""
    link = quote(rel, safe="/") if "://" in options.url_prefix else rel
    strm = Path(options.strm_root, *rel.split("/")).with_suffix(".strm")
    return strm, options.url_prefix + link


def write_strm(strm: Path, content: str) -> bool:
    """Return False without rewriting if the content is identical."""
    if strm.is_file() and strm.read_text(encoding="utf-8") == content:
        return False
    strm.parent.mkdir(parents=True, exist_ok=True)
    strm.write_text(content, encoding="utf-8")
    return True


class StrmWriter(Plugin[Options]):
    config_model = Options

    @subscribe(TorrentOrganized.kind)
    async def on_organized(self, event: TorrentOrganized) -> None:
        cfg = self.config
        if not cfg.strm_root or not cfg.url_prefix:
            return
        for file in event.files:
            if file.kind != "media":
                continue
            rel = relative(file.path, cfg.media_root)
            if rel is None:
                self.ctx.log.warning(
                    "%s is not under the media root %s", file.path, cfg.media_root
                )
                continue
            strm, content = strm_target(rel, cfg)
            if await asyncio.to_thread(write_strm, strm, content):
                self.ctx.log.info("Wrote %s", strm)
