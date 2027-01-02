# [Unreleased]

- **Added (Windows)**: AutoBangumi runs as a single `AutoBangumi.exe`, without Docker, Python or Node.js. Data is stored in `%LOCALAPPDATA%\AutoBangumi`. See `docs/deploy/windows.md`
- **Added (language)**: Arabic interface with a right-to-left layout. The language button in the top bar is now a menu
- **Added (translation)**: Titles, feed names, errors, release notes and plugin texts are translated into the interface language (English or Arabic), for display only. By default the text is sent to Google Translate or MyMemory; you can set your own LibreTranslate server or turn it off in the settings
- **Fixed (RSS)**: **Refresh all** now also creates rules for new series in an aggregate feed. Before, it stored their current episodes as unmatched and they were never downloaded
- **Changed (notifications)**: The default text of push notifications is English instead of Chinese. A custom template is not affected
- **Changed (docs)**: README, docs, code comments and developer messages are in English. The Chinese and Japanese copies of the docs were removed

# [4.0.2] - 2026-12-27

4.0.2 is a bug-fix release: it replaces the retired OpenAI default model, adapts to Mikan's new page layout, and fixes several problems in renaming, RSS, and the interface.

- **Changed (LLM default model)**: The OpenAI default model changes from `gpt-5-mini` to `gpt-6.1-terra`; the former was retired on 2026-12-11 (#1169). **Saved settings are not changed automatically**: if your model is set to `gpt-5-mini`, change it to the new model on the settings page
- **Fixed (LLM parsing)**: OpenAI reasoning models (`gpt-5*`, `gpt-6*`, `o1`, `o3`, `o4`) do not accept `temperature=0`, so requests were rejected and LLM parsing never returned a result. This parameter is no longer sent to these models (#1169)
- **Changed (Mikan parsing)**: Adapted to Mikan's new page layout. The bangumi title is now read from the structured data embedded in the page, and the poster URL is now obtained through Public API v1; pages without structured data are still parsed as the old layout
- **Fixed (Mikan parsing)**: Subscriptions using `mikanime.tv` could not get posters. That domain redirects to the main site; after the redirect, pages and posters are now requested from the main site's domain
- **Fixed (rename)**: After deleting a download task and its files and then downloading the same torrent again, the files were no longer renamed and entered the media library under their original names. The files in the downloader are now checked, and when the original file names reappear they are renamed again and plugins such as hard link are notified again (#1158)
- **Fixed (interface)**: With many torrents in the downloader, the WebUI froze on Safari and iOS. The torrent list now sends only the fields that are used; `GET /api/v1/downloader/torrents` and SSE no longer return fields such as `magnet_uri` (#1167)
- **Fixed (RSS)**: When adding RSS manually, the preview now uses the exclude words from settings instead of always excluding batches such as `01-06`; subscriptions containing only batches can also identify the bangumi (#1168)
- **Fixed (file name parsing)**: In dot-separated file names such as `S01E01.2025` and `S01E01.1080p`, the year or resolution is no longer treated as a decimal episode number, and titles no longer gain extra dots at the start or end (#1155, #1172)
- **Fixed (file name parsing)**: `Season 2 第26話` is no longer recognized as episode 2; “第N話” takes priority over other numbers in the file name (#1156)
- **Fixed (plugins)**: Input fields lost focus when a plugin used Shadow DOM inside a dialog (#1163)
- **Docs**: Updated the local deployment docs: Python 3.14 is required, the dependency and startup commands now use a virtual environment, and access via `127.0.0.1:7892` is explained (#1159)

# [4.0.1] - 2026-11-19

4.0.1 is a bug-fix release: it upgrades dependencies with known vulnerabilities and fixes several problems in RSS filtering, background tasks, and parsing.

- **Security (dependencies)**: Upgraded dependencies with known vulnerabilities. Backend: pyjwt 2.15.1, urllib3 2.8.0, pyasn1 0.6.5, anyio 4.16.0, cbor2 5.9.0, soupsieve 4.1.2; follow-redirects, lodash, postcss, nanoid, and others among the WebUI build dependencies were updated accordingly
- **Fixed (RSS filtering)**: When the global filter words contained an empty item (for example, an extra blank line left in settings), or a rule's filter words ended with an extra comma, every torrent was excluded and nothing was downloaded, with no error in the log. Empty items are now ignored; an invalid regex is matched literally instead of making the whole subscription refresh fail
- **Fixed (background tasks)**: If reading the RSS / rename interval failed after a configuration reload, the corresponding background loop stopped permanently without logging until restart. The error is now logged and retried after 60 seconds
- **Fixed (Mikan parsing)**: When the poster `url()` on a bangumi page had no quotes, parsing raised an uncaught exception and fetching that torrent's metadata failed. Quotes are now optional, and if the poster cannot be obtained only the poster is skipped
- **Fixed (broadcast calendar)**: A bangumi with an empty title was matched to the first bangumi in the Bangumi.tv calendar and showed the wrong broadcast day
- **Fixed (stability)**: No reference was held to the task that delayed closing the old client after an LLM configuration change, or to the task that closed subscribers on plugin unsubscribe, so they could be garbage-collected mid-run; synchronous file writes while downloading the update bundle blocked the event loop, so writing now happens in a thread
- **Fixed (plugins)**: When two plugins declared scheduled tasks with the same name (`@provider(points.SCHEDULED_TASK, id="sync")`), the later-loaded plugin could not be enabled because of an id conflict. A scheduled task id now only needs to be unique within its plugin, and reloading or disabling one plugin does not affect same-named tasks of other plugins (#1162)
- **Development**: Backend type checking switched from mypy to ty, ruff gained the UP, B, C4, PIE, SIM, ASYNC, PERF, and RUF rules; the WebUI switched from ESLint to oxlint + oxfmt and was fully reformatted once

# [4.0.0] - 2026-10-24

4.0 stable release: the plugin-based refactor. There are no code changes compared with 4.0.0-beta.9; only documentation and release notes were updated. For the full notes (read before upgrading, breaking changes, new features), see [docs/changelog/4.0.md](docs/changelog/4.0.md).

- **Changed (image tags)**: `latest` points to 4.0. 3.3 users on `latest` will be upgraded to 4.0 the next time they pull the image; back up `config` and `data` first; to hold off upgrading, pin to `3.3.7`
- **Docs**: The deployment docs, upgrade guide, and README now use stable-release wording; the image tag table in the upgrade guide now lists `4.0.0` / `latest` / `3.3.7` and states that the in-app update cannot upgrade from 3.3 to 4.0
- **Changed (repository)**: The docs site and plugin market are now published from `main`; plugin listing PRs now target `main`

# [4.0.0-beta.9] - 2026-10-24

- **Fixed (upgrade and rollback)**: When upgrading to 4.0 again after rolling back to 3.3 and restoring the database, the database backup `data.db.v3.bak` is regenerated from the rolled-back 3.3 database. Previously the backup from the first upgrade was kept, so rolling back again lost the changes made in 3.3 during the rollback period. When a failed migration makes the container restart repeatedly, there is still only one backup
- **Fixed (rename)**: An error in one downloader instance during renaming no longer aborts that round of renaming for the other instances
- **Docs (rollback)**: The rollback steps now include “delete `data.db-wal` and `data.db-shm`”; if they are not deleted, SQLite writes the 4.0 changes back into the restored database; restore the highest-numbered `config.json.v3.bak.N` as the configuration; the database version in the upgrade guide is corrected to schema v28
- **Docs (plugin development)**: The HTTP client in the plugin development skill is now `httpx2`, and the example list was completed; the example plugin test steps now include “install the SDK wheel first”

# [4.0.0-beta.8] - 2026-10-22

- **Fixed (interface)**: Checked page by page on desktop (1280 / 1920), tablet, and phone, in light and dark, Chinese and English, and fixed 136 button and text alignment, animation, and layout problems. The more serious ones: group names in phone search results were squeezed to one character per line; on short screens the tops of the cards on the login page and setup wizard were clipped; the downloader table overflowed horizontally on phones, tablets, and narrow desktops (secondary columns are now collapsed according to the available width); the Passkey list and torrent checkboxes were invisible in dark mode; long calendar titles stretched the grid and pushed Saturday and Sunday off screen; “This plugin has no page” flashed when leaving a plugin page; on touch screens an invisible button at the top left of pinned cards unpinned them when tapped
- **Changed (interface)**: Dialogs and inputs in the setup wizard, login page, add RSS, offset detection, search confirmation, and more now use unified components with consistent height, rounding, focus, and Esc behavior; setup wizard steps have transitions; before saving plugin options, a field shows its error only after leaving the input
- **Fixed (interface)**: Pressing Esc in the search confirmation window sometimes closed the whole search window; when offset detection results returned slowly, they popped up on a confirmation window that was closed or belonged to another bangumi; the LLM authorization dialog kept polling in the background after being closed
- **Fixed (security)**: Release notes now use the same Markdown rendering as plugin READMEs, and only http(s) links are accepted
- **Fixed (rename)**: When a task in qBittorrent was deleted between two requests, the whole renaming round no longer fails; only that task is skipped
- **Fixed (downloader page)**: The English status “Downloading” is no longer truncated
- **Docs**: Updated the docs site screenshots to the 4.0 interface, one set each in Chinese and English, and added plugin and downloader screenshots

# [4.0.0-beta.7] - 2026-10-22

- **Fixed (mobile interface)**: Checked page by page at 360 / 390 px width and fixed 22 overflow and overlap problems: the buttons and running status at the right of the top bar were pushed off screen; the notification panel extended beyond the screen (now a bottom drawer on phones); the dark mode button in the bottom navigation was invisible; the “Needs review” hint text in rule editing was squeezed to one character per line; the refresh button of RSS subscriptions with long names was pushed out of the card; long calendar titles clipped the rule count badge; the downloader selection action bar covered the last few rows; plugin market category tags overflowed and list rows overlapped; status tags in notification settings and access tokens wrapped, and more
- **Fixed (tablet)**: The name column of the RSS table was squashed out of sight; the downloader selection action bar covered the sidebar
- **Changed (interface)**: Torrent names show at most 2 lines and the episode number is no longer cut off; the “Archived” badge moved to the top left of the poster; downloader group headers for Windows paths show the short name
- **Added (plugins)**: The “Apprise notification” plugin is listed in the plugin market (apprise-notifier, thanks to @LTSlw for #942)

# [4.0.0-beta.6] - 2026-10-21

- **Added (notifications)**: Bark can set the sound, group, interruption level, icon, and the URL opened on click, all optional (#792)
- **Added (plugins)**: 4 official plugins listed in the plugin market: run external command (run-command, #897 #668), STRM files (strm-writer, #428), Synology Chat notification (#887), and Slack notification (#277); plugin permissions gain a “Run external commands” label
- **Changed (plugin notification channels)**: Notification channels provided by plugins also receive the filled-in common fields (such as token, url) in `extra`, with `$VAR` references in them expanded
- **Fixed (login)**: Fixed the page not redirecting after a successful login and needing a manual refresh (#1145, thanks to @1571394785 for the investigation)
- **Fixed (WebUI)**: Switching the type while adding a notification service now clears the fields filled in for the previous type

# [4.0.0-beta.5] - 2026-10-21

- **Fixed (search subscriptions)**: Subscriptions created from search results (such as Nyaa) no longer carry the episode number in the keywords (`S03E02` → `S03`), so they receive updates for the whole season (#1138). On the first start after upgrading, episode numbers in existing search subscription links are corrected automatically, with each change logged (database migration v28)
- **Fixed (download-complete notification)**: A notification is now also sent on download completion when the file path does not need to change (rename method is “no rename”, or the file name already follows the rules), only once per torrent (#1082, thanks to #1083). Note: after upgrading, “no rename” users may get one catch-up notification each for a few completed torrents that had never been processed
- **Fixed (offset detection)**: When a rescan finds no offset, the previous offset flag is cleared automatically; an airing bangumi whose episode numbers exceed TMDB is still flagged but notified only once, for the user to dismiss or apply; while an offset remains, the reason and suggestion are updated without repeating the notification; TMDB data for unfinished bangumi is cached for 24 hours before refreshing; archived bangumi no longer appear in the pending review list (#1072)
- **Fixed (delete rule)**: Deleting a rule now deletes the corresponding torrent records in one batch, shortening the database write lock time (#1113)
- **Fixed (WebUI)**: Missing icons on the notification settings and RSS pages are shown again; the highlight of the settings page left navigation is aligned with the scroll position (see #1119, thanks to @JessySnow); copying access tokens and the RSS link on the search confirmation page now works on HTTP deployments, and a failed token copy shows a notice
- **Fixed (security)**: The poster endpoint `/posters` now strictly checks that the file is inside the poster directory

# [4.0.0-beta.4] - 2026-10-20

- **Fixed (logs)**: In beta.3 the log file `data/log.txt` stayed empty and the log page had no content; this is restored
- **Fixed (downloader page)**: Torrent progress and speed refresh in real time with the event stream again (they stopped updating in beta.3)
- **Improved (downloader page)**: Changed to a single virtual-scrolling table, with groups as collapsible header rows and checking a group row selecting the whole group; with 20,000 torrents the opening time drops from about 15 seconds to under 0.2 seconds, memory from about 3 GB to a few dozen MB, and switching pages no longer crashes
- **Improved (RSS refresh)**: Each subscription is pulled only once per round (still 2 seconds apart for the same site); aggregate subscriptions skip torrents already matched by the subscription instead of rematching every entry each round, while unmatched torrents are still re-analyzed each round; CPU time per refresh round and interface stutter drop noticeably when there are many rules. Titles not found on TMDB are cached for 6 hours; failed requests are not cached
- **Improved (event stream)**: The downloader list is no longer pushed when unchanged, and multiple tabs share one downloader query; only new log lines are pushed; a tab hidden for 30 seconds disconnects the event stream and reconnects automatically when brought to the foreground. Traffic per tab drops by about 80 %
- **Improved (loading)**: gzip compression for static files and API responses; hashed frontend files are cached for one year while the page is revalidated every time, so old files are not loaded after an upgrade; the frontend bundles only the Vue runtime, and non-default languages and dialogs such as search and rule editing load on demand; the glow animation on cards pending review no longer keeps using CPU
- **Improved (startup)**: The MCP sub-application is built only on the first `/mcp` request, and Passkey dependencies are imported on demand, so startup is faster and uses about 30 MB less memory; the Docker image ships precompiled bytecode

# [4.0.0-beta.3] - 2026-10-20

- **Breaking change (MCP)**: MCP upgraded to mcp 2.3, offering only Streamable HTTP at the `/mcp` endpoint (`/mcp/` redirects to `/mcp`); the old SSE endpoint `/mcp/sse` is removed, so update the address in your MCP client. Tokens and IP allowlist are unchanged. Plugin MCP tool arguments are validated against `input_schema`, and an invalid `input_schema` itself counts toward the circuit breaker
- **Breaking change (API)**: Calls with a JSON body must send `Content-Type: application/json`, or they get 422; unknown `/api/…` paths return 404 instead of the WebUI page; `/api/v1/search/bangumi` without keywords returns an empty event stream
- **Breaking change (plugin SDK)**: `ab_sdk` is bumped to 0.6.0: `AdapterContext.build_http_client` returns `httpx2.AsyncClient`; plugins that only call `get` / `post` need no change, but to catch network errors use `httpx2.HTTPError` instead; plugin projects and the SDK wheel require Python 3.14, and `ab-plugin new` generated projects and example plugins are updated accordingly
- **Changed (runtime)**: The Docker image now uses Python 3.14; backend dependencies upgraded to FastAPI 0.150 / Starlette 1.9 / uvicorn 0.54, sqlmodel 0.0.48 / SQLAlchemy 2.1.5 / pydantic 2.14, openai 3 / anthropic 1 / google-genai 2.31; the HTTP client is now httpx2, and SOCKS5 proxies use native support (domain names are still resolved on the proxy side)
- **Changed (WebUI)**: Icons replaced with Lucide, and dialogs, menus, and collapsible panels now use naive-ui; opening a dropdown menu moves focus into the menu and announces the current item, and collapsible panel bodies are labelled by their titles; copying the RSS link on HTTP (non-HTTPS) deployments falls back to a compatible method instead of doing nothing. Service Worker is no longer registered, and the old `sw.js` unregisters itself and clears the cache
- **Improved (shutdown)**: Shutdown or restart waits at most 5 seconds for open event streams, so it no longer hangs because a WebUI tab is still open
- **Development**: Node 24, pnpm 12, uv 0.13; frontend upgraded to Vite 8 / TypeScript 6 / Vitest 5 / vue-router 5 / pinia 4 / VueUse 15 / vue-i18n 11 / UnoCSS 66 / Storybook 10; ESLint 10 + `@antfu/eslint-config` replaces Prettier; the backend now uses `ruff format` (CI checks formatting, and formatting commits are recorded in `.git-blame-ignore-revs`)

# [4.0.0-beta.2] - 2026-10-09

- **Added (plugin market)**: Third-party plugins are listed via PR: put the author's repository, a pinned full commit, the subdirectory, and the reviewed zip `sha256` in `plugins/registry/<id>.toml`. On a PR, the `plugin-registry` workflow runs the author's tests (at least 1, all passing) and the frontend build (`web-src/`, pnpm `--frozen-lockfile --ignore-scripts`) using the base branch's check script, and writes the result to the Job Summary; after merge each plugin is built separately, and the signing job accepts only a zip whose `sha256` matches the entry, signs it with a separate plugin signing key, and publishes incrementally to the GitHub release `plugins`. Changing `repo` is rejected (delist first, then list again). The host now verifies signatures with the plugin public key `module/plugin/ab_plugin_pubkey.pem` distributed with the online update bundle. Catalog entries gain author, permissions, frontend, source location, and README (up to 16 KB). `ab-plugin pack` no longer packs `web-src/`. Added listing documentation and a PR template
- **Added (plugin market page)**: New “Plugin Market” page (`/market`, entries in the sidebar and phone bottom bar): list on the left, details on the right, with filtering by category and status and search; details show the source (repository and pinned commit), extension points, permissions, and README (a safe Markdown subset, with raw HTML shown as text). Before install and update, you first confirm the source, permissions, and frontend, and updates that add permissions require ticking a confirmation; the install request carries the confirmed version, and installation is refused if the catalog has moved to another version. When the catalog is unreachable, the last cached catalog is shown and nothing can be installed. The “Plugin catalog” section under Settings → Plugins is replaced with an “Open plugin market” link
- **Added (plugin catalog)**: `GET /api/v1/plugins/catalog` gains `update_available` (compared per PEP 440), so no update is prompted when the catalog version is older than the installed one; `POST /api/v1/plugins/{id}/install` gains the optional parameter `version`
- **Fixed (English interface)**: Built-in plugin names, descriptions, and config fields, and the reason a plugin is not loaded, are shown in English in the English interface (the backend now returns the reason codes `not_enabled` / `unsigned_blocked`); the translations of extension points and permissions had never taken effect at runtime, and the interface always showed raw ids
- **Fixed (plugin settings)**: A plugin card that fails to load can be retried, unsaved changes are marked, and disabling or uninstalling a plugin still in use asks for confirmation; the plugin config form gains required and range validation, cleared number fields stay blank (`Optional` fields are saved as null), and the save button works after editing nested rows; plugin pages and mount points show loading state, failure reason, and retry
- **Fixed (downloader and notification settings)**: Downloaders show fields by type, and switching back to a saved type restores the saved configuration instead of clearing credentials; saved and unmodified rows in the notification channel list are tested with the configuration saved in the backend, so masked secrets no longer make the test fail
- **Fixed (mobile)**: The bottom bar can reach plugin pages, one plugin shows only one entry, and navigation items can scroll horizontally; tag inputs add unconfirmed input on blur, and Enter during IME composition no longer adds a tag

# [4.0.0-beta.1] - 2026-10-08

4.0 is a major release built around a plugin refactor (design in `docs/plans/2026-10-08-plugin-architecture-4.0-design.md`). This section is updated as each stage is merged.

- **Added (plugin runtime)**: New plugin SDK `ab_sdk`, including the `Plugin` base class, `@hook` / `@provider` / `@subscribe`, `PluginContext`, and `ab_sdk.testing` for plugin authors to write unit tests; new host runtime `module/plugin`, responsible for manifest parsing, discovery and loading from three sources (built-in / local directory / pip entry point), the extension point registry, hook timeouts and circuit breaking, the event bus, and private per-plugin KV storage (database migration v25). New `plugins` config section and `GET /api/v1/plugins`. Local and pip plugins are unsigned and load only with `plugins.allow_unsigned` enabled
- **Added (plugin extension points)**: Plugins can provide downloaders, notification channels, LLM parsing providers, search sites, and scheduled tasks (`ab_sdk.points`). The built-in qB / aria2 and notification channels go through the same extension registry. The settings page gains a “Plugins” card to view status, enable and disable plugins, and edit configuration through forms generated from the plugin config model; secret fields declared with `secret_field` are always masked in read endpoints. The downloader type and notification channel dropdowns list options provided by plugins. New plugin development docs (Developer Guide → Plugin Development)
- **Added (ingest extension points)**: The RSS download flow exposes four hooks, `torrent.filter` (torrent filtering), `title.parsed` (correct parse results), `torrent.adding` (change save path / category / tags), and `http.request` (add headers such as Cookie for private sites), plus the `metadata_provider` metadata source extension point: the built-in mikan / tmdb are registered as `core`, and plugins can provide new metadata sources according to an RSS subscription's “parser” value, with plugin options listed in the parser dropdown when adding a subscription. Plugin SDK upgraded to 0.3.0, adding `ab_sdk.ingest`. Behavior is unchanged without plugins installed
- **Added (torrent filter)**: New built-in plugin “Torrent filter” (`ingest-filters`), enabled by default. After filling in “Include filter” under Settings → Plugins, only torrents whose names match any expression are downloaded (applies to all subscriptions); leave empty for no filtering
- **Added (events and external interfaces)**: System events (RSS subscription errors, torrent add failures, downloader unavailable, new version, etc.) are published to the plugin event bus after being written to the notification center, and plugins can subscribe with `@subscribe("rss_failure")` and the like; event classes moved into `ab_sdk.events` (the `SystemEvent` base class gains `i18n()` returning the frontend i18n key and parameters). Plugins can provide REST routes (mounted at `/api/v1/plugins/<id>/`, requiring login authentication, appearing and disappearing as the plugin is enabled and disabled), MCP tools (tool name `<plugin id>__<id>`), and MCP resources (`autobangumi://plugins/<plugin id>/<id>`), and can rewrite the title and body of system notifications by event type and channel via the `message_template` hook. `ab_sdk` upgraded to 0.3.0
- **Improved (notification center push)**: The SSE `notification` frame now subscribes to the event bus, pushing immediately when the notification center gets new messages, reads, or deletions (previously the revision number was compared every 3 seconds); the push format is unchanged
- **Fixed (search)**: `GET /api/v1/search/provider` read a site snapshot taken at import time, so newly saved search sites appeared in the list only after a restart; it now reads them live
- **Fixed (MCP)**: Every time an MCP client disconnected the SSE connection, the log showed `AssertionError: Unexpected message http.response.start` (present since 3.x). The cause was that the `/sse` endpoint returned an empty `Response` after the SSE response ended; it is now a raw ASGI endpoint
- **Added (organization pipeline)**: The rename method is now the `rename_strategy` extension point: `pn` / `advance` / `template` are provided by the built-in “Rename” plugin (`rename`), enabled by default, and `none` is provided by the host; `pn` / `advance` output is character-for-character the same as before. Subtitles no longer use the parallel `subtitle_*` methods; the same method generates names by file type. `template` customizes file names with a Jinja2 sandboxed template (the default template is the same as `pn`); it is trial-rendered on save and rejected if invalid; a file that fails to render at runtime keeps its original name and sends a “File not renamed” notification, without falling back to `pn`. File classification (`media_files`) and the version conflict policy (`conflict_policy`) become host Providers. After renaming, `file.renamed` / `torrent.organized` are published to the event bus (`ab_sdk.events`). `ab_sdk` upgraded to 0.4.0
- **Added (hard link)**: New built-in plugin “Hard link to media library” (`hardlink`), disabled by default: after torrent organization finishes, links the main video and subtitles into the media library directory, maps paths per downloader instance (`path_map`), and copies by default across file systems; does not overwrite files it did not create, and replaces its own links after a version upgrade; existing files can be linked on demand via `POST /api/v1/plugins/hardlink/backfill`
- **Added (media library refresh)**: New built-in plugin “Media server refresh” (`media-server-refresh`): after configuring the Jellyfin / Emby / Plex address and API Key, torrents organized within a period are merged and a media library refresh is requested; does nothing when not configured
- **Refactored (organization pipeline)**: `manager/renamer.py` is split into orchestration (`renamer.py`) and the revision replacement transaction (`revision_saga.py`); removed the test-only `Renamer.rename_file` / `_lookup_offsets`, the uncalled `release_replacement_lease`, `match_by_save_path`, `search_by_qb_hash`, and the `season_offset` parameter that was passed through the rename chain but never used
- **Fixed (plugin config)**: When a validator (`field_validator`) of a plugin config model raised an error, the save endpoint returned 500 instead of 422 (the exception object in the error details could not be serialized)
- **Breaking change (config, multiple downloaders)**: Downloaders are now instances in `plugins.instances`, and `plugins.slots.downloader` points to the default instance; the rename method and version conflict policy moved to `plugins.slots.rename_strategy` / `conflict_policy` (plus `media_files`), and plugin-provided implementations can also be chosen through slots. On the first start after upgrading, 3.3's `downloader`, `bangumi_manage.rename_method`, and `bangumi_manage.revision_conflict_policy` are migrated automatically and the original file is backed up as `config.json.v3.bak` (an existing backup is not overwritten; it is saved as `config.json.v3.bak.1`, etc.); if migration fails, the configuration is restored from the backup, startup is refused, and the log names the faulty field. The `AB_DOWNLOADER_*`, `AB_DOWNLOAD_PATH`, `AB_METHOD`, and `AB_REVISION_CONFLICT_POLICY` environment variables still work. Bangumi, movies, RSS subscriptions, and torrents gain a `downloader_id` column (database migration v26): existing torrents belong to `default`, and rules and subscriptions are empty (following the default instance). `ab_sdk` upgraded to 0.5.0: `ConflictRequest` drops `configured`, and the host's conflict policies are now the two Providers `hold` / `replace`
- **Added (multiple downloaders)**: Settings → Downloader settings can add multiple downloader instances (qBittorrent, aria2, or plugin-provided downloaders) and designate a default. Rules and RSS subscriptions can select a downloader, using the default instance when empty; rules newly created from a subscription inherit its selection. Each torrent records which downloader it is on; renaming and deletion happen on that downloader, and after a rule switches to another downloader, existing torrents stay where they are while new torrents are saved to that downloader's download directory (also when the default downloader is switched or a downloader is deleted). Renaming runs one downloader at a time; unreachable downloaders are skipped, with a notification the first time they cannot be reached (`DownloaderUnavailableEvent` gains `instance_id`, deduplicated per instance). The downloader page and torrent list mark which downloader a torrent is on; `GET /api/v1/downloader/torrents` aggregates all instances, the pause / resume / delete / tag endpoints gain `downloader_id`, and `GET /api/v1/downloader/instances` is new
- **Added (plugin development tools)**: `ab_sdk` can be packaged on its own as the `autobangumi-sdk` wheel (`uv build --wheel backend/sdk`), with the `ab-plugin` command line: `new` generates a plugin skeleton and contract tests, `validate` checks the manifest and SDK version range, `pack` packages an installable zip, and `dev` links a plugin directory into `config/plugins/local/` and enables `plugins.dev_mode`. With `dev_mode` on, modifying a local plugin's files reloads that plugin automatically (including ones that failed to load last time). `ab_sdk.testing` gains the `DownloaderContract`, `RenameStrategyContract`, `NotifierContract`, and `SearchSiteContract` contract test suites, which the built-in downloaders, rename methods, notification channels, and default search sites all pass
- **Added (signed plugin catalog)**: The LLM plugin installer is generalized into a general signed-catalog installer: `GET /api/v1/plugins/catalog` lists the plugins in the catalog (GitHub release `plugins`), `POST /api/v1/plugins/{id}/install` verifies signatures (catalog, sha256, ed25519), then installs and enables, and `DELETE /api/v1/plugins/{id}` uninstalls. Installed plugins have source `catalog` and are considered signed. The plugin id `local` is now reserved
- **Breaking change (notification channels)**: Bark no longer reads the old field `token` (use `device_key` instead), and WeCom no longer reads `chat_id` (use `webhook_url` instead). On the first start after upgrading, the old fields are migrated to the new ones automatically, and the original file is backed up as `config.json.v3.bak`
- **Added (plugin docs and examples)**: The plugin development docs are split into overview, core concepts, config forms, events, frontend mount points, command line, signing and distribution, built-in plugins, examples, and one page per extension point (Chinese / English / Japanese). `examples/plugins/` gains `webhook-on-event`, `custom-rss-site`, `template-rename`, `nfo-writer`, and `ntfy-notifier`; CI validates each and runs their tests. New plugin author skill (`skills/autobangumi-plugin/`)
- **Added (release)**: Beta and stable GitHub Releases attach the `autobangumi-sdk` wheel and `autobangumi-plugin-skill-<version>.zip`
- **Fixed (plugin development tools)**: Toolchain directories such as `.venv` and `node_modules` in a plugin directory are no longer treated as native extensions (previously `ab-plugin validate` / `pack` / `dev` and host loading reported “contains native extensions”), and `dev_mode` no longer watches them
- **Fixed (config migration)**: With a Bark or WeCom channel in the config, every start added another `config.json.v3.bak.N` and rewrote the config; only old fields that have a value are migrated now
- **Fixed (online update)**: The online update bundle includes `ab_sdk`, which is replaced together with `module` when a 4.0 image starts; the update bundle requires an image of at least 4.0.0-beta.1, so users with 3.3 installed on the beta channel will not apply 4.x update bundles (lacking `ab_sdk` and new dependencies, they could not start after applying) and need to pull the 4.0 image
- **Fixed (multiple downloaders)**: When deleting a rule together with its files and a downloader is unavailable, the rule and torrent records are kept and you are asked to retry later; previously the rule and torrent records were deleted first, and the torrents on that downloader could no longer be deleted afterwards
- **Fixed (multiple downloaders)**: The association between aria2 tasks and bangumi is separated by downloader instance, so two aria2 instances assigning the same gid no longer overwrite each other, and the same torrent can be added to both instances; the plugin downloader factory parameter `DownloaderConnection` gains `instance_id`
- **Fixed (rollback to 3.3)**: 4.x now writes the running version to `config/version_v4.info`, and `config/version.info` keeps the last 3.x record. Previously 3.3, reading `4.0.0` and comparing only the minor, would treat it as 3.0 data, run the 3.0→3.1 migration, and rebuild the database. On the first 4.x start with 3.x data, the database is also backed up as `data/data.db.v3.bak`, to be restored together with `config.json.v3.bak` when rolling back
- **Added (plugin catalog UI)**: Settings → Plugins gains a “Plugin catalog”: browse the plugins in the signed catalog and install or update them; plugins installed from the catalog can be uninstalled on their cards (built-in, local, pip, and LLM provider plugins offer no uninstall). Plugin cards are marked signed or unsigned. When the catalog is unreachable, the reason is shown within the section, with no global popup
- **Fixed (plugin settings)**: The source of plugins installed via the signed catalog showed as the untranslated `config.plugins_set.source_catalog` on their cards
- **Fixed (plugin install)**: `DELETE /api/v1/plugins/{id}` can no longer uninstall LLM provider plugins; after installing a general plugin, listing LLM plugins no longer repeatedly prints the `Skipping broken plugin` warning
- **Fixed (plugin install)**: Uninstalling an LLM provider plugin now also validates the plugin id and deletes only directories installed by the LLM installer: `..`, `local`, and general plugins installed from the catalog are rejected; uninstalling an id that is not installed now returns “Plugin not installed” (400), whereas it previously returned success. The default `min_ab_version` in `build_plugin_catalog.py` is now `4.0.0-beta.1`; the previous `4.0.0` would have made beta builds refuse to install plugins from the catalog
- **Fixed (plugin runtime)**: When a manifest is not UTF-8 or a pip plugin fails to import, that plugin shows as failed to load instead of aborting discovery of all plugins; `teardown` is called to release held resources after `setup()` raises or times out; an event subscriber's circuit breaker count resets on a single success, and only consecutive failures trip it; disabling a plugin that failed to load shows it as “Disabled”, and re-enabling it tries to load again; after a plugin reload, the old instance's circuit breaker no longer disables the new instance
- **Fixed (setup wizard)**: Bark / WeCom credentials entered in the wizard are written to the `device_key` / `webhook_url` that the channels actually read; previously neither the test notification nor the saved channel received the credentials
- **Fixed (upgrade path)**: The first start also checks for 2.x `data/data.json`; a 3.0 database without `version.info` is recognized and you are required to upgrade to 3.1.x first; the message for refused startup states that `config.json.v3.bak` must be restored to `config.json` before starting the old version. When config migration fails, the backup is moved back to the original file, so repeated restarts no longer pile up `config.json.v3.bak.N`
- **Fixed (multiple downloaders)**: When changing a rule's save path and a downloader is unavailable, no torrent is moved and the rule is not changed, and you are asked to retry later; previously torrents on available instances were moved while the rule path was not updated. Bulk pause / resume / delete on the downloader page run per instance and aggregate failures, and when the same hash is on two instances only the selected one is operated on; with only a plugin downloader configured, the downloader page no longer shows as not configured
- **Fixed (organization)**: When a plugin-provided version conflict policy or file classification errors, it falls back to the host implementation and counts toward the circuit breaker instead of aborting the whole renaming; `torrent.organized` is not published when the rename method's plugin is not loaded and it is treated as `none`; already renamed torrents re-emit `torrent.organized` once after each start, so torrents that missed the event before are no longer left out of hard linking or media library refresh (with hard link enabled, after a restart the organized torrents still in the downloader are linked once)
- **Fixed (hard link)**: Hard link files that the user deleted from the media library are no longer recreated (`backfill` still restores them); media library refresh runs again after hard link has put files in place, and organize events arriving while a refresh request is in progress are no longer lost
- **Fixed (plugin config)**: When a secret field's marker was written on the outer `Optional` / nested model reference or on a `list` / `dict` container, the read endpoint previously returned plaintext; it is now masked; `/config/get` masks custom fields of plugin notification channels and restores them per channel on save
- **Fixed (plugin settings)**: After toggling “Allow unsigned plugins” on a plugin card, clicking global save no longer reverts it to the old value; saving or enabling/disabling a plugin no longer clears unsaved input in other cards; integer enum dropdowns are saved as numbers rather than strings
- **Breaking change (upgrade path)**: Only upgrading from 3.3.x is supported. If data from an earlier version is detected (`config/version.info` below 3.3, or a leftover 2.x `data/data.json`), startup is refused with a prompt to upgrade to the latest 3.3.x and start it once to complete migration
- **Breaking change (API)**: Removed the 3.2-compatible GET control endpoints (`/api/v1/restart`, `/start`, `/stop`, `/shutdown`) and `GET /api/v1/auth/refresh_token`; use POST instead
- **Breaking change (config)**: Removed the old `experimental_openai` config section and the old single-provider notification fields (`type` / `token` / `chat_id`), which 3.3 already migrated to `llm` and `notification.providers`; removed the deprecated `normal` rename method, and existing configs are automatically changed to `none`, which has the same meaning
- **Cleanup**: Removed the 3.0→3.1 and 3.1→3.2 cross-version migrations, the old JWT and in-memory session implementations, and about 70 uncalled functions, methods, and models; CI adds vulture dead-code checking
- **Fixed (version record)**: `version.info` previously compared only the minor version, so major upgrades (such as 3.3 → 4.0) were not recorded; the full semantic version is now compared

# [3.3.7] - 2026-10-24

3.3.7 changes only the in-app update, in preparation for the 4.0 stable release.

- **Changed (in-app update)**: “Software update” offers only versions with the same major version as the current image (3.x), on both the stable and beta channels. The 4.0 update bundle requires a 4.0 image and cannot be applied on a 3.3 image; to upgrade to 4.0, change the image tag. For the steps, see [Upgrade from 3.3 to 4.0](https://www.autobangumi.org/deploy/upgrade-4.0)

# [3.3.6] - 2026-09-19

3.3.6 is a bug-fix release that fixes RSS matching, network, parsing, and deployment problems reported after the 3.3.5 release.

- **Fixed (#1103/#1114, RSS matching)**: The `title_raw` reassembled by the parser (with episode numbers in the middle of titles removed and ` / `-separated aliases joined) was not a substring of the torrent name, so new episodes failed to match and were filed as orphan torrents; exact equality with the title reassembled from the torrent itself now also counts as a match, with no migration needed for existing data
- **Fixed (#1105, subscriptions)**: When a search RSS returned resources from several seasons, the whole-subscription download on subscribe/collect downloaded and renamed other seasons' torrents as the current season, overwriting each other; they are now filtered by season/type, consistent with the matching rules of RSS refresh
- **Fixed (#1104, network)**: Under an HTTP proxy, when CONNECT succeeded but the TLS handshake failed, httpcore leaked tunnel connections and the exhausted pool kept raising `PoolTimeout` until restart; on `PoolTimeout` a new connection pool is now used for subsequent requests without interrupting in-flight ones
- **Fixed (#1108, parser)**: Unicode Roman numerals (such as `Ⅱ`) are recognized as seasons and full-width dashes wrapping Chinese titles are removed, so `Clevatess Ⅱ－魔獸之王與虛假的勇者傳承－` parses as season 2 and can be matched on TMDB
- **Fixed (#1106, Docker)**: The health check now reads the configured WebUI port and probes the IPv4 and IPv6 loopback addresses in turn, so the container is no longer marked unhealthy because `localhost` resolves to `::1` or the port was changed
- **Fixed (#1117, logs)**: A RSS/rename interval configured as 0 made the background loop spin and flood the log; the minimum interval is now 1 second; the docker-compose and `docker run` examples in the deployment docs add a container log size limit (10 MB × 3)

# [3.3.5] - 2026-07-26

3.3.5 is a bug-fix release with five fixes related to subscriptions, notifications, and configuration.

- **Fixed (#1095, RSS)**: When resubscribing to the same RSS after deleting a bangumi, the subscription disabled by the orphan deactivation mechanism is automatically re-enabled, so the bangumi no longer silently stops updating
- **Fixed (#1094, notifications)**: Telegram posters are now sent by source URL by default (the Telegram server fetches the image), falling back to local upload and then to a text-only message on failure; download-complete notifications are no longer lost entirely because the poster failed to send, and server rejections (4xx/5xx) and connection failures are logged separately with the response content
- **Fixed (#1092, parser)**: The classic engine is aligned with the Preview admission policy and accepts one-off resources that groups did not mark as special/movie and that have no episode number but carry release evidence (group name/resolution/source), handling them as collected episodes; weak text-only titles are still rejected
- **Fixed (database)**: “Reset all rules” first clears the foreign key references of torrent records and aria2 mappings before deleting bangumi, instead of rolling back entirely with `FOREIGN KEY constraint failed`; this also resolves bangumi completion skipping existing episodes because of dedup records left by failed resets
- **Fixed (config)**: Unset passwords/secrets no longer show as a `********` phantom mask in the interface; the mask sentinels literally written into the config during the 3.2.3/3.2.4 window (which masked without restoring, causing proxy/downloader authentication failures) are cleaned automatically, with a warning prompting you to re-enter them

# [3.3.4] - 2026-07-13

The 3.3.4 stable release rolls up beta.1–beta.2. The classic parser remains the default; both the generic Parser Preview and automatic revision replacement must be enabled manually.

- **Added (#1074, authentication)**: Introduced persistent multi-user sessions, first-run administrator initialization, user management, and hashed tokens isolated by `api` / `mcp` scope whose plaintext is shown only once; password changes, disabling a user, and logout revoke the related sessions, and browser refresh only renews the HttpOnly Cookie
- **Added (Parser Preview)**: Parser settings can switch between the stable classic parser and the generic Parser Preview; Preview supports episodes, OVA/specials, movies, ranges, and mixed batches, and the two modes never automatically fall back to each other
- **Fixed (#1078)**: When a higher revision conflicts with an existing file, the default `hold` records and notifies the conflict; the optional `replace` replaces the old version through a recoverable three-stage qBittorrent/aria2 flow after strictly matching bangumi, media type, season/episode, group, and resolution. The first version of automatic replacement handles only tasks where both sides are single files
- **Fixed (#1077)**: The calendar no longer shows archived bangumi
- **Fixed (#1072/#1075, parsing)**: Revision episode numbers such as `06v2` no longer falsely trigger offset review; TMDB TV and movie queries follow the configured language; a valid `Movie` and Chinese/Japanese/Korean movie words in movie titles are no longer removed by mistake
- **CI/release**: Added isolated runtime, Chromium/WebKit, and real qBittorrent E2E lanes; release classification depends only on event/ref/tag, and stable tags must be on `main`

# [3.3.4-beta.2] - 2026-07-13

- **Fixed (#1078)**: When a higher revision of the same bangumi, media type, season/episode, group, and resolution appears, files are no longer repeatedly renamed because the target file already exists; the default `hold` keeps both and records the conflict, and the optional `replace` safely replaces the old version
- **Added (revision replacement)**: qBittorrent and aria2 use a recoverable “stage old version → promote new version → clean up old version” flow; it can continue or roll back after abnormal restarts, target conflicts, and vanished download tasks, and the first version automatically handles only tasks where both sides are single files
- **Added (management and notifications)**: The settings page adds a global revision conflict policy, plus a new conflict query/retry API and notification center events
- **Security**: Multi-file batches, incomplete identity information, non-strict upgrades, or multiple downloader owners for the same path always stay on `hold`, and old tasks or files are never deleted automatically
- **Tests**: Cover V1/V2 strict identity matching, concurrent claims, breakpoint recovery, batch protection, qBittorrent/aria2 conflicts, and database migration

# [3.3.4-beta.1] - 2026-07-10

- **Added (#1074, authentication)**: Introduced multi-user session authentication — the first install creates an administrator, with user management, separate browser sessions, and hashed tokens isolated by `api` / `mcp` scope whose plaintext is shown only once; password changes, disabling a user, and logout all reliably revoke existing sessions
- **Fixed (authentication security)**: The refresh endpoint only renews the HttpOnly Cookie and no longer exposes tokens in the response body or browser storage; one-time API Tokens are cleared immediately on dialog close, component unmount, and delayed-response races, and mobile gains a 44px accessible close button
- **Fixed (#1075)**: TMDB TV and movie search strictly use the language in the parser settings; after switching language or trimming input whitespace, the query is redone with the corresponding locale without reusing a wrong cache
- **Fixed (#1072)**: Revision episode numbers such as `06v2` and CRC suffixes are no longer misjudged as season/episode offset anomalies; genuinely out-of-range episode numbers still go to offset review
- **Fixed (parser)**: Valid words such as `Movie` in movie titles are no longer duplicated or removed by mistake; only the real release type marker at the end is removed
- **Fixed (#1065, release)**: Release trigger classification is now determined entirely by event/ref/tag, so PR titles no longer affect versions; stable tags must still be on `main`, and beta tags can be released safely on dev/test branches
- **Tests/CI**: Added fully isolated runtime, Chromium, WebKit, and real qBittorrent E2E lanes, covering authentication, persistence across restarts, Windows paths, TMDB language, offset review, mobile rule editing, local player settings, and the full RSS download → verify → rename → delete chain

# [3.3.3] - 2026-07-09

- **Added**: AniBT as a built-in search source, using `https://anibt.net/rss/magnets.xml?q=%s` by default with TMDB parsing; loading an old config file adds the new built-in search sources automatically while keeping the user's custom URL / parser for existing sources
- **Fixed** (#1067): The search result preview refetches titles in the TMDB language from “parser settings”, no longer falling back to Chinese/English titles when set to Japanese or other languages; poster completion reuses the same TMDB preview request and is cached per language
- **Fixed** (#1068): When deleting/disabling a bangumi with `file=true`, the `save_path` of matching qBittorrent torrents is normalized for path separators, so torrent files are deleted correctly when Windows qB returns backslash paths
- **Fixed** (#1069, WebUI): The mobile edit rule dialog is now a full-screen bottom panel, and the soft keyboard compensation that pushed the whole panel up is disabled, so the title input is no longer pushed out of the editable area by the floating bar/soft keyboard
- **Fixed** (CI): Stable releases accept only semantic version tags on `main`, and dev branches allow only alpha/beta prerelease tags, so merging a PR no longer accidentally triggers a stable release

# [3.3.2] - 2026-07-07

- **Fixed**: When qBittorrent ≤5.1 answers a .torrent file upload with a generic `200 "Fails."`, the infohash is computed from the file bytes and qB is asked whether it already exists — an existing one is classified as a duplicate and marked downloaded, instead of retrying and erroring forever on every RSS refresh (the "Fails." … "no matching torrent found" loop, common when orphan records are cleared but the torrent is still in qB)
- **Fixed** (WebUI): The old search stream was not closed on a repeated search — results were appended again (duplicate entries/tags) and the old stream reconnected forever, so the spinner kept spinning with an empty input; the old stream is now closed before a new search, appended results are deduplicated by subscription link, and clearing the input stops the search

# [3.3.1] - 2026-07-07

- **Fixed**: Torrents added by search/subscribe/collect were not linked to a bangumi and were recorded as orphans, so orphan records could not be turned off via `track_orphans`; resubscribing now correctly resolves the existing rule (without overwriting the user's tuned offset/filter), and resubscribing to a disabled rule re-enables it automatically; a failed collection no longer leaves a phantom subscription rule
- **Fixed** (#721): Windows/qB reserved characters in titles (`< > : " / \ | ? *`) split the save path into multiple directories or dropped characters — save paths are sanitized when generated (new subscriptions only; existing seeding libraries are untouched)
- **Fixed** (#667/#704): Half episodes such as recap episodes (12.5) are no longer rounded to episode 12 and overwriting the original file; renaming keeps the decimal (`S01E12.5`), and notifications keep it too
- **Added** (#904): ServerChan³ push support — sendkeys starting with `sctp` automatically use the `push.ft07.com` endpoint
- **Added** (#147): Renamed torrents are tagged `ab:renamed` in the downloader so external scripts (filebot / hlink, etc.) can filter processed tasks
- **Added** (#975 / #1042): The TMDB API Key can be configured (empty falls back to the built-in shared key); the settings page adds a “Network settings” panel (TMDB / Bangumi API addresses and Key)

# [3.3.0] - 2026-07-07

3.3.0 stable release. Main changes (relative to 3.2.x; item-by-item details in the beta.1–beta.8 entries below):

- **Fully async architecture**: The database layer moved entirely to `sqlite+aiosqlite` (WAL), and repositories/services/periodic tasks are all async; the composition root `AppContext` owns the lifecycles
- **Downloaders**: aria2 becomes a first-class citizen (capability protocol + facade degradation); compatible with all qBittorrent versions 4.x–5.2
- **WebUI**: The Soft Ink component system was rebuilt entirely (22 common components); torrent management page (orphans/by bangumi); PT site (NexusPHP) search source preset; Passkey login and auto-popup
- **LLM**: Provider plugin framework (built-in/preset/subscription/downloadable groups), signature-verified plugin install pipeline; plugins (GitHub Copilot / ChatGPT Codex) released with the `llm-plugins` release
- **Update system**: ed25519-verified online update and rollback
- **Security**: Destructive GET endpoints changed to POST (CSRF), path traversal fixes, JWT/Passkey hardening
- Movie/special support, per-episode offset suggestions, notification center, and more

### New since beta.8

- **Fixed** (#1052): Batch torrent file fetching is throttled, with exponential backoff on HTTP 429
- **Fixed** (#1053): Deleting a bangumi cleans up its derived per-bangumi RSS subscription; subscribing from a search site correctly maps the parser for that site
- **Added**: `track_orphans` setting — when off, unmatched torrents (orphan records) are no longer recorded, so rules added later can immediately pick up old episodes still in the feed

# [3.3.0-beta.8] - 2026-07-07

Full qBittorrent 5.x compatibility + torrent management page + PT site search sources; logs no longer come and go.

## Backend

### Fixed

- **Full qBittorrent 5.x WebAPI compatibility** (verified endpoint by endpoint against the source of each qB release tag):
  - `torrents/add` in qB 5.2 returns JSON counts (200/202) instead of "Ok.", so every successful submission was previously recorded as a failure and retried forever (the `rejected torrent add: HTTP 200 …success_count:1` and repeated 409 in beta.7 user logs); 200/202/JSON/409 are now recognized correctly, partial success and pending (async URL fetch) are both treated as success, 409 is treated as a duplicate for file uploads and confirmed by hash for magnet links, and it raises for a later retry when it cannot be confirmed
  - qB 5.0 renamed `torrents/pause|resume` to `stop|start` with no aliases: previously pause/resume was a silent no-op on all 5.x; the new name is now tried first, falling back to the old name on 404 and remembering it
  - `torrents/info?filter=paused` is silently treated as All on 5.x (MCP `list_downloads` would return every torrent): paused/stopped are now filtered locally by state
  - qB 5.2 returns 204 for all empty response bodies: `torrents/delete` falsely reported failure and `torrents/renameFile` was misjudged as failed, causing renaming to retry every cycle; both now judge by 2xx
  - `torrents/add` sends both the `paused` and `stopped` parameters (renamed in 5.0; each side ignores the unknown parameter)
- **Logs coming and going**: The whole log was deleted on startup (container restart/online update); it is now rotated into `log.txt.1-3` backups; after rotation the UI read only `log.txt`, so history vanished instantly; the tail of the backups is now stitched in within budget; a rotation race can no longer crash the SSE stream; clearing logs also deletes backups; total cap about 8 MB
- **Orphan torrents kept accumulating with no way to clean them** (#818 / #885 / #1010, the 3.3 port of #1020): Added query/delete endpoints for orphan torrents and per-bangumi torrents

### Changed

- **Docker image slimmed from 208 MB → 160 MB (pull size −24%)**: Bytecode is no longer precompiled (it cannot be persisted under a root-owned venv anyway); removed the unused `mcp[cli]` extra (typer/rich and others, about 14 MB)

## Frontend

### Added

- **Torrent management page**: The bangumi grid adds an “Unmatched torrents” card (count badge); the orphan torrent and per-bangumi torrent lists support multi-select, bulk delete, and one-click clear (Promise confirmation dialog); the rule edit dialog adds a “View torrents” entry
- **PT site (NexusPHP) search source preset**: The add search source dialog adds a PT site mode; fill in the site address + Passkey + (optional) category ID to generate a `torrentrss.php` search template (categories use per-category switches in the `cat<ID>=1` form, digits-only validation, Passkey masked in the preview); note that new native NexusPHP versions have disabled the search parameter, so first confirm on the site that RSS search works
- **Passkey auto-popup**: After a Passkey has been used successfully in this browser, opening the login page pops up authentication automatically; cancelling disables auto-popup for this browser (remembered again after the next successful Passkey login), and it does not pop up on the one redirect after an explicit logout, so a reflexive fingerprint confirmation does not log the user back in

### Fixed

- **Pressing Enter in the login password field did not log in**: The login button is now the form's submit button (previously type=button, and browsers do not submit implicitly for a two-input form without a submit button)
- The download page torrent status supports qB 5.0+ `stoppedDL/stoppedUP` naming (previously the raw status string was shown)

# [3.3.0-beta.7] - 2026-07-06

Fixed all 10 defects confirmed by the pre-release ship-readiness review (multi-agent review + adversarial verification); this is the final round of fixes before the 3.3.0 stable release.

## Backend

### Fixed

- **Saving settings could silently corrupt notification channel secrets**: Masked secrets (`********`) were backfilled by index, so after deleting/reordering list items the survivors took the deleted item's secret and the original value was lost permanently. Backfill now matches by identity (same index, same identity → unique identity across the list → by index as a fallback when length is unchanged); when the source cannot be located uniquely, 400 is returned asking to re-enter the secret, never guessing
- **Self-hosted Inter font 404 in production builds**: `/fonts` was not mounted as a static directory, so font requests were answered with index.html by the SPA fallback route and the whole site silently fell back to system fonts (development mode serves `public/` directly through Vite, so it was not exposed before)
- **Crash loop after online update under a restrictive UMASK (such as 077)**: Files unpacked/copied by boot_overlay as root were 600/700 root:root, so the app running as ab could not read `/app/module`. Every tree written (module / dist / .venv, including the EXDEV recovery path) is now handed back to the app user, so readability is independent of UMASK
- **Non-atomic EXDEV in-place replacement**: A mid-way failure (disk full/IO error) left a partial module tree that was "emptied but not refilled", and startup entered an inevitable ImportError crash loop. The old tree is now snapshotted to `.ab_bak` first, and on failure the old tree is restored before abandoning this overlay
- **Rollback without a retained backup bundle lost bundle.zip in the swap**: On the next start boot_overlay judged it legacy/unsigned and cleared the whole overlay, actually landing on the image version while reporting "rolled back to the previous version". This scenario now takes the "fall back to image version" path and reports it truthfully, also clearing the unverifiable orphan backup tree
- **Wrong qBittorrent credentials could still accumulate and trigger a WebUI IP ban**: "No retry" applied only within a single auth, so every periodic tick still sent one failed login, and qB banned the IP after about 5. Rejected credentials are now latched process-wide (unlocked for retry after settings are saved); auth is single-flight, with concurrent waiters sharing the failure result and no extra POSTs
- **Lifecycle race on downloader setting changes**: A client that is logging in (not yet reference-counted) is no longer logged out mid-way by a concurrent setting change; two consecutive setting changes no longer push out the first retired client and leak the connection pool; cancellation during `__aenter__` no longer leaks a reference count
- **entrypoint ownership migration marker written before chown**: A large poster cache migration interrupted midway (container stop/crash/NAS error) was recorded as "done", was skipped on every later start, and never healed. The marker is now written only after `chown -R` exits successfully
- **aria2 download list showed undefined / NaNhNaNm in the WebUI**: The `torrents_info` payload lacked fields that the download page consumes unconditionally. It now includes `num_seeds`/`num_leechs` (numSeeders/connections), `eta` (qB's 8640000 = unknown convention), and `added_on` (the time the gid mapping was stored, used for sorting), and maps aria2 statuses to qB's status vocabulary (active→downloading/uploading, etc.)

### Changed

- Program control endpoints (`/restart` `/start` `/stop` `/shutdown`) regain GET aliases (marked deprecated, planned for removal in the next major version): these endpoints were GET in 3.2 and earlier, and external automation (cron / Home Assistant, etc.) should not silently break with 405 after upgrading

# [3.3.0-beta.6] - 2026-07-06

## Frontend

### Changed

- **Soft Ink component system refactor**: The WebUI's common component layer is redesigned as the "Soft Ink" language — near-monochrome ink text + soft filled controls, with semantic colors appearing only as small square markers and no longer carrying text (removing templated styles such as pastel pill tags, tinted warning boxes, and floating-slider segmented controls)
- Added 22 common components (`ab-button`/`ab-icon-button`/`ab-menu`/`ab-split-button`/`ab-modal`/`useConfirm()`/`ab-field`/`ab-input`/`ab-select`/`ab-switch`/`ab-segmented`/`ab-tag` v2/`ab-status` v2/`ab-badge`/`ab-progress`/`ab-alert`/`ab-empty`/`ab-skeleton`/`ab-list`/`ab-toolbar`/`ab-tooltip`, etc.), all with vitest tests and Storybook stories; pages are fully migrated and no longer use raw `NButton`/`<button>`/`NPopconfirm` directly
- Dialogs are unified into the adaptive `ab-modal` (centered dialog on desktop / bottom drawer on mobile, focus trap + aria semantics + unified footer action area); destructive actions all go through a Promise-style confirmation dialog
- Status lights return to the "thin ring + inner bead" form and are extended to four states (running/stopped/paused/degraded)

### Fixed

- Button hit areas on touch screens are uniformly guaranteed at 44px; keyboard focus rings, screen reader labels (close/remove), and other accessibility issues were fixed in bulk
- Password inputs in downloader/proxy settings restore `autocomplete=off` to avoid the browser mistakenly filling in the login password
- Hard-coded colors such as dialog overlays and notification badges in the dark theme now use theme tokens

### Removed

- Removed obsolete components: `ab-popup`, `ab-adaptive-modal`, `ab-label`, `ab-data-list`, `ab-add`, `ab-button-multi`, `ab-image`, `ab-rule`, `ab-swipe-container`, and the `ab-input` UnoCSS shortcut classes

# [3.3.0-beta.5] - 2026-07-05

## Backend

### Fixed

- Fixed online update “reporting success but staying on the old version” under overlayfs/bind mount layouts: `boot_overlay` used `os.rename` to swap `/app/module` for the new code, but `/app/module` comes from the image's overlayfs lower layer, and some overlay/kernel combinations refuse to rename a lower-layer directory across a mount boundary and raise `EXDEV` (Errno 18), so swapping the code failed on every restart. On EXDEV it now falls back to “replacing the directory contents in place” (triggering overlayfs copy-up file by file), independent of the mount/overlay topology; the `dist` tree is fixed the same way. **Note that `boot_overlay.py` is not replaced by online updates; this fix takes effect for later updates only after pulling a new image**

## Frontend

### Changed

- The “Software update” card moved from the log page to the settings page (as the last item of the settings section navigation); the log page keeps the contact (About) card

# [3.3.0-beta.4] - 2026-07-05

## Backend

### Added

- `GET /api/v1/update/check` gains a `force` parameter: when the user clicks “Check for updates” explicitly, the 15-minute result cache is bypassed and results are refetched; the automatic check on entering the settings page still uses the cache to avoid frequent GitHub API requests

### Changed

- Container startup optimization: LLM SDKs (anthropic / openai / google-genai) changed from import at module load to on-demand import (loaded only when a provider is actually constructed), moving about 0.7s out of the startup path — no longer paid for nothing when LLM is off by default; measured `parser.analyser` package import 782ms → 203ms
- The entrypoint's recursive `chown /app/data /app/config` now runs on demand: it traverses only on first start, a PUID/PGID change, or when volume root ownership does not match (recorded by a marker), avoiding the O(file count) cost of a large poster cache on every start on a NAS

## Frontend

### Fixed

- Fixed occasionally getting stuck without redirecting after a successful login (affecting all three of username/password and passkey methods): passkey login never navigated after success (missing `router.replace`); `useAuth.login` did not return a promise, so the login page could not await the redirect; the route guard `await`ed the setup status check during navigation, which blocked later login redirects after the first check failed — the check is now skipped when already logged in
- An expired session (401) now redirects back to the login page instead of staying on a dead page showing stale data (including 401s from background silent polling); token refresh on startup is now silent, so expiry no longer flashes an error on the first screen

### Changed

- “Check for updates” gives active feedback: a notice each for already up to date / new version found, and shows “Last checked time” (refreshed on every click); when the check fails, the backend's specific reason (rate limit/no matching Release) is shown instead of a generic message

# [3.3.0-beta.3] - 2026-07-04

## Backend

### Added

- LLM model list endpoint `POST /api/v1/config/llm/models`: fetches the available models online for the selected provider (OpenAI-compatible endpoint / Anthropic / Gemini) for the frontend dropdown; falls back to the saved key when the form key is masked; returns 400 without a key and 502 when the provider errors (details go only to the log, not echoed)
- The setup wizard's downloader connection test supports aria2: it checks reachability and the RPC secret through JSON-RPC `aria2.getVersion` (previously it only probed the qBittorrent login endpoint, so choosing aria2 always reported a false failure)

### Changed

- Log deduplication: fixed the queue log handler using Python's default formatting, which repeated the `INFO::module.x:` prefix on every line (now explicitly `module name: message`); removed 245 hand-written `[Tag]` prefixes in the source (the module name is already in the line); removed completion lines for offset scan/calendar refresh that were logged again by the caller; `Config loaded` demoted to DEBUG (it flooded the log on every save/restart)
- LLM default model `gpt-4o-mini` → `gpt-5-mini` (the old model was retired); saved configurations are unaffected

## Frontend

### Added

- The settings page and setup wizard support the aria2 downloader (type selection + RPC secret hint)
- Edit rule “Advanced settings” adds content type (episode/movie/special), preferred subtitle group, and preferred resolution — existing backend capabilities from migrations v10/v12 had no entry point before; movies/specials are marked in the rule info tags
- LLM panel: the model input is now a searchable, free-text dropdown that fetches the model list from the provider API when opened and refetches after switching provider/key/address; adds timeout/cache/concurrency/circuit breaker tuning options (in a collapsed section)
- The update card adds an “Auto check” switch; changes to channel and auto check persist immediately (written directly back to the config without a restart)

### Changed

- Config page redesign: left section navigation (search + unsaved marker), single-column sections replacing the old 4:7 two-column layout; the bottom save bar shows “N unsaved changes · section names”, names the consequence of “Save and restart”, asks for confirmation on both save and discard, and blocks leaving when there are unsaved changes
- Log page redesign: error/warning health summary at the top + “Jump to first”; a unified toolbar (level chips with live counts + text search + action buttons); row text in neutral color, colored only by severity (fixing the failing 3.53:1 contrast in dark mode); module name split into its own column; `overflow-wrap: anywhere` fixes long strings breaking apart; contact info collapsed into a compact About card
- Accessibility: config items render real `<label for>`, switches/dropdowns gain `aria-label`; log level chips have `aria-pressed`; mobile touch targets raised to 44px

### Fixed

- Unified confirmation dialogs: search source and Passkey deletion changed from native `confirm()` to NPopconfirm
- Downloader/proxy password inputs changed from plaintext to password fields; fixed placeholders and copy (the `port` placeholder on the interval field, qBittorrent default port 8080, casing of player type/url labels, the `admindmin` placeholder typo)

# [3.3.0-beta.2] - 2026-07-03

## Backend

### Added

- In-app online auto update: downloads `update-bundle-<version>.zip` from the project's GitHub Release (verifying sha256 and ed25519 signature; unsigned Releases are rejected), lays the module source tree + frontend dist as an overlay onto the persistent volume `config/updates/`, which survives container rebuilds; at startup the entrypoint's `boot_overlay.py` re-verifies the signature, compares “image baseline vs overlay” versions, and uses the newer (dependencies are installed during apply as non-root via `uv sync` against uv.lock); the database is snapshotted automatically before applying, and rollback can restore it; added authenticated endpoints `GET /api/v1/update/check`, `POST /api/v1/update/apply`, and `POST /api/v1/update/rollback`, with progress pushed over the existing SSE (`/api/v1/events/stream`); added the `update` config section (`channel` stable/beta, `auto_check`). **The container must run with `restart: unless-stopped`** — after an update the process exits by itself and Docker restarts it to apply the overlay
- The LLM parser supports multiple providers (OpenAI-compatible endpoints/Anthropic Claude/Google Gemini): the `experimental_openai` config migrates automatically to the new `llm` section (migrated users default to `mode=primary`, keeping the original LLM-first behavior); added the `mode` parsing mode switch — `fallback` (default, regex first, LLM only as fallback) and `primary` (LLM first, regex fallback on failure, never losing titles); the openai provider works with any OpenAI-format endpoint such as DeepSeek/Ollama/LM Studio/OpenRouter via `base_url`

### Fixed

- Fixed qBittorrent rename verification reporting success before seeing the new file name (the retry loop was broken, causing false-positive success notifications, #754 #749)
- Architecture review fixes: downloader failure results are no longer mismarked as “downloaded” (qB/aria2 both return AddResult); aria2 persists paths after renaming and migrates magnet followedBy gids; lifecycle state transitions are locked; background tasks start correctly after the setup wizard completes; LLM calls gain timeout/cache/concurrency limit/circuit breaker and go through the application proxy

## Frontend

### Added

- The log page adds a “Software update” card: current/latest version and update badge, rendered Release notes, stable/beta channel switching, check and one-click update (with confirmation dialog), a live progress bar over SSE, and a rollback entry when a backup exists; includes the `restart: unless-stopped` requirement and “restarting/manual restart needed” status hints
- Edit rule adds a “Broadcast weekday” selector: the calendar broadcast day can also be set on mobile and by keyboard (previously only desktop drag and drop)

### Changed

- The OpenAI panel on the settings page is replaced with an LLM parser panel: choose the provider (openai/anthropic/gemini) and parsing mode, with `base_url` shown only for the openai provider
- Self-hosted Inter font, removing the render-blocking Google Fonts link (the first screen in mainland China networks is no longer held back by fonts.googleapis.com); lazy-loaded home page posters; the log page renders only the latest 1000 lines
- Mobile experience: the bottom navigation is really fixed at the bottom of the screen (it actually rendered at the top of the content before); touch targets such as top bar buttons, search chips, dialog close, offset input, and the setup wizard raised to 44px; RSS feed errors are shown inline in the card (previously a hover tooltip)
- Accessibility: search results and filter options are keyboard operable with focus styles, Esc closes add/edit dialogs, the space bar activates cards, logout is a real button, and the search dialog gains a visible close button
- Setup wizard: the downloader connection test no longer has to pass to continue (you can skip it and adjust later on the settings page), testing also works with an empty password, a too-short username has an inline hint, and wizard progress is kept across page refreshes (sessionStorage)
- Added light/dark theme warning color tokens replacing hard-coded colors in components; replaced the custom switches/native dropdowns in add RSS and notification settings with naive-ui controls

### Fixed

- Fixed the button semantics trap in the delete rule confirmation: previously “No” also deleted the rule (only keeping local files) and there was no real cancel button; it now has clear explanatory text + an “also delete downloaded files” checkbox + cancel/delete buttons
- Added confirmation dialogs to RSS subscription bulk delete, downloader torrent delete, clear log, and notification service delete
- Failures in background polling (status/log/downloader/Passkey list) no longer trigger global error toasts; a failed downloader poll keeps the previous data instead of clearing to “no torrents”; a failed first load of the home page shows an error and retry instead of the onboarding guide; search connection failure is distinguished from “no results”; a failed setup wizard submission shows the backend's specific reason
- After bulk actions on the mobile RSS list, checkboxes no longer get out of sync with the actual selection

# [3.3.0-beta.1] - 2026-07-03

## Backend

### Added

- The aria2 downloader is promoted to a first-class download backend: real torrent add/query/rename/move/delete support (no longer a stub returning placeholder results), and a new `aria2_gid` table persisting the `ab:<bangumi_id>` tag association so `Renamer` can reuse the existing tag-based offset lookup (migration v11)
- Recognition and organization of non-episodic works such as movies/OVA/SP: the parser recognizes keywords such as 剧场版/劇場版/电影版/Movie and OVA/OAD/SP/Special, and a new `episode_type` field is added (migration v12); movies are organized into a flat “title (year)” directory (no nested Season subdirectory), and specials go into season 0; the TMDB parser falls back to `search/movie` when `search/tv` finds no match
- Added per-bangumi preferred subtitle group/resolution settings (`preferred_group`/`preferred_resolution`, migration v10): during RSS refresh, comparisons within the same batch or against downloaded torrents skip clearly worse duplicate releases; bangumi without preferences behave as before
- Added the SSE push endpoint `GET /api/v1/events/stream` (authenticated), pushing status/downloader/log events at the previous polling cadence

### Fixed

- Fixed a pre-existing off-by-one defect in the season guard of `gen_save_path`: a valid `season=0` (specials) was previously misjudged, reverted to the original value, and printed a spurious warning
- Tightened the season guard of `gen_save_path`: regular episodes fall back to the original season number when a negative `season_offset` would take the season to 0 (Season 0 is treated as specials by Plex/Jellyfin), and only the `special` type may legitimately land in season 0
- Reverted the change where `gen_path` prefixed renamed file names with `[字幕组] ` (`group_tag` is restored to affecting only the qBittorrent RSS rule name): this avoids users with `group_tag` enabled having their whole seeding library batch-renamed after upgrading, breaking Plex/Jellyfin indexes and cross-seed/hard links
- Fixed multi-file movie torrents (feature + extras/bonus, common in BD) generating the same target file name for all files, causing rename conflicts/overwrites: the largest main file gets the clean name “title (year).ext”, and the other files append the original file name stem to distinguish them

## Frontend

### Changed

- Split oversized components: `ab-add-rss.vue`/`ab-edit-rule.vue` extract the shared `useBangumiRuleForm` composable and preview/tag/RSS link/filter/offset subcomponents; `calendar.vue` is split into `calendar-board`/`calendar-day-column`/`calendar-card`/`calendar-mobile-list`/`calendar-rule-list-popup`
- Unified on native naive-ui components (`NButton`/`NSelect`/`NSwitch`), replacing the custom `ab-button`/`ab-select`/`ab-switch`/`ab-checkbox` and deleting the latter
- Status/downloader/log polling now prefers updates via SSE (`useEventStream`), falling back to timed polling only when SSE is unavailable or the page is hidden

# [3.3.0]

## Backend — Architecture

The backend went through an architecture refactor aimed at modernization and robustness (behavior and REST API stay compatible):

### Changed

- The database layer is fully async: the repository layer and `Database` moved to `sqlite+aiosqlite` (WAL + busy_timeout enabled), with no more synchronous DB calls on the event loop
- Composition over inheritance: `Database` no longer inherits `Session`; `RSSEngine`/`TorrentManager`/`Renamer`/`SeasonCollector`/`SearchTorrent`/`RSSAnalyser` take dependencies by constructor injection
- The `Program` god object is replaced by the lifespan composition root `AppContext` + the generic `PeriodicTask`/`Scheduler`; the startup flow is now awaited (migration failure aborts startup explicitly), and downloader retry is a supervised background task
- The migration system is table-driven (`database/migrations.py`, declarative `already_applied` guards), replacing the per-version hard-coded if chain; version numbers and SQL are unchanged, so old databases upgrade as before
- Downloaders gain the `Downloader` Protocol + capability flags; aria2's partial support is declared truthfully (no more `NotImplementedError` crash loop)
- Config changes take effect uniformly through `AppContext.reload_settings()` (restoring re-application of RSS rules)
- Security: expired session cleanup added to session storage, and token comparison is now constant-time

### Added

- qBittorrent client session reuse: the login session is reused across operations with automatic re-authentication on 401/403, greatly reducing repeated logins (#1039, #900)
- Configurable TMDB / bgm.tv API Base URL, so users behind the firewall can use mirrors (#1040, #1042)

### Fixed

- Fixed an httpx connection pool leak when downloader authentication fails
- Fixed OpenAI parsing blocking the event loop (now uses AsyncOpenAI)
- Fixed `mustNotContain` in `build_rss_rule` splitting the filter string by character instead of OR-ing regexes per item
- Removed large amounts of dead code (old notification stack, SIGALRM decorator, empty transmission stub, etc.)

# [3.2.8] - 2026-07-02

## Backend

### Fixed

- Fixed login failure with qBittorrent ≥ 5.2: the new version returns HTTP 204 with an empty body on successful login, while the old code required 200 + "Ok.", causing authentication failure (#1044, #1034, #1043)
- Fixed files not being deleted when deleting a bangumi/torrent: the hashes list was not joined with `|` as the qB API requires and the response status was not checked; delete failures are now reported correctly to the WebUI (#1046)
- Fixed an httpx connection pool leak when downloader authentication fails: the client is closed properly after a failed connection (#1043)
- Hardened the initial setup endpoints: `/setup/test-downloader` gains URL scheme validation, and no setup endpoint echoes raw error details any more (#1041)
- Fixed HTTP 429 triggered by concurrent requests for multiple RSS feeds of the same site: fetching is grouped by host and serialized with intervals, while different hosts still run in parallel (#1026)
- Fixed OpenAI parsing blocking the event loop: switched to the AsyncOpenAI async client
- Fixed a bangumi cache invalidation race: added a lock and a generation counter to prevent a stale snapshot from overwriting a newer invalidation
- Fixed the parser mangling titles without a `[字幕组]` prefix (#1025)
- The shared httpx client follows 302 redirects (mikanime.tv mirror domain) (#983)
- Fixed season always being set to 01 when a Linux host parsed Windows qBittorrent save paths (#1016)
- Hardened the shared httpx client: shortened keepalive to prevent stale connection storms (#1018, #1028, #984)
- Deleting an RSS subscription cascades to its torrent records, so no entries are left in the sidebar (#1019)
- Probing qBittorrent respects the SSL setting (#1014)

### Maintenance

- The release package includes `pyproject.toml` / `uv.lock` / `requirements.txt` (#994, #1015)
- The container startup chown skips `.venv` for faster startup (#1011)

# [3.2.6] - 2026-03-01

## Backend

### Added

- Added a `Security` config model supporting a login IP allowlist, MCP IP allowlist, and Bearer Token authentication
- Added a login endpoint IP allowlist check middleware (`check_login_ip`)
- The MCP security middleware is now configurable: CIDR allowlist + Bearer Token dual authentication
- The auth endpoints support an `Authorization: Bearer` token to bypass Cookie login
- Fixed config API `_sanitize_dict`: only string values are masked, avoiding mishandling non-string fields

- Added an API to set a bangumi's broadcast day manually (`PATCH /api/v1/bangumi/{id}/weekday`), with locking so calendar refresh does not overwrite it
- Database migration v9: adds a `weekday_locked` column to the `bangumi` table

### Fixed

- Fixed qBittorrent downloader SSL connection problems: HTTPS protocol selection is decoupled from certificate verification, so self-signed certificates no longer cause connection failures (#923)
- Fixed a logic error in the `torrents_rename_file` rename verification loop where `continue` should have been `break`

### Changed

- Refactored the auth module: extracted a shared `_issue_token` method, removing 3 duplicated JWT issuing blocks
- `get_current_user` simplified to three-level authentication (DEV bypass → Bearer Token → Cookie JWT)
- `LocalNetworkMiddleware` renamed to `McpAccessMiddleware`, reading the config instead of hard-coded RFC 1918

### Tests

- Added 101 unit tests covering the security, authentication, config, downloader, and MockDownloader modules

## Frontend

### Added

- Added calendar drag-and-drop arranging: “Unknown” bangumi can be dragged into a weekday column, which sets and locks the broadcast day
  - A purple pin icon appears after dropping, and a cancel button shows on hover
  - Locked bangumi are not overwritten on calendar refresh
  - Smooth drag animation using vuedraggable
- Added a security settings component (`config-security.vue`) to configure IP allowlists and tokens in the WebUI
- Frontend `Security` type definition and initial config

---

# [3.2.3] - 2026-02-23

## Backend

### Added

- Added an MCP (Model Context Protocol) server to manage bangumi subscriptions from LLM tools such as Claude Desktop
  - SSE transport mounted at `/mcp/sse`, supporting MCP client connections
  - 10 tools: list_anime, get_anime, search_anime, subscribe_anime, unsubscribe_anime, list_downloads, list_rss_feeds, get_program_status, refresh_feeds, update_anime
  - 4 resources: anime/list, anime/{id}, status, rss/feeds
  - Local network IP allowlist security middleware (RFC 1918 + loopback), no JWT authentication needed
- Added a notification system refactor supporting multiple notification channels enabled at the same time
  - Supports eight channels: Telegram, Bark, ServerChan, WeCom, Discord, Gotify, Pushover, and Webhook
  - Added notification management API: `GET/PUT /api/notification/providers`
- Added an E2E integration test suite covering the full RSS→download→rename flow

### Fixes

- Fixed episode 0 (SP/OVA) being wrongly renamed to episode 1 (#977)
  - Episode 0 is now exempt from episode offsets and no longer overwrites normal episode files
- Fixed the program crashing when an RSS filter contained special characters (such as `[字幕组`) (#974)
  - Invalid regular expressions automatically degrade to literal matching
- Fixed a `TypeError` crash when `title_raw` is empty during aggregate RSS parsing (#976)
- Fixed an `IndexError` crash when the parser handles torrent names without brackets (#973)
- Fixed associated torrent records not being cleaned up when deleting a bangumi
- Fixed several security issues in auth routes, JWT refresh, and the WebAuthn registration flow
- Fixed program lifecycle management and background task cancellation logic
- Fixed database migrations not running correctly in some scenarios

### Performance

- Optimized logging: `RotatingFileHandler` rotation (5 MB × 3), `QueueHandler` async writes, `GET /api/log` reads capped at 512 KB
- Optimized the renamer: batched database queries and concurrent fetching of torrent file lists
- All `logger.debug(f"...")` converted to lazy `%s` formatting (~80 places)

### Tests

- Added 26 regression tests covering #974, #976, #977, and #986
- Extended raw_parser, torrent_parser, and path_parser test coverage

## Frontend

### Fixes

- Fixed auth route guard and i18n initialization order issues
- Fixed alignment of the notification settings component with the project design system
- Fixed component lifecycle management issues

## Docs

- README removes the unimplemented Aria2 and Transmission downloaders (#987)

---

# [3.2.0-beta.13] - 2026-01-26

## Frontend

### Features

- Redesigned the search panel
  - Added a filter area with category filtering by subtitle group, resolution, subtitle type, and season
  - Multi-select filters that intelligently disable incompatible options (shown greyed out)
  - Result item tags changed to non-clickable colored pills
  - Unified tag style (pill shape, 12px font)
  - Standardized tag values (resolution: FHD/HD/4K, subtitles: 简/繁/双语)
  - Filter categories and result variants can be expanded/collapsed
  - Poster height automatically matches 4 rows of variants (168px)
  - Clicking outside the popup closes it automatically

---

# [3.2.0-beta.12] - 2026-01-26

## Backend

### Features

- The offset check panel now shows suggested values (parsed season/episode and suggested offset)

### Fixes

- Fixed season offset not being applied to the download folder path
  - After setting a season offset, the qBittorrent save path updates automatically (e.g. `Season 2` → `Season 1`)
  - The RSS rule's save path is updated too
- Improved the episode offset suggestion logic
  - No longer suggests an episode offset for a simple season mismatch (only virtual seasons need one)
  - Improved messages that state clearly whether episodes need adjusting

---

# [3.2.0-beta.11] - 2026-01-25

## Backend

### Features

- Added automatic season/episode offset detection
  - Detects “virtual seasons” by analyzing TMDB episode air dates (e.g. Frieren season 1 aired in two parts)
  - Automatically identifies separate parts when the air gap exceeds 6 months
  - Automatically calculates the episode offset (e.g. RSS shows S2E1 → TMDB S1E29)
- Added a background scan thread that automatically detects offset issues in existing subscriptions
- Added search source config API endpoints:
  - `GET /search/provider/config` - get search source config
  - `PUT /search/provider/config` - update search source config
- Added API endpoints:
  - `POST /bangumi/detect-offset` - detect season/episode offset
  - `PATCH /bangumi/dismiss-review/{id}` - dismiss the offset review reminder
- Database adds `needs_review` and `needs_review_reason` fields

## Frontend

### Features

- Added a search source settings panel
  - View, add, edit, and delete search sources
  - Default search sources (mikan, nyaa, dmhy) cannot be deleted
  - URL template validation ensures a `%s` placeholder is present
- Added an iOS-style notification badge system
  - Yellow badge + purple border for subscriptions that need review
  - Combined display supported (e.g. `! | 2` means there is a warning and multiple rules)
  - Yellow glow animation on cards to draw attention
- The edit dialog adds a warning banner with one-click auto detect and dismiss
- The rule selection dialog highlights rules with warnings
- The home page empty state adds an “Add RSS subscription” button to help new users get started
- Lazy loading for calendar page posters to improve performance
- “Unknown air day” on the calendar page is a separate block for better visual rhythm

### Fixes

- Fixed horizontal overflow on the mobile settings page
  - Added `max-width: 100%` to inputs to prevent exceeding the container
  - Added width constraints and hidden overflow to collapse panels
  - Added `min-width: 0` to the settings grid so it can shrink
- Fixed the mobile top bar layout
  - The search button now uses a flexible layout filling the space between the Logo and icons
  - Reduced icon button size and spacing for a compact layout
  - Added a “Click to search” text hint
- Fixed the mobile search dialog close button being cut off
  - Reduced dialog header padding and element sizes
  - Shrunk the search source selector button to fit mobile
- Fixed missing loading state on the settings page save/cancel buttons
- Fixed sidebar expand animation jitter (rotateY → rotate)
- Mobile bottom navigation label font size increased from 10px to 11px for readability
- Added `will-change: transform` to the login page background animation to improve GPU performance

---

# [3.2.0-beta.8] - 2026-01-25

## Backend

### Features

- Passkey login supports usernameless mode (discoverable credentials)

### Fixes

- Fixed several issues in the search and subscription flows
- Improved torrent fetching reliability and error handling

## Frontend

### Features

- Passkey login supports usernameless mode (discoverable credentials)

---

# [3.2.0-beta.7] - 2026-01-25

## Backend

### Features

- Database migration automatically fills NULL values with model defaults

### Fixes

- Fixed the downloader connection check by adding a maximum retry count
- Fixed transient network errors when adding torrents by adding retry logic

## Frontend

### Features

- Redesigned the search panel, adding a modal and filter system
- Redesigned the login panel with a modern glassmorphism style
- The log page adds log level filtering

### Fixes

- Fixed the width of the unknown column on the calendar page
- Unified the button size in the downloader page action bar

---

# [3.2.0-beta.6] - 2026-01-25

## Backend

### Features

- Added bangumi archiving: manual archive/unarchive, and finished bangumi are archived automatically

### Fixes

- Fixed `add_all()` lacking a duplicate check, which added bangumi rules repeatedly
- Dedup logic is based on the `(title_raw, group_name)` combination, also supporting dedup within a batch
- Added automatic episode offset detection: computes the offset from TMDB season episode counts (e.g. S02E18 → S02E05)
- The TMDB parser extracts the new `series_status` and `season_episode_counts` fields
- Added database migration v4: adds an `archived` field to the `bangumi` table
- Added API endpoints:
  - `PATCH /bangumi/archive/{id}` - archive a bangumi
  - `PATCH /bangumi/unarchive/{id}` - unarchive
  - `GET /bangumi/refresh/metadata` - refresh metadata and automatically archive finished bangumi
  - `GET /bangumi/suggest-offset/{id}` - get the suggested episode offset
- The rename module can look up offsets from the database and apply them to file names

## Frontend

### Features

- The bangumi list page adds a collapsible “Archived” section
- The calendar page adds bangumi grouping: multiple rules of the same bangumi are merged, and clicking lets you pick a specific rule
- The bangumi list page adds a skeleton loading animation

### Fixes

- Fixed dialog z-index layering, adding CSS variables to manage the layer system
- Improved accessibility: 44px minimum button touch area, visible focus states, added aria-label
- The rule edit dialog adds archive/unarchive buttons
- The rule editor adds an episode offset field and an “Auto detect” button
- Added i18n translations (Chinese/English)
- Improved the rule edit dialog layout: aligned form fields, unified button heights, fixed z-index layering of the mobile bottom sheet
- Fixed the downloader page showing only the season folder name; it now shows the “bangumi name / Season 1” format

---

# [3.2.0-beta.5] - 2026-01-24

## Backend

### Features

- Added connection status tracking for RSS feeds: `connection_status` (healthy/error), `last_checked_at`, and `last_error` are recorded after each refresh
- Added database migration v2: adds connection status fields to the `rssitem` table

### Performance

- Added a shared HTTP client connection pool that reuses TCP/SSL connections, reducing handshake overhead per request
- RSS refresh pulls all feeds concurrently (`asyncio.gather`), about 10x faster with multiple sources
- Torrent files are fetched concurrently, about 5x faster when downloading multiple torrents
- The rename module fetches all torrent file lists concurrently, about 20x faster
- Notifications are sent concurrently, removing the hard-coded 2-second delay
- Added in-memory caching of TMDB and Mikan parse results to avoid repeated API calls
- Added database indexes on `Torrent.url`, `Torrent.rss_id`, `Bangumi.title_raw`, `Bangumi.deleted`, and `RSSItem.url`
- RSS bulk enable/disable is a single transaction instead of per-row commits
- Precompiled regexes (torrent name parsing rules, filter matching) to avoid recompiling at runtime
- `SeasonCollector` is created outside the loop to reuse a single authentication
- `check_first_run` caches the default config dict to avoid creating a new object each time
- Synchronous database calls in the notification module now use `asyncio.to_thread` to avoid blocking the event loop
- RSS parse dedup changed from O(n²) list lookup to O(1) set lookup
- File suffix checks use `frozenset` instead of lists for faster lookup
- `Episode`/`SeasonInfo` dataclasses add `__slots__` to reduce memory use
- RSS XML parsing returns a list of tuples instead of three separate lists zipped afterwards
- qBittorrent rule setup runs concurrently

## Frontend

### Features

- The RSS management page adds connection status tags: a green “Connected” when healthy, a red “Error” with details in a tooltip on error

### Performance

- The downloader store uses `shallowRef` instead of `ref` to avoid deep reactive proxying of large arrays
- Table column definitions are `computed` to avoid rebuilding on every render
- RSS table columns are separated from data, so data changes do not rebuild the column config
- Removed a duplicate `getAll()` call on the calendar page
- `ab-select`'s `watchEffect` changed to `watch`, eliminating a useless emit on mount
- `useClipboard` hoisted to the store top level to avoid creating a new instance on each `copy()`
- `setInterval` replaced with `useIntervalFn` for automatic lifecycle management, preventing memory leaks
- The shared `ruleTemplate` object is now shallow-copied to avoid accidental reference mutation
- `ab-add-rss` removes an unnecessary `setTimeout` delay

### Fixes

- Fixed the `<style scope>` typo in `ab-image.vue` (should be `scoped`)
- Fixed the `String` type in `ab-edit-rule.vue`, which should be `string`
- The `bangumi` ref is initialized to `[]` instead of `undefined`, reducing downstream null checks
- `ab-bangumi-card` template type safety: dynamic property access replaced with explicit enumeration
- Enabled `noImplicitAny: true` for better type safety

### Types

- `defineEmits` in `ab-button` and `ab-search` changed to typed declarations
- `ab-data-list` uses an explicit `DataItem` type instead of `any`

---

# [3.2.0-beta.4] - 2026-01-24

## Backend

### Bugfixes

- Fixed a server error caused by the database missing the `air_weekday` column after upgrading from 3.1.x (#956)
- Fixed the `'dict' object has no attribute 'files'` error in the rename module
- Added a `schema_version` table to track the database version and ensure migrations run reliably
- Fixed the missing `torrents_files` API call in the qBittorrent downloader

### Changes

- Refactored the database migration mechanism: a `schema_version` table replaces the strategy relying only on the application version number
- Unfinished migrations are always checked and run at startup, so an interrupted migration can be recovered

### Tests

- Added a comprehensive test suite covering core business logic:
  - RSS engine tests: full flow of pull_rss, match_torrent, refresh_rss, add_rss
  - Download client tests: init_downloader, set_rule, add_torrent (magnet/file), rename
  - Path utility tests: save_path generation, file classification, is_ep depth check
  - Renamer tests: gen_path naming methods (pn/advance/none/subtitle), single file/collection renaming
  - Auth tests: JWT create/decode/verify, password hashing, get_current_user
  - Notification tests: getClient factory, send_msg success/failure, poster lookup
  - Search tests: URL building, keyword cleaning, special_url
  - Config tests: defaults, serialization, migration, environment variable overrides
  - Bangumi API tests: CRUD endpoints + auth requirements
  - RSS API tests: CRUD/bulk endpoints + refresh
  - Integration tests: full RSS→download flow, full rename flow, database consistency
- Added the `pytest-mock` dev dependency
- Added shared test fixtures (`conftest.py`) and a data factory (`factories.py`)

---

# [3.1] - 2023-08

- Merged the backend and frontend repositories and improved the project directory layout
- Improved the release process.
- The Wiki moved to Vitepress, at: https://autobangumi.org

## Backend

### Features

- Added the `RSS Engine` module; from now on, AB can update RSS on its own, supporting `RSS` subscriptions and sending torrents to the downloader.
  - Multiple aggregate RSS feeds are now supported and managed through the `RSS Engine` module.
  - Download dedup is supported: torrents from duplicate subscriptions are not downloaded.
  - Added a manual refresh API to refresh RSS subscriptions manually.
  - Added an RSS subscription management API.
- Added the `Search Engine` module to search torrents by keyword and parse them into collect or subscribe tasks.
  - Pluggable search engine: new search targets can be added as plugins; `mikan`, `dmhy`, and `nyaa` are currently supported
- Added group-specific rules so different subtitle groups can be configured individually.
- Added IPv6 listening support; set `IPV6=1` in environment variables.
- The API adds bulk operations to manage rules and RSS subscriptions in bulk.

### Changes

- Database structure change: switched to `sqlmodel` to manage the database.
- Added version management for seamless software data updates.
- Adjusted the API format to be more consistent.
- Added a language option for API responses.
- Added database mock tests.
- Code optimizations.

### Bugfixes

- Fixed some small problems.
- Added some big problems.

## Frontend

### Features

- Added `i18n` support, currently `zh-CN` and `en-US`.
- Added pwa support.
- Added an RSS management page.
- Added a search top bar.

### Changes

- Adjusted some UI details.
