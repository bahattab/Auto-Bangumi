# STRM Writer (example plugin)

After a torrent is organized, writes a `.strm` for each media file. Add the STRM directory to an Emby / Jellyfin library and put the media files on a cloud drive or in object storage; clients then read them directly from that address during playback, bypassing the media server. It demonstrates:

- `@subscribe(TorrentOrganized.kind)`: only files with `kind == "media"` are processed
- Delivery is at least once: identical content is not rewritten, so the modification time of the `.strm` does not change
- File operations go into `asyncio.to_thread` so they do not block the event loop

## Configuration

| Field | Example | Description |
| --- | --- | --- |
| Media root | `/downloads/Bangumi` | Path prefix to strip, as the downloader sees it (the same view as the event paths). Files outside it are skipped with a warning; `/` keeps the full path |
| STRM directory | `/downloads/STRM` | Directory to write `.strm` files to, as AutoBangumi sees it |
| URL prefix | `http://nas:8096/media/` | Prepended to the relative path. If it contains `://`, each path segment is percent-encoded (a space becomes `%20`); otherwise (such as the local path `/mnt/cloud/`) it is concatenated as is |

Example: for the media file `/downloads/Bangumi/A/Season 1/A S01E01.mkv`, the configuration above writes `/downloads/STRM/A/Season 1/A S01E01.strm` with the content `http://nas:8096/media/A/Season%201/A%20S01E01.mkv`.

A prefix ending in `/` is concatenated directly with the relative path; the plugin does not add a `/`. No `.strm` is written for subtitles.

## Install

```bash
cp -r examples/plugins/strm-writer config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", enable the plugin and fill in the three fields.

## Test

```bash
cd examples/plugins/strm-writer
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```

Related issue: [#428](https://github.com/EstrellaXD/Auto_Bangumi/issues/428)
