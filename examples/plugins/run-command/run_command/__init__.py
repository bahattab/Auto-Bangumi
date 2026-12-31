"""Example plugin: run an external command after organizing.

Subscribes to all events (``@subscribe("*")``) and runs ``command`` only for the
``torrent.organized`` / ``file.renamed`` events listed in the config. The command is
an argument list passed straight to ``exec`` without a shell, so spaces, ``$`` and
``;`` in arguments reach the program literally.

Event fields are passed to the command as ``AB_*`` environment variables. An
argument that is exactly ``{field}`` is replaced with the field value (``{files}``
expands to one argument per file). Placeholders embedded in an argument are not
replaced, so that file names are never spliced into script text such as ``sh -c``:

- Both events: ``AB_EVENT``, ``AB_BANGUMI_ID`` (may be empty for old torrents),
  ``AB_DOWNLOADER_ID``
- ``torrent.organized``: ``AB_TORRENT_HASH``, ``AB_FILES`` (paths of media and
  subtitle files, one per line)
- ``file.renamed``: ``AB_OLD_PATH``, ``AB_NEW_PATH``, ``AB_FILE_KIND``

Paths are as the downloader sees them. A command that times out is killed; on a
non-zero exit code the last 2000 bytes of stderr are logged. Command failures are
only logged, never raised to the host: a broken external script should not trip the
plugin's circuit breaker.
"""

import asyncio
import os
import re
from subprocess import DEVNULL

from pydantic import BaseModel, Field

from ab_sdk import Event, Plugin, subscribe
from ab_sdk.events import FileRenamed, TorrentOrganized

MAX_TIMEOUT = 3600
STDERR_TAIL = 2000
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


class Options(BaseModel):
    command: list[str] = Field(
        default_factory=list,
        title="Command",
        description=(
            "Program and its arguments, one per item, e.g. /config/scripts/link.sh, "
            "{files}. No shell is used; only arguments that are exactly a placeholder "
            "are replaced"
        ),
    )
    events: list[str] = Field(
        default_factory=lambda: [TorrentOrganized.kind],
        title="Events",
        description="Events to run after: torrent.organized, file.renamed",
    )
    timeout: int = Field(
        300,
        ge=1,
        le=MAX_TIMEOUT,
        title="Timeout (seconds)",
        description="The command is killed after the timeout",
    )


def event_fields(event: Event) -> dict[str, str] | None:
    """Event -> fields (lowercase keys, no ``AB_`` prefix); None if unsupported."""
    match event:
        case TorrentOrganized():
            specific = {
                "torrent_hash": event.torrent_hash,
                "files": "\n".join(f.path for f in event.files),
            }
        case FileRenamed():
            specific = {
                "old_path": event.old_path,
                "new_path": event.new_path,
                "file_kind": event.file_kind,
            }
        case _:
            return None
    bangumi_id = "" if event.bangumi_id is None else str(event.bangumi_id)
    return {
        "event": event.kind,
        "bangumi_id": bangumi_id,
        "downloader_id": event.downloader_id,
        **specific,
    }


def build_argv(
    command: list[str], fields: dict[str, str], files: list[str]
) -> list[str]:
    """Replace arguments that are exactly ``{field}`` with the field value.

    ``{files}`` expands to one argument per file. It uses the original path list
    instead of splitting ``AB_FILES`` by line, so a newline in a path does not
    produce extra arguments. Arguments that only contain a placeholder as a part, and
    unknown placeholders, are kept as they are.
    """
    argv: list[str] = []
    for arg in command:
        m = _PLACEHOLDER.fullmatch(arg)
        if m is None or m[1] not in fields:
            argv.append(arg)
        elif m[1] == "files":
            argv.extend(files)
        else:
            argv.append(fields[m[1]])
    return argv


async def drain_tail(stream: asyncio.StreamReader, tail: bytearray) -> None:
    """Drain ``stream``, keeping only the last ``STDERR_TAIL`` bytes (bounded)."""
    while chunk := await stream.read(65536):
        tail += chunk
        del tail[:-STDERR_TAIL]


def build_env(fields: dict[str, str]) -> dict[str, str]:
    """Inherit the host environment (else no PATH in the child) and add ``AB_*``.

    The host's own ``AB_*`` (e.g. ``AB_DOWNLOADER_PASSWORD``) are not passed to the
    command.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("AB_")}
    return {**env, **{f"AB_{k.upper()}": v for k, v in fields.items()}}


class RunCommand(Plugin[Options]):
    config_model = Options

    @subscribe("*", timeout=MAX_TIMEOUT + 10)
    async def on_event(self, event: Event) -> None:
        cfg = self.config
        if not cfg.command or event.kind not in cfg.events:
            return
        fields = event_fields(event)
        if fields is None:
            return
        files = (
            [f.path for f in event.files] if isinstance(event, TorrentOrganized) else []
        )
        argv = build_argv(cfg.command, fields, files)
        # A self-made pipe instead of stderr=PIPE: the plugin closes the read end
        # itself. If background children of the command inherit stderr, the pipe only
        # closes when they exit, and the host must not stay attached to it
        stream = asyncio.StreamReader()
        r, w = os.pipe()
        pipe, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(stream), os.fdopen(r, "rb")
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=DEVNULL,
                stdout=DEVNULL,
                stderr=w,
                env=build_env(fields),
            )
        except OSError as e:
            pipe.close()
            self.ctx.log.warning("Could not start command %s: %s", argv[0], e)
            return
        finally:
            os.close(w)
        # Discard while reading: a command flooding stderr neither blocks on a full
        # pipe nor fills up memory or disk
        tail = bytearray()
        reader = asyncio.create_task(drain_tail(stream, tail))
        try:
            # Completion is decided by proc.wait() alone, not by EOF on stderr
            async with asyncio.timeout(cfg.timeout):
                await proc.wait()
        except TimeoutError:
            self.ctx.log.warning(
                "Command %s exceeded %s seconds and was terminated",
                argv[0],
                cfg.timeout,
            )
            return
        finally:
            # Leave no orphan process on timeout or when the host cancels handling
            # ponytail: only the direct child is killed; processes the command spawns
            # are the responsibility of the script
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            # Give the reader a moment to drain the pipe; give up if background children
            # keep it open
            await asyncio.wait({reader}, timeout=0.5)
            reader.cancel()
            pipe.close()
        if proc.returncode:
            self.ctx.log.warning(
                "Command %s failed with exit code %s: %s",
                argv[0],
                proc.returncode,
                tail.decode(errors="replace").strip(),
            )
        else:
            self.ctx.log.info("Command %s finished (%s)", argv[0], event.kind)
