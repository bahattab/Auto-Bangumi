# NFO Writer (example plugin)

After a torrent is organized, writes a Kodi / Jellyfin format `.nfo` next to each media file (show name, season and episode only). It demonstrates:

- `@subscribe(TorrentOrganized.kind)`: events are delivered at least once, so the plugin ensures idempotency itself (an existing `.nfo` is skipped)
- Paths in the event are as the downloader sees them; `path_from` / `path_to` map them to local paths
- File operations go into `asyncio.to_thread` so they do not block the event loop

Refreshing the media library does not need a plugin: the built-in plugin `media-server-refresh` already supports Jellyfin / Emby / Plex.

## Install

```bash
cp -r examples/plugins/nfo-writer config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins" and enable the plugin.

## Test

```bash
cd examples/plugins/nfo-writer
uv add ../autobangumi_sdk-0.6.0-py3-none-any.whl   # The SDK is not on PyPI: use the actual path of the downloaded wheel
uv run pytest
```
