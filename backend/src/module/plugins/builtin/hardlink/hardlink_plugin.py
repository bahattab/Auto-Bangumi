"""Builtin plugin: hardlink into the media library (subscribes ``torrent.organized``).

After a torrent is organized, link its videos and subtitles into ``library_root``
with the same relative paths they have under ``source_root``. The download
directory stays as is and keeps seeding; deleting a torrent does not delete links in
the library.

- Event paths are as the downloader sees them; ``path_map`` converts them to AB's
  local paths first;
- across filesystems (EXDEV), copy, symlink or skip according to ``cross_device``;
- target exists and was not created by this plugin: skip and notify; created by this
  plugin earlier for the same episode (a version upgrade put a new file under the
  same name): replace atomically;
- events are delivered "at least once"; receiving an already linked file does nothing,
  and files the plugin placed that the user deleted from the library are not
  recreated, only backfill does that.
"""

import asyncio
import errno
import os
import secrets
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ab_sdk import Plugin, points, provider, subscribe
from ab_sdk.events import Event, SystemEvent, TorrentOrganized

Status = Literal["linked", "exists", "conflict", "failed"]

# Timeout for one torrent: copying a whole season across disks can take minutes
LINK_TIMEOUT = 3600.0

# ponytail: backfill picks files by extension, same set as the host's core media_files;
# plugins cannot import module.*, so if a user swaps plugins.slots.media_files this
# one, this has to query it through the SDK instead
BACKFILL_SUFFIXES = frozenset({".mp4", ".mkv", ".ass", ".srt"})


