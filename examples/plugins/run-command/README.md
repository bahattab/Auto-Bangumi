# Run External Command (example plugin)

Runs an external command after a torrent is organized (`torrent.organized`) or a file is renamed (`file.renamed`), for example your own cleanup script, FileBot or hlink. It demonstrates:

- `@subscribe("*", timeout=...)` subscribes to all events and filters them by config; the handler timeout is raised above the command timeout
- `asyncio.create_subprocess_exec` runs the argument list directly, without a shell
- A command that times out is killed; on a non-zero exit code the last 2000 bytes of stderr are logged (discarded while reading, so any amount of output does not fill up memory). The plugin closes stderr once the command exits, so processes left in the background must redirect their own output. Failures are only logged and do not trip the plugin's circuit breaker

## Configuration

| Field | Description |
| --- | --- |
| Command | The program and its arguments, one per item, such as `/config/scripts/link.sh`, `{files}`. No shell is used, so pipes, redirects and `$variables` are not expanded; write the command as a script if you need them |
| Events | Which events to run after; only `torrent.organized` by default |
| Timeout (seconds) | Default 300, maximum 3600. The command is killed after the timeout |

## Fields passed to the command

Every field is an environment variable. When an item of the argument list is **entirely** a placeholder (the environment variable name without `AB_`, in lowercase, such as `{torrent_hash}`), that item is replaced with the field value; `{files}` expands to one argument per file. Only whole items are replaced: placeholders embedded in an argument, such as `--hash={torrent_hash}` or `sh -c "echo {new_path}"`, are not replaced and reach the program as they are; unknown placeholders are also kept.

File names come from RSS and may contain `;`, `$()` or quotes. Do not put placeholders into the script text of `sh -c`; in the script, read the event data from the `AB_*` environment variables and double-quote the variables:

```sh
#!/bin/sh
# /config/scripts/on-rename.sh, set the command to ["/config/scripts/on-rename.sh"]
ln -f "$AB_NEW_PATH" "/media/links/$(basename "$AB_NEW_PATH")"
```

| Environment variable | Event | Content |
| --- | --- | --- |
| `AB_EVENT` | All | Event name |
| `AB_BANGUMI_ID` | All | Anime id; empty for old torrents without the `ab:<id>` tag |
| `AB_DOWNLOADER_ID` | All | Downloader instance id |
| `AB_TORRENT_HASH` | `torrent.organized` | Torrent hash |
| `AB_FILES` | `torrent.organized` | Final paths of media and subtitle files, one per line. A path that itself contains a newline cannot be told apart by line; use the `{files}` argument if you need exact paths |
| `AB_OLD_PATH` / `AB_NEW_PATH` | `file.renamed` | Paths before and after renaming |
| `AB_FILE_KIND` | `file.renamed` | `media` or `subtitle` |

The command inherits AutoBangumi's environment variables, but AutoBangumi's own `AB_*` (such as the downloader password) are not passed to it. The events do not include the torrent's save directory; derive it from `AB_FILES` if needed. Paths are **as the downloader sees them**; if AutoBangumi and the downloader mount things differently, the script must convert them itself. Commands run one at a time in event order; later events queue while one is running.

`torrent.organized` is delivered at least once: every time AutoBangumi restarts, torrents already organized are published again. The script must be idempotent.

## Install

```bash
cp -r examples/plugins/run-command config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the command. With Docker the command runs inside the AutoBangumi container, so it can only use programs present in the image and scripts that are mounted in.

## Test

```bash
cd examples/plugins/run-command
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

Related issues: [#897](https://github.com/EstrellaXD/Auto_Bangumi/issues/897), [#668](https://github.com/EstrellaXD/Auto_Bangumi/issues/668)
