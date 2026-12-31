"""Example plugin: NFO writer.

Subscribes to ``torrent.organized``. For each media file ``<name>.mkv`` in the
event, writes ``<name>.nfo`` (Kodi / Jellyfin ``episodedetails``) next to it. The
season and episode numbers come from ``SxxEyy`` in the file name (the default output
of the built-in rename methods pn / advance / template contains it), and the show
name from the parent directory of ``Season N``.

- Paths in the event are as the downloader sees them: configure ``path_from`` /
  ``path_to`` to map them to the paths AutoBangumi sees (leave both empty if they
  are the same).
- Delivery is at-least-once: an existing ``.nfo`` is skipped, so duplicate events
  and files edited by the user are safe.
"""

import asyncio
import re
from pathlib import Path
from xml.sax.saxutils import escape

from pydantic import BaseModel, Field

from ab_sdk import Plugin, subscribe
from ab_sdk.events import TorrentOrganized

_EPISODE = re.compile(r"S(\d+)E(\d+(?:\.\d+)?)", re.IGNORECASE)


class Options(BaseModel):
    path_from: str = Field(
        "",
        title="Downloader path prefix",
        description="Path prefix as the downloader sees it; empty means no mapping",
    )
    path_to: str = Field(
        "",
        title="Local path prefix",
        description="Path of the same location in AutoBangumi",
    )


def to_local(path: str, options: Options) -> Path:
    src = options.path_from.rstrip("/")
    if src and (path == src or path.startswith(src + "/")):
        return Path(options.path_to.rstrip("/") + path[len(src) :])
    return Path(path)


def nfo_xml(media: Path) -> str | None:
    """Return None if the file name has no SxxEyy (movies, specials etc.)."""
    match = _EPISODE.search(media.stem)
    if match is None:
        return None
    show = media.parent.parent.name if media.parent.name.startswith("Season") else ""
    return (
        '<?xml version="1.0" encoding="utf-8" standalone="yes"?>\n'
        "<episodedetails>\n"
        f"  <showtitle>{escape(show)}</showtitle>\n"
        f"  <season>{int(match.group(1))}</season>\n"
        f"  <episode>{match.group(2).lstrip('0') or '0'}</episode>\n"
        "</episodedetails>\n"
    )


def write_nfo(media: Path) -> bool:
    """Return False if it exists or does not apply.

    Mode ``x`` guarantees that an existing file is never overwritten.
    """
    content = nfo_xml(media)
    nfo = media.with_suffix(".nfo")
    if content is None or not media.parent.is_dir():
        return False
    try:
        with nfo.open("x", encoding="utf-8") as fh:
            fh.write(content)
    except FileExistsError:
        return False
    return True


class NfoWriter(Plugin[Options]):
    config_model = Options

    @subscribe(TorrentOrganized.kind)
    async def on_organized(self, event: TorrentOrganized) -> None:
        for file in event.files:
            if file.kind != "media":
                continue
            media = to_local(file.path, self.config)
            if await asyncio.to_thread(write_nfo, media):
                self.ctx.log.info("Wrote %s", media.with_suffix(".nfo"))