class PathMap(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    downloader: str = Field(
        default="default", title="Downloader", description="Downloader instance id"
    )
    from_: str = Field(
        alias="from",
        title="Downloader path",
        description="Path prefix as the downloader sees it",
    )
    to: str = Field(
        title="Local path", description="Same location's path in AutoBangumi"
    )


class Options(BaseModel):
    path_map: list[PathMap] = Field(
        default_factory=list,
        title="Path mapping",
        description=(
            "When the downloader and AutoBangumi do not share one filesystem view "
            "(e.g. separate containers), replace downloader path prefixes with local "
            "ones; longest prefix wins, unmatched paths are used as is"
        ),
    )
    source_root: str = Field(
        title="Download root",
        description="Local path; the library keeps the same directory layout",
    )
    library_root: str = Field(
        title="Library directory",
        description=(
            "Links go here; hardlinks require the same filesystem as the download root"
        ),
    )
    cross_device: Literal["copy", "symlink", "skip"] = Field(
        default="copy",
        title="Across filesystems",
        description="copy: copy the file, symlink: create a symlink, "
        "skip: skip and notify",
    )

    @field_validator("source_root", "library_root")
    @classmethod
    def _absolute(cls, value: str) -> str:
        if not os.path.isabs(value):
            raise ValueError("must be an absolute path")
        return os.path.normpath(value)

    @model_validator(mode="after")
    def _library_outside_source(self) -> Options:
        # A library inside the download directory would make backfill re-link itself
        if Path(self.library_root).is_relative_to(self.source_root):
            raise ValueError("library directory must not be inside the download root")
        return self


@dataclass(frozen=True, slots=True)
class HardlinkFailed(SystemEvent):
    """Some files of a torrent could not be linked into the library (target occupied,
    skipped across filesystems, etc.)."""

    kind: ClassVar[str] = "hardlink.failed"
    severity: ClassVar[str] = "warning"

    torrent_hash: str
    files: str  # one per line: path: reason

    def dedup_key(self) -> str | None:
        return f"hardlink.failed:{self.torrent_hash}"

    def describe(self) -> tuple[str, str]:
        return ("Hardlink incomplete", f"Torrent: {self.torrent_hash}\n{self.files}")


@dataclass(frozen=True, slots=True)
class HardlinkLinked(Event):
    """New files of a torrent were placed in the library. A cross-disk copy can take
    longer than the refresh delay, so media-server-refresh subscribes to this and
    refreshes again once the files are in place."""

    kind: ClassVar[str] = "hardlink.linked"

    torrent_hash: str


def _identity(path: Path) -> list[int]:
    """File identity (symlinks not followed). Includes size and mtime: inodes may be
    reused after the old file is deleted."""
    st = os.lstat(path)
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def _same(src: Path, dst: Path) -> bool:
    """dst is a hardlink, symlink or copy2 copy of src (same size and mtime)."""
    try:
        if os.path.samefile(src, dst):
            return True
    except OSError:  # broken symlink
        return False
    s, d = os.stat(src), os.lstat(dst)
    return stat.S_ISREG(d.st_mode) and (s.st_size, s.st_mtime_ns) == (
        d.st_size,
        d.st_mtime_ns,
    )


def _make(src: Path, dst: Path, cross_device: str) -> tuple[Status, str]:
    """Create the link or copy at a temp file in the same directory, then atomically
    move it to ``dst``: an interrupted copy (disk full, plugin reload, process exit)
    leaves no half file at the target, and a version upgrade never leaves the target
    briefly missing. The temp name is unique: backfill and the subscription may handle
    the same target concurrently."""
    tmp = dst.with_name(f".{dst.name}.{secrets.token_hex(4)}.ab-hardlink")
    try:
        try:
            os.link(src, tmp)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            if cross_device == "skip":
                return "failed", "not on the same filesystem as the library; skipped"
            if cross_device == "symlink":
                os.symlink(src, tmp)
            else:
                shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return "linked", ""


# Files placed by the plugin: [source identity, target identity]
Record = list[list[int]]


def place(
    src: Path, dst: Path, owned: Record | None, cross_device: str, restore: bool
) -> tuple[Status, str, Record | None]:
    """File operation run in a thread. ``owned`` is the record of the file the plugin
    last placed at ``dst``; None means the plugin did not create ``dst``. When
    ``restore`` is False, a file the plugin placed that was later deleted is not
    recreated. Returns the new record with linked / exists."""
    ident = _identity(src)
    if os.path.lexists(dst):
        here = _identity(dst)
        # Points to the source or is a copy of it: even if the record was never written
        # (coroutine cancelled, process exit), treat it as placed by us and record it
        if _same(src, dst) or owned == [ident, here]:
            return "exists", "", [ident, here]
        # The target was replaced with another file (put by the user): do not overwrite
        if owned is None or owned[1] != here:
            return (
                "conflict",
                "a file with the same name not created by this plugin is in the library",
                None,
            )
        # Otherwise a version upgrade: a new file for the same episode, replace the
        # link this plugin created before
    elif owned is not None and owned[0] == ident and not restore:
        # The plugin placed this file and it was later deleted (user cleaning watched
        # episodes): redelivered events do not restore it, only a manual backfill does
        return "exists", "", owned
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
    status, reason = _make(src, dst, cross_device)
    return status, reason, [ident, _identity(dst)] if status == "linked" else None


class HardlinkPlugin(Plugin[Options]):
    config_model = Options

    def to_local(self, path: str, downloader: str) -> str:
        best: tuple[str, str] | None = None
        for m in self.config.path_map:
            prefix = m.from_.rstrip("/")
            if m.downloader != downloader:
                continue
            if path != prefix and not path.startswith(f"{prefix}/"):
                continue
            if best is None or len(prefix) > len(best[0]):
                best = (prefix, m.to.rstrip("/"))
        if best is None:
            return path
        return best[1] + path[len(best[0]) :]

    async def link(self, src: Path, restore: bool = False) -> tuple[Status, str]:
        try:
            rel = Path(os.path.normpath(src)).relative_to(self.config.source_root)
        except ValueError:
            return "failed", f"not under the download root {self.config.source_root}"
        dst = Path(self.config.library_root) / rel
        key = f"link:{dst}"
        owned = await self.ctx.kv.get(key)
        try:
            status, reason, record = await asyncio.to_thread(
                place, src, dst, owned, self.config.cross_device, restore
            )
        except OSError as e:
            return "failed", str(e)
        if record is not None and record != owned:
            await self.ctx.kv.set(key, record)
        return status, reason

    @subscribe(TorrentOrganized.kind, timeout=LINK_TIMEOUT)
    async def on_organized(self, event: TorrentOrganized) -> None:
        problems: list[str] = []
        linked = False
        for f in event.files:
            status, reason = await self.link(
                Path(self.to_local(f.path, event.downloader_id))
            )
            linked = linked or status == "linked"
            if status in ("conflict", "failed"):
                problems.append(f"{f.path}: {reason}")
        if linked:
            self.ctx.bus.publish(HardlinkLinked(torrent_hash=event.torrent_hash))
        if problems:
            self.ctx.log.warning(
                "torrent %s not fully linked: %s", event.torrent_hash, problems
            )
            self.ctx.bus.publish(
                HardlinkFailed(
                    torrent_hash=event.torrent_hash, files="\n".join(problems)
                )
            )

    async def backfill(self) -> dict[Status, int]:
        """Backfill existing videos and subtitles under the download root into the
        library (runs only when the user triggers it)."""
        root = Path(self.config.source_root)
        files = await asyncio.to_thread(
            lambda: sorted(
                p
                for p in root.rglob("*")
                if p.is_file() and p.suffix.lower() in BACKFILL_SUFFIXES
            )
        )
        counts: dict[Status, int] = {
            "linked": 0,
            "exists": 0,
            "conflict": 0,
            "failed": 0,
        }
        for src in files:
            status, _ = await self.link(src, restore=True)
            counts[status] += 1
        self.ctx.log.info("backfill done: %s", counts)
        return counts

    @provider(points.API_ROUTER, id="api")
    def api(self) -> APIRouter:
        router = APIRouter()

        @router.post("/backfill")
        async def backfill() -> dict[Status, int]:
            return await self.backfill()

        return router
