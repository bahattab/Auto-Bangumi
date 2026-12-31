# Manual Pick (example plugin)

A demo of frontend slots: the anime detail page gets an extra "Manual pick" tab that lists the torrents of the rule; click "Pick" to record a choice.

Capabilities used:

- Manifest `[[plugin.ui]]`, slot `bangumi.detail.tab`
- The plugin's own `api_router` (`/api/v1/plugins/manual-pick/picks/<bangumi_id>`)
- The host's read-only API (`/api/v1/bangumi/<id>/torrents`, through `host.api.get`)
- Events: the route publishes `manual-pick.picked`; the component subscribes with `host.events.on` and refreshes

## Build the frontend

The frontend source is in `web-src/` (TypeScript, Vite library mode, template from `webui/packages/plugin-ui/template/`). The output is written to `web/index.js`, which is the `entry` of the manifest's `[[plugin.ui]]`. `web/` is committed to the repository for local development and `ab-plugin validate`; the CI of a plugin repository discards it and rebuilds it.

```bash
cd web-src && pnpm install && pnpm build
```

`@autobangumi/plugin-ui` points via `link:` to `webui/packages/plugin-ui` in the repository (it only provides types).

## Test

```bash
uv run pytest -q -c pyproject.toml --rootdir . tests   # run from the backend/ directory
```

## Install

```bash
cp -r examples/plugins/manual-pick config/plugins/local/
```

In Settings → Plugins, turn on "Allow unsigned plugins", then enable `manual-pick`.

SDK 0.x has no API to make the downloader download a specific torrent, so the plugin only records the pick and does not start a download.
The examples are not in the Docker image.
