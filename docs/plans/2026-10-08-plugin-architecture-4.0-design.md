# AutoBangumi 4.0 Plugin Architecture Refactor Design

> Status: draft (core decisions confirmed) · Target branch: `4.0-dev` · Baseline: `main@3.3.6`

## 0. Confirmed decisions

| Topic | Decision |
|---|---|
| Upgrade path | 4.0 **supports upgrades from 3.3.x only**; the whole 3.0 / 3.1 / 3.2 compatibility layer is removed (section 8.3) |
| SDK version | `ab_sdk` is `0.x` during 4.0, breaking changes allowed; 4.1 freezes `1.0`, strict semver from then on |
| Plugin dependencies | Bundled **pure Python** dependencies in `vendor/` are allowed, C extensions are forbidden; no pip install at runtime |
| Downloader selection per subscription | **Included in 4.0** (section 3.5) |
| Frontend plugin components | **Included in 4.0** (section 3.8) |
| pip entry point source | **Included in 4.0** (section 2.4) |
| Plugin REST routes / MCP tools | **Included in 4.0** (section 3.9) |

### Adjustments during implementation (P2)

- **Built-in implementations are registered under the `core` identity**. The qB / aria2 / mock downloaders and the notification channels use the same extension registry and the same `ab_sdk` contracts as third-party plugins. The difference is that the host registers them directly, without loading them through the plugin manager, so they cannot be disabled and are not circuit-broken because of plugin failures. The built-in LLM adapters and presets are still managed by the original LLM registry, with plugin adapters merged in as a third source.
- **Configuration of built-in implementations is not migrated**. `downloader.type`, `notification.providers[].type` and `llm.provider` are looked up directly as Provider ids. The `slots` / `instances` of section 4.4 and the config migrator of section 9 are not implemented for now; they are designed together with the multiple downloaders of P2.5.
- **Extension point renamed**: `search_provider` becomes `search_site`, to distinguish it from the site list that users maintain in the search settings.
- The signed catalog source (generalizing the LLM installer), `dev_mode` file watching, and the cleanup of the old bark / wecom field aliases move to P7 (ecosystem).

### Adjustments during implementation (P3)

- **Ingest is not split into a separate `pipeline/ingest.py`**. Hooks and Providers plug directly into the existing `rss/engine.py`, `parser/title_parser.py`, `downloader/download_client.py`, `network/request_url.py` and `rss/analyser.py`; the host logic stays as it was and only calls the extension points in place. Module-level code gets the runner through `module.plugin.host.get_runner()` / `hook_runner(point)` (set when `AppContext` is built); when no runner is set or the extension point has no hooks, the original path is taken and no snapshot is built.
- **Hook arguments are frozen snapshots, not ORM objects**. `ab_sdk.ingest` defines `TorrentInfo`, `BangumiInfo`, `AddRequest`, `HttpRequest` and `Metadata` / `MetadataRequest`; parse results are passed as the frozen `ParsedRelease` itself, and the SDK only offers the read-only Protocol `Release`. A transform hook that returns the wrong type is treated as a failure and counted by the circuit breaker (`HookRunner.transform(expect=...)`).
- **`torrent.filter`** runs after the rule's own exclude filter, which is still host logic with unchanged semantics. A rejected torrent is not linked to a bangumi, same as with the exclude filter. Manually "collecting" a whole season (`download_bangumi`) also goes through the hook.
- **`title.parsed`** is only wired in before the admission check of `TitleParser.raw_parser` (new rule creation, collection). The synchronous parse used by the preference dedup `_select_preference_skips` does not go through the hook.
- **`torrent.adding`** may modify `save_path`, `category` and `tags`. The host guarantees that the `ab:<id>` tag exists (restores it if removed). Paused state is not exposed yet, because the `add_torrents` contract has no corresponding parameter.
- **`http.request`** applies only to `RequestURL.get_url` (RSS, torrent files, site pages) and can only change request headers; POST (notifications) does not go through it.
- **`metadata_provider` is not chained for now**: `RSSItem.parser` still selects a single Provider, and the column is not migrated. The built-in mikan / tmdb are registered as `core` with behavior identical to 3.x, including clearing year and poster when TMDB finds nothing, and re-raising non-`AttributeError` mikan exceptions as before. A Provider returns a complete new `Metadata` rather than an incremental patch, so "clearing a value" can also be expressed.
- **The built-in plugin `ingest-filters`** (`module/plugins/builtin/ingest-filters/`) implements only the global "include filter"; it is enabled by default and has no effect when empty. Torrent size is currently not in the RSS parse result (`Torrent` has no size column), so `size-limit` is postponed until `feed_source` parses the enclosure length; per-subscription overrides need a `Bangumi.plugin_options` column and are postponed too.
- **Postponed**: `feed_source` (designed together with `FeedConfig.source` replacing `RSSItem.parser`), the `title_parser` chain, `admission_policy`, `bangumi_matcher`, `release_ranker`, `rule.created`, the `save_path` Provider, and the batch `accept_many` of section 11.
- `module/plugin/context.py` now imports `module.database` lazily; otherwise the network layer referencing `module.plugin.host` creates a circular dependency.

### Adjustments during implementation (P5)

- **System event classes move into `ab_sdk.events`**, and `SystemEvent` changes from a closed Union to a base class (plugins can define notifiable events too); `module.notification.events` only re-exports. `kind` keeps the 3.x values (`rss_failure` etc.; the notification center stores and translates by it) and is not changed to dotted names like `rss.failure`.
- **The notification manager is still the event entry point**: the idea of section 4.2 that "the notification manager and the inbox are both bus subscribers" is not implemented. `NotificationManager.send_event` writes to the notification center, publishes to the bus and pushes to external channels in turn, so callers and external behavior are unchanged; switching to a purely bus-driven design waits until the P3/P4 pipeline events are stable, to be unified then.
- **For SSE only `notification` changes to a bus subscription** (`inbox.changed`, published when the notification center is written / read / deleted, pushed immediately). status / downloader / log / update are state snapshots rather than events and are still sampled on a tick; the `inbox_revision` counter stays, as the `revision` field in the frame.
- **Plugin routes are implemented with a dispatch route**: FastAPI cannot unload routes, so the host only registers `/api/v1/plugins/{plugin_id}/{path:path}` (the auth dependency is enforced here) and forwards by plugin id to an ASGI app merged from the plugin `APIRouter`s, rebuilt when plugins change. Plugin routes do not appear in OpenAPI.
- **Provider ids scoped per plugin**: `ExtensionPoint` gains `scoped`; ids of `api_router` / `mcp_tool` / `mcp_resource` only need to be unique within a plugin (the registry key is `<plugin_id>/<id>`). MCP tool names use `<plugin-id>__<id>` rather than `.`, because tool names in LLM APIs such as Anthropic / OpenAI only accept `^[a-zA-Z0-9_-]{1,64}$`.
- **`message_template` only applies to external push of system events**; the hook signature is `(RenderedMessage, event, channel)`, called once per channel. The "new episode" notification still uses the single-episode template of the channel (`_format_message` is a synchronous interface; the change waits until notification channels move to `config_model`).
- **i18n (risk 3 of section 11) provides keys first**: `SystemEvent.i18n()` returns `notifications.kind.<kind>` and `payload()`, matching the existing frontend copy keys; the Chinese fallback copy for external push and the notification center is unchanged. Frontend translation of plugin events depends on the `host.i18n` of P6.
- Process-level accessors `module.plugin.host.get_bus/set_bus`, `get_runner/set_runner`, `publish()`, set when `AppContext` is constructed and no-ops when unset. The MCP `tools/list_changed` notification is not implemented (clients see plugin tool changes by listing again).

### Adjustments during implementation (P4)

Split and extension points:

- **Splitting `renamer.py`**: the revision replacement transaction (ordinary rename journal, V1→V2 replacement, recovery, operation states, revision holders) moves into `RevisionSaga` in `manager/revision_saga.py`, and `Renamer` inherits it as a mixin (`class Renamer(RevisionSaga)`) instead of constructor injection. This keeps the first commit a pure move, and tests can still access `renamer._run_ordinary_rename`, `renamer.events` and `renamer._downloader_type`. `renamer.py` shrinks from 1805 to 1061 lines (including the extension point wiring added in P4).
- **Rename methods**: the host registers only `none` as `core` (`NoRename` in `manager/rename_strategies.py`). `pn`, `advance` and `template` are provided by the built-in plugin `rename` (`module/plugins/builtin/rename/`, enabled by default). The setting `bangumi_manage.rename_method` is used directly as the Provider id; `slots` and the migrator are left to P2.5. When the id is not registered (plugin disabled or circuit-broken), it is logged once and handled as `none`.
- **One exception to the pure move**: in 3.3 an unknown rename method renamed movie files to `{title}{suffix}`; now an unknown id is always handled as `none` and keeps the original name.
- **`normal`**: `gen_path` no longer has a `normal` branch. The `normal → none` conversion in `conf/config.py` belongs to the 3.x compatibility layer (section 8.3) and stays.
- **Subtitles**: `subtitle_pn` / `subtitle_advance` are removed; the category is given by `RenameInput.kind`. Therefore the arguments of 5 calls in `test_renamer.py` change from `subtitle_*` to `pn` / `advance` (assertions unchanged), and the expected value of `test_plugin_extensions.py::test_providers` gains `rename_strategy: []`. Existing tests depend on `pn` / `advance` being in the process registry, so an autouse fixture in `conftest.py` registers the built-in plugin `rename`, matching the production default. Apart from this, the output of pn / advance / none is byte-for-byte identical to 3.3.
- **Strategy calls are synchronous**: `HookRunner.call_provider_sync` calls the strategy inside the circuit breaker and validates the return value (non-empty string), without a timeout; Jinja2 rendering has no timeout either and is only limited by the sandbox `MAX_RANGE`. `RenameSkipped` does not count toward the breaker; other exceptions and invalid return values do, and are also handled as a skip.
- **Skip notifications**: a new system event `rename_skipped` (`RenameSkippedEvent`; the WebUI's `KNOWN_KINDS`, i18n and jump route are extended accordingly) instead of reusing `rename_conflict`. The same (torrent hash, reason) is notified only once per process. A skipped subtitle also prevents the `ab:renamed` tag, so the torrent is retried after the user fixes it.
- **Consequences of an invalid template**: if a saved template no longer passes validation (manual config edit, Jinja2 upgrade), the whole `rename` plugin fails to load, `pn` / `advance` disappear with it, and every torrent is handled as `none`. The same happens when the plugin is circuit-broken after 5 consecutive exceptions or invalid return values.
- **`media_files` and `conflict_policy`** only resolve the fixed core id `default` (`ab_sdk.rename.CORE_ID`). Plugins can register implementations, but selecting them waits for the `slots` of P2.5. The `conflict_policy` interface becomes `decide(ConflictRequest) -> ConflictDecision`: `ConflictRequest` carries the setting value `configured` read by the host (`bangumi_manage.revision_conflict_policy`; tests patch `module.manager.renamer.settings`, so the setting is still read in `renamer.py`) and the `strict_upgrade` computed by the host. The host still performs a replacement only when there is "a single holder, both sides are single-file torrents, and both identities are complete".
- **Event fields**: the category field of `FileRenamed` is called `file_kind`, because `kind` is a class variable of `Event`; `OrganizedFile` keeps `kind`. Paths are absolute paths from the downloader's point of view, joined with `/`; `downloader_id` is fixed to `"default"` until P2.5.
- **`TorrentOrganized` delivery is at least once**: the process remembers the published final file set by hash and publishes again after a restart or when the file set changes. A torrent already tagged `ab:renamed` is not organized again, but if this process has not published it yet, it is re-published once with the current file names (`Renamer._republish_organized`); otherwise an event cancelled while a subscriber was handling it (restart, plugin reload) would never be delivered again. Files are not queried when there is no event bus. Torrents with rename method `none` are published too; they are not published when the selected strategy is unregistered and handled as `none`, because the original names are not the final ones, and publishing again after the strategy returns and renames would make hard link leave two copies in the media library. Subscribers must be idempotent.
- **WebUI**: the rename method dropdown merges plugin-provided ids (such as `template`) through `usePluginProviders`, and the `rename_method` type is widened to string. `template` is selected in Settings → bangumi management → rename method, and the template is entered in Settings → Plugins → rename.
- `ab_sdk` gains `ab_sdk.rename` (the contract and the frozen snapshots `RenameInput`, `Revision`, `RevisionTask`, `ConflictRequest`, plus `pad()`), and `SDK_VERSION` rises to `0.4.0`.

Plugin runtime (filling gaps for the built-in plugin `hardlink`):

- **Manifest field `default_enabled`** (default `true`, only effective for built-in plugins). `hardlink` sets it to `false`: built in but disabled by default.
- **`@subscribe(kind, timeout=...)`**: overrides the bus default of 30 seconds per event handling. Copying one episode across disks often exceeds 30 seconds; a timeout counts toward the circuit breaker, so the plugin would be disabled after 5 torrents. `hardlink` uses 3600 seconds, and file operations run in `asyncio.to_thread` without blocking the event loop.
- **Notifiable plugin events reach the notification center**: in P5 a `SystemEvent` published by a plugin only went to the event bus. Now `PluginBus.publish` hands it to `NotificationManager.send_event`, which, like for host events, writes it to the notification center, publishes it to the bus and pushes it to external channels. Kinds without a frontend translation show the Chinese title and body from `describe()`.

Built-in plugin `hardlink` (`module/plugins/builtin/hardlink/`):

- The plugin id is `hardlink`, not the `hardlink-organizer` of the examples in sections 4.4 / 7. It subscribes to `torrent.organized` rather than the `file.renamed` of the section 2.3 sketch: the former gives the complete final file set of the torrent and is also published when the rename method is `none`.
- `source_root` and `library_root` are required absolute paths, and `library_root` must not be inside `source_root`. A settings form exists only after the plugin code has been loaded once, so the first enable necessarily fails to load (required fields missing); the user then fills in the form that appears, saves, and the plugin reloads.
- `path_map` is a list of objects, which the P2 JSON Schema form does not support for object arrays (shown as "unsupported field"), so during P4 it can only be filled in `config.json`. Form support for object arrays is left to P6 / P7.
- All placements (new files and revision upgrade replacements) first write a temporary file `.<filename>.<random string>.ab-hardlink` in the same directory and then `os.replace` it onto the target; on failure the temporary file is deleted. An interrupted copy leaves no half file at the target; otherwise the retry would treat it as a "not created by this plugin" conflict. The temporary name differs every time, because backfill and the subscription may process the same target at once.
- The notification body of `hardlink.failed` can only show the torrent hash, because `TorrentOrganized` does not carry the torrent name; adding the name is left to P2.5 / P6.
- "Created by the plugin" is recorded in the plugin KV: key `link:<target path>`, value `[source file identity, target identity]`, where an identity is `[st_dev, st_ino, st_size, st_mtime_ns]` from `lstat`. Size and modification time are included because an inode may be reused after the old file is deleted. A target counts as done, and the record is filled in, when it is a hard link or symlink of the source, or a copy with the same size and modification time, or when both identities match the record: if the coroutine is cancelled or the process exits after placing and before recording, the file left behind is not treated as a conflict. A revision upgrade only replaces files whose target identity matches the record, so a file the user put there is not overwritten. When the target does not exist but the recorded source identity equals the current source, the user deleted it after the plugin placed it: a redelivered event does not recreate it, only backfill (`restore=True`) does.
- Problems such as an occupied target, a cross-filesystem case skipped by `skip`, or a source outside `source_root` are merged into one `hardlink.failed` notification per torrent, with the torrent hash as `dedup_key`. Because delivery is at least once, a long-standing conflict updates the same notification after each restart.
- Backfill `backfill()` is offered as the plugin route `POST /api/v1/plugins/hardlink/backfill`, runs only when the user calls it, returns `linked` / `exists` / `conflict` / `failed` counts and sends no notification. It walks the local `source_root` and does not go through `path_map`. Plugins cannot import `module.*`, so it picks files by fixed extensions (`.mp4` / `.mkv` / `.ass` / `.srt`, the same as the core `media_files` implementation).
- **The backfill button is postponed to P6**: a button on the settings page depends on the `settings.section` slot of P6; P4 only provides the REST route.
- Deleting a torrent does not delete the links in the media library.

Not implemented (postponed):

- The `file_parser` extension point in the P4 row of section 10.
- The `ab_sdk.testing.RenameStrategyContract` contract test suite of section 7 (added in P7).

Two P4 implementations and porting:

- There were two independent P4 implementations. The other session's version (commits a0706513 and 12e7e2f5, based on the old P5 0b6de315) had been pushed to `refactor/4.0-p4-organize` and is now kept as `refactor/4.0-p4-organize-cloud` (head 544628f6). This branch keeps the design described above in this section because it matches the confirmed decisions: `pn` / `advance` / `template` are all in the built-in plugin `rename`, a bad template skips the file and notifies instead of falling back to `pn`, plus there is `hardlink`. The other version's `rename-template` plugin, `BangumiLink`, `ab_sdk.organize` and its approach of having `PluginManager` set a process-level bus were not ported.
- Content ported from the other version and rewritten for this branch:
  - **Built-in plugin `media-server-refresh`**: subscribes to `torrent.organized` (the other version subscribed to `file.renamed`; the former is also published when the rename method is `none`), waits `delay` seconds and merges the events of that period into one Jellyfin / Emby / Plex refresh request. It does nothing when no address or API key is set, so, as in the other version, it is enabled by default. Because delivery is at least once, a configured setup gets at most one extra merged refresh per restart. It also subscribes to `hardlink.linked` (a plain `Event`, not a notification), which `hardlink` publishes after placing new files: both subscribe separately to the same event, and when a cross-disk copy is slower than `delay`, the refresh would run before the files are in place, so it refreshes once more after they are placed; events arriving after the refresh request was sent schedule another refresh instead of being ignored.
  - **Dead code**: removed `Renamer.rename_file` / `_rename_media_file`, `_lookup_offsets` / `_normalize_path`, `BangumiDatabase.match_by_save_path`, `TorrentDatabase.search_by_qb_hash` and `RenameOperationDatabase.release_replacement_lease`. Before removal it was confirmed that they have no production callers on this branch (including `revision_saga.py`). The original tests now drive through `rename()` and `_batch_lookup_offsets`. `season_offset` is removed from the whole rename chain starting at `gen_path`, and the result of `_batch_lookup_offsets` changes from `(episode offset, season offset, type)` to `(episode offset, type)`: the season offset is already reflected in the Season folder, and file names never used it.
  - **Plugin config 422**: a `ValueError` raised by a `field_validator` stays in the `ctx` of `ValidationError.errors()` and cannot be JSON-serialized, so saving the config returned 500 (triggered by the path validation of `hardlink` and the template validation of `rename`). It now returns 422 with `include_context=False`.
  - **User documentation**: `docs/{,en/,ja/}config/manager.md` gained the three sections `template`, `hardlink` (including `path_map` and a note that hard links cannot cross file systems under Docker) and `media-server-refresh`, rewritten for the design of this branch; `CHANGELOG.md` gained a P4 entry.
- Found and fixed while porting: the vulture allowlist lacked the entries of the built-in plugins `rename` / `hardlink` (the CI vulture check would fail); VitePress does not add `v-pre` to inline code, so Jinja2 examples in inline code in the docs failed the build with `_ctx.pad is not a function`. They are now wrapped in `::: v-pre` containers (including section 3.6 of this design document and the plugin development docs).

### Adjustments during implementation (P2.5)

Configuration model (section 4.4):

- **The `downloader` section is removed from the runtime model**. A downloader is a `PluginInstance` in `plugins.instances` (`id`, `point`, `provider`, `options`); the `plugin` field of the section 4.4 sketch becomes `point` + `provider`, and the `default?` flag is replaced by `slots.downloader` naming the default instance. A new config comes with one qB instance `default`, with the same defaults as 3.3.
- **`plugins.slots` is a typed model with defaults** (`downloader="default"`, `rename_strategy="pn"`, `conflict_policy="hold"`, `media_files="default"`), not an arbitrary `dict`, and accepts no other keys. The reason is that the WebUI needs fixed keys to bind to, and a new install needs complete values. The `title_parser` / `metadata_provider` chains are added when the corresponding extension points are implemented.
- **Validation of the `plugins` section**: instance ids are unique; the `options` of downloader instances are validated against `DownloaderOptions` (host / username / password / path / ssl, `$VAR` expansion rules unchanged); `slots.downloader` must point to a downloader instance. A PATCH /config body that does not conform returns 422.
- **`Config.downloader` stays as a read-only property** returning the frozen view `DownloaderInstance` of the instance that `slots.downloader` points to (`type` is the `provider`); `Config.downloader_instance(id)` gets an instance by id. It is not serialized and not accepted as input. The callers of part one (download facade, `path.py`, checker, `revision_saga._downloader_type`, `AppContext`) therefore do not change, and neither does the value of `_downloader_type` (existing `rename_operation` rows depend on it). Routing by instance is in part two of P2.5.
- **Secret fields**: `DownloaderOptions.password` carries the `secret` marker (same as `secret_field()`; written with `Field` directly, because mypy's pydantic plugin cannot see an alias passed through `**kwargs`). GET / PATCH /config get no additional per-instance masking by schema: the existing key-name masking already covers `password`, and the restore of masked list items matches by identity, which includes the instance `id`. For downloaders, masking by schema gives exactly the same result. It will be added once plugin downloaders have their own options schema.

slots resolution:

- `rename_strategy` reads `slots.rename_strategy`; when unregistered it is still logged once and handled as `none`. `media_files` reads `slots.media_files` and falls back to `default` when unregistered. `conflict_policy` reads `slots.conflict_policy` and falls back to `hold` when unregistered, so old revisions are not deleted by mistake. The latter two do not log, because they are resolved for every file. Plugin implementations are called through `plugin_host.call_sync` (the runner's circuit breaker), like rename strategies: an exception or invalid return value (`conflict_policy` not a `ConflictDecision`, `media_files` not one of the three categories) counts toward the breaker, the case is handled as `hold` / `default` this time, and the rename round is not interrupted.
- **The conflict policy becomes two Providers**: section 9 migrates `revision_conflict_policy` to `slots.conflict_policy`, and the slot value is the Provider id. The host therefore registers two `core` `CoreConflictPolicy` implementations, `hold` and `replace`, and no longer registers `default`; `ConflictRequest` drops the `configured` field added in P4. `ab_sdk` rises to 0.5.0. `GET /api/v1/plugins/providers` still does not list plugin candidates for `conflict_policy` / `media_files`.

Migrator (section 9, `module/update/v4.py`):

- Triggered by the presence of the source fields: `downloader`, `bangumi_manage.rename_method`, `bangumi_manage.revision_conflict_policy`. Fields are "moved" rather than copied, so a second run sees no source fields, does nothing, and does not overwrite `.v3.bak` with a 4.0-format file. The downloader fields are merged into the existing `default` instance, which is created if absent.
- `normal → none` is merged into the `rename_method → slots.rename_strategy` migration, and the corresponding branch in `Settings._migrate_old_config` is removed with it (section 8.3). The mask sentinel cleanup stays in `_migrate_old_config`.
- A backup is made only when a migration is needed. The new file is first written to `<filename>.tmp` and then `os.replace`d. The migrated dict is first validated with `Config.model_validate`; any failure restores the original file from the backup, logs `critical` and raises `ConfigMigrationError`. The log and exception message name the failing field (from the `loc` of the pydantic error), because `setup_logger` has not run yet at this point. A config file that is not valid JSON makes `json` raise directly, as before.
- **Wiring**: the migrator is called in `Settings.__init__` before `load()` / `save()`, so a failing `import module.conf` means startup is refused. `module/update/__init__.py` used to import submodules that depend on `module.conf` at package initialization, so `module.conf` could not import `module.update.v4`. Package initialization now imports no submodule, and 6 callers import the submodules directly. Module-level `__getattr__` lazy loading was not used, because mypy would infer these names as `Any`.
- **The version gate is unchanged** and remains in `AppContext.startup`. The problem found in P0, "`Settings()` rewrites config.json before the version gate", is solved by the backup: a configuration below 3.3 is still migrated first and then rejected by the gate, and the original file is kept in `config.json.v3.bak`, which must be used to restore it when returning to 3.3. `Settings` still saves once right after loading, as before.
- **Environment variables**: `ENV_TO_ATTR` is unchanged and still writes to the 3.3 locations (`AB_DOWNLOADER_*` / `AB_DOWNLOAD_PATH` → `downloader`, `AB_METHOD` / `AB_REVISION_CONFLICT_POLICY` → `bangumi_manage`), after which the same `migrate_v3_dict` moves them to the default instance and the slots. The setup wizard (`/setup/complete`) writes the downloader into the instance that `slots.downloader` points to.

Database and WebUI:

- Migration v26 adds `downloader_id` to `bangumi`, `movie`, `rssitem` and `torrent`. One guard per table: skip when the column already exists or the table does not exist (`create_all` later creates it from the model, with the column). For the values, see part two below (empty for rules, subscriptions and movies means following the default instance; torrents default to `default`).
- WebUI: "downloader settings" edits the instance that `slots.downloader` points to (`provider` and `options`), and the rename method and revision conflict policy in "bangumi management settings" bind to `plugins.slots`. The unsaved markers of both sections are determined by the `plugins` config section, so changing one shows both as unsaved. After the plugin card is saved, `refreshGroup('plugins')` overwrites the whole `plugins` section with server values, including downloader and slot changes not yet saved (before, only plugin options were affected).
- The user docs `docs/{,en/,ja/}config/{downloader,manager}.md` and the plugin development docs are updated to the new configuration locations.

Part two (routing, organizing and WebUI):

- **`DownloadClient(instance_id=None)`**, where `None` is the default instance. Client cache and credential latch are separated by instance id; reference counting was already per concrete client object and is unchanged. The unified factory `create(config: PluginConfig)` of section 3.5 is not implemented: the factory still receives the P2 contract's `DownloaderConnection`, and instance `options` are currently exactly the fields of `DownloaderOptions`.
- **`DownloaderPool`**: within one operation (one RSS round, a whole-season fill) it enters a `DownloadClient` lazily by instance id and releases them all on exit. An instance that fails to enter is remembered for the operation, and afterwards `ConnectionError` is raised directly without logging in again. The parameter of `RSSEngine.refresh_rss` changes from `DownloadClient` to `DownloaderPool`, and tests use `test.factories.SingleClientPool` (27 call sites).
- **Instance selection**: `resolve_downloader_id(*candidates)` takes the first configured instance id, and uses `slots.downloader` when all are empty. A candidate pointing to a deleted instance is skipped with a warning, so after an instance is deleted, rules and subscriptions that selected it use the default instance. New torrents choose by rule → subscription → default; a rule created from a subscription inherits the subscription's `downloader_id` at parse time (`rss/analyser.py`); manual collect and whole-season fill go rule → default.
- **An empty `downloader_id` on rules, subscriptions and movies means following the default instance**. The v26 of part one gave these three tables `DEFAULT 'default'`, so the "rule → subscription" inheritance could never reach the subscription, and existing rules stayed pinned to `default` even after the user changed the default instance, contradicting section 3.5's "use the default instance when empty". v26 has not been released, so it is modified directly: the columns are added to these three tables without a default (existing rows are `NULL`), while `torrent` keeps `DEFAULT 'default'` (all existing torrents are in the 3.3 downloader). Development databases that already ran part one's v26 need these three columns cleared manually. `BangumiUpdate`, `MovieUpdate` and `RSSUpdate` gain the field, and `POST /rss/add` saves it.
- **The `downloader_id` of torrent rows** is written by `DownloadClient.add_torrent` with the instance it delivers to; unmatched orphan torrents stay `default`. When the instance is unavailable at delivery time, the torrent is not stored and is retried next round, without a `DownloadFailureEvent` (unavailability is notified by the rename round).
- **Rename runs per instance**: `rename_all()` in `manager/renamer.py` serves `loops.rename_tick` and apply-offset. An instance that fails to enter (unreachable, credentials rejected, Provider not registered) is skipped while the others continue; `DownloaderUnavailableEvent` is produced only once on "available → unavailable" (in-process set), and it notifies again if it becomes unavailable after recovering. An exception raised by `Renamer` itself still aborts the round, as before. Events of renames triggered by apply-offset are discarded (as before); if an instance happens to become unavailable exactly then, this unavailability is not notified. The startup wait loop still only checks the default instance.
- **`DownloaderUnavailableEvent`** gains `instance_id` (default `"default"`), `dedup_key` changes from `downloader:<host>` to `downloader:<instance_id>`, and the payload gains `instance`. `ab_sdk` is still 0.5.0 (this stage is unreleased).
- **The revision replacement transaction filters by instance**: `list_active_replacements(downloader_type)` returns only this instance's transactions. Otherwise instance A's round could not find B's new torrent on A and would enter the destructive `_recover_missing_replacement`. `_downloader_type()` now reads `self.client.instance`.
- **offset lookup**: when several torrent rows share a hash, this instance's row takes precedence and rows of other instances are fallbacks. `path_to_bangumi` / `gen_save_path` gain `root` (the instance's download directory), so rename and new rule save directories are computed per instance.
- `FileRenamed` / `TorrentOrganized` carry the real `downloader_id`; `hardlink`'s `path_map` already picks mappings by it, so nothing changes there.
- **Rule changes instance**: deleting a rule (deleting files) deletes one by one on the instances recorded in the torrent rows plus the rule's current instance. When a rule update changes the instance: old torrents do not move, the qB RSS rule on the old instance is not changed, and only `save_path` is recomputed with the new instance's download directory; it moves only when the instance is unchanged and the path changed (when the path is unchanged, the downloader is no longer connected).
- **API**: `GET /downloader/torrents` aggregates all instances, each entry carrying `downloader_id`; unavailable instances are skipped, and 503 is returned when all are unavailable (before, a connection exception gave a direct 500). Pause / resume / delete / tag requests carry `downloader_id` (empty means the default instance), an unknown id returns 404; auto tagging runs per instance. New `GET /downloader/instances` (`id`, `provider` and the default id), for rules / subscriptions to choose a downloader. The SSE downloader frame aggregates too, with timeouts per instance. MCP `list_downloads` aggregates all instances with a `downloader` field and returns an empty list when all are unavailable (before, it raised).
- **WebUI**: "downloader settings" lists all instances (click to edit, add, delete, set as default; the default instance cannot be deleted; a new id accepts only letters, digits, `_`, `-`, which is a frontend restriction). The rule editor's advanced options and add-subscription gain a downloader selection, empty meaning the default instance, hidden when there is only one instance; the instance list is requested every time they open, so no refresh is needed after adding or deleting instances on the settings page. The downloader page adds a "downloader" column with multiple instances, and the rule / orphan torrent lists mark the instance on downloaded torrents. Batch operations still select by hash and group requests by instance; a hash present in two instances at once affects both.
- **`refreshGroup` refreshes only the given fields**: after the plugin card is saved only `plugins.enabled` / `options` are refreshed and unsaved instance and slot changes are no longer overwritten (the problem recorded in part one). "Downloader settings" and "bangumi management settings" still share the `plugins` unsaved marker.

Review corrections (they override the corresponding items above):

- **The save directory is regenerated with the instance**: `save_path_for(data, root)` (`downloader/path.py`) keeps the stored `save_path` when it is inside this instance's download directory, and otherwise regenerates it from the instance's download directory (compared with `PureWindowsPath`, accepting both `\` and `/`). `add_torrent` goes through it on every delivery and writes back to the rule, so when the default instance switches, the rule's instance is deleted, or a subscription points to another instance, new torrents go into the target instance's directory. The cost: after a single-instance user changes the download directory, new torrents of existing rules also go into the new directory (3.3 kept the old one). Recomputing only when "it belongs to another configured instance" cannot handle the "instance deleted" case, so the test is "not under this instance's directory".
- **Matching and moving per instance**: `TorrentManager` matches torrents on every instance against two directories: the stored `save_path` (same as before, so old torrents are still found after a single instance's download directory changes) and `save_path_for(rule, instance directory)`. When a rule is updated and the instance is unchanged, the new directory is computed and moved for every instance recorded in the torrent rows (plus the rule's current instance). The qB RSS rule is rewritten only on instances with matching torrents and on the rule's own instance, because `rss/setRule` on another qB would create a new enabled auto-download rule. This way the move also happens when "the rule specifies no instance and the torrent went to another instance via the subscription". The rule's own instance still has no subscription fallback, because torrent rows already record the actual location.
- **Delete is isolated per instance**: when one instance is unavailable or deletion fails, the others still delete, and finally 500 is returned listing the failed instances. Deleting a rule (deleting files) first deletes the torrents on each instance, and only when all succeed are the torrent rows and the bangumi deleted; if any instance fails, both are kept and 500 is returned, so it can be retried after the instance recovers (instances already cleaned match no torrents and are skipped). Torrent rows reference the bangumi through a foreign key, so keeping only the failed instances' rows is not possible. When files are not deleted, the downloader is not connected, as before.
- **Whole-season fill and auto tagging skip unavailable instances**: `eps_complete` skips the rule (without marking `eps_collect`, retried next round) while other rules are filled and saved as usual; `POST /downloader/torrents/tag/auto` now uses `DownloaderPool` and skips unavailable instances.
- **The revision replacement transaction filter only takes effect with multiple instances**: with a single downloader instance `list_active_replacements(None)` returns all transactions, same as 3.3; otherwise transactions in progress would never recover after a host address change (the key contains a host hash). With multiple instances, changing a host address still has this problem (see postponed items).
- **The migration backup does not overwrite existing backups**: when `.v3.bak` exists, `.v3.bak.1`, `.v3.bak.2` … are taken in order, and both failure recovery and logs use the backup written this time. When downgrading to 3.3 and upgrading again, the real downloader credentials in the first backup are thus preserved.

Not implemented (postponed):

- The **Docker e2e** of qb + aria2 coexisting in the section 10 acceptance was not added. It is replaced by in-process tests: two mock instances side by side (delivery by rule / subscription, rename on the other instance, one instance unavailable, deletion after a rule changes instance), and qB and aria2 instances each getting the corresponding backend and a different `downloader_type`. The Docker version needs a pinned-digest aria2 image added to `e2e/compose/downloader.yml`.
- **The aria2 gid ↔ bangumi mapping is separated per instance** (v27). The primary key of `aria2_gid` changes to `(downloader_id, gid)`; SQLite cannot change primary keys, so the table is rebuilt, and existing rows belong to instance `default`. `Aria2GidDatabase` is bound to an instance id at construction, all reads and writes (including dedup by `dedup_key`) are limited to that instance, and `Database.aria2(downloader_id)` obtains it. The instance id reaches the downloader factory via `DownloaderConnection.instance_id` (new, default `"default"`, positional construction unaffected); `ab_sdk` is still 0.5.0.
- `GET /api/v1/plugins/providers` still does not list plugin candidates for `conflict_policy` / `media_files`; the options schema of plugin downloaders and masking by schema (see above).
- With multiple instances, changing an instance's host address makes revision replacement transactions in progress on it unfindable (the `_downloader_type` key contains a host hash). Options: change the key to `<type>:<instance_id>` with compatibility lookups for the old key, or hand orphan transactions whose "key does not belong to any configured instance" to the only instance of the same type.

### Adjustments during implementation (P6 part one: backend and the `@autobangumi/plugin-ui` package)

- **The manifest's `[[plugin.ui]]`** is validated by `PluginUi` in `module/plugin/manifest.py`: `slot` is one of the five slots, `element` must match `^ab-plugin-[a-z0-9]+(-[a-z0-9]+)*$`, `entry` must be a relative path under `web/` (no `..`, no backslash), and `title` has at least one language. On failure the whole manifest is rejected, as for other manifest fields.
- **The slot list uses a new route `GET /api/v1/plugins/ui`** (the shape of `GET /plugins` is unchanged), listing only enabled plugins, sorted by plugin id. `PluginCandidate` gains `root` (set for directory plugins and pip packages that exist on the file system; None for zip-installed pip packages, which have no `web/` to serve).
- **Static assets `GET /api/v1/plugins/{id}/web/{path}`** are served with `FileResponse`, reading only the `web/` directory of enabled plugins; after `resolve()`, `is_relative_to` decides, and `..`, absolute paths, symlinks pointing outside the directory and disabled plugins all return 404. `.js` / `.mjs` are fixed to `text/javascript` (independent of the system `mimetypes`), with `Cache-Control: no-cache` (file names do not change on plugin upgrade, so they are revalidated by ETag).
- **Auth reuses the router-level `get_current_user`**. The WebUI logs in with an HttpOnly session cookie (`token`, `SameSite=Strict`, path `/`), which same-origin `<script type="module">` and `import()` send, without headers. This route must be registered before the dispatch route of `plugin_routes_router` (`api/__init__.py` already has this order); therefore a plugin's own `api_router` cannot use the `web/` prefix.
- **CSP `script-src 'self'` is added only to the SPA documents** (`index.html`, `sw.js` and other dist root files), not to the API and `/docs`: the Swagger page depends on inline scripts and a CDN. The SPA mount in `main.py` is extracted as `mount_webui(app, dist)` for testing.
- **The inline dark mode script of `index.html` moves to `public/theme-init.js`**, otherwise the CSP would block it. If an online update swaps in an old dist (still with the inline script), only the first-paint dark mode pre-application is lost (`useDarkMode` still sets it after the page loads), with no functional impact. The build output `dist/index.html` was verified with headless Chrome: the login page renders normally under this CSP.
- **Vite adds the CSP only to `preview`, not to dev**: the dev server and `vite-plugin-pwa` in development both inject inline module scripts, which it would block.
- **`@autobangumi/plugin-ui` is a pnpm workspace package** (`webui/pnpm-workspace.yaml`, `private`, not published); the WebUI depends on it as a devDependency with `workspace:*`. Contents: `src/index.ts` (`AbHost`, `PluginUiSlot`, the `AbSlotContext` of each slot, `AbPluginElement`), `tokens.css` (`--ab-*` variables falling back to the host's design tokens such as `--color-*`, switching with the host between light and dark), `template/` (Vite library mode: a single self-contained ES module file, output to `../web/index.js`, putting `tokens.css` into the Shadow DOM with `?inline`). The host-side mounting, the `AbHost` implementation and the error boundary are in part two.
- **The scope of `AbHost.api`**: a path not starting with `/` is relative to `/api/v1/plugins/<id>/`; host APIs starting with `/api/v1/` allow GET only (the "public read-only API" of section 3.8). The interface shape is provisional and may change during 4.0.

### Adjustments during implementation (P6 part two: WebUI host and example plugin)

- **`PluginSlot` (`components/plugin-slot.vue`)** is the host component shared by all five slots: it imports the module (`services/plugin-loader.ts`, the same URL is imported only once, failures are not cached), confirms the custom element is defined, creates the element, sets `host` and `context` first, then inserts it into a Shadow DOM wrapper created by the host itself. The wrapper isolates the host's global styles and injects `tokens.css`, so plugins without a build step (such as the built-in `hardlink`) can use the `--ab-*` variables directly; plugins built with the Vite template still include another copy in their own Shadow DOM, with the same values. When `context` changes the element is rebuilt, so components do not need to watch it.
- **The `AbHost` implementation** (`services/plugin-host.ts`, dependencies injected by `hooks/usePluginHostDeps.ts`, test doubles in tests): paths are parsed with `new URL()` before judging, and `..`, `%2e%2e`, `//host` and full URLs all count as out of bounds; a path not starting with `/` is relative to `/api/v1/plugins/<id>/`, and host APIs starting with `/api/v1/` allow GET only (including other plugins' GET routes, treated as public read-only). This is a guard against misuse, not a security boundary (components share the main site's origin). Requests use `silent: true`, leaving error messages to the plugin; `locale` maps the WebUI's `en` to `en-US`; `theme.mode` and `theme.tokens` are getters that read live values with light/dark changes; `i18n.t` only translates host copy and returns the key when missing. The interface shape is unchanged; only the documentation of `events.on` was added.
- **Events: SSE gains a `bus` frame** (backend `api/events.py`). Each SSE connection subscribes to `*` on the bus: `inbox.changed` still drives the `notification` frame, and other events are forwarded as `{"kind": ..., "payload": {...}}` (`dataclasses.asdict`, non-serializable fields converted to strings), with at most 200 frames queued per connection; events published while a connection is reconnecting are not resent. `host.events.on(kind, cb)` only subscribes to bus events and the callback receives `payload`; snapshot frames such as `status` / `downloader` are not exposed to plugins.
- **The error boundary attributes by plugin, not by element**: errors thrown in custom element callbacks, event handlers and Promises do not return to the host via `append`; they only become `window` `error` / `unhandledrejection`. The host attributes them to a plugin by script address (`/plugins/<id>/web/`), and all slots the plugin had mounted at that moment show "plugin component failed to load" together, leaving other plugins and the page unaffected; there is no retry button, and reopening the page imports again.
- **Slot positions**: `settings.section` is appended at the end of the settings page section list (visible in the sidebar and search; `groups: []` does not take part in global saving); `bangumi.detail.tab` is an `ab-segmented` tab in the bangumi edit dialog (appears only when there are plugin tabs; "rule" is the original form); `bangumi.card.action` is an action bar below the card title rather than an `ab-menu` dropdown, because the plugin element renders itself and is not a label / handler menu item, and clicking it does not trigger card editing; `dashboard.widget` is in a grid at the top of the bangumi list page; `page` adds an entry in the sidebar (`Puzzle` icon, before settings) and the route `/plugins/:id`, with the page title taken from the manifest title. **The mobile bottom navigation did not get a plugin page entry** (not enough room), so on phones only direct address access works.
- **P4 leftover (a): config forms of disabled plugins**. In `start()` and `apply_settings()`, `PluginManager._probe_schemas()` imports the code of built-in plugins and plugins with `allow_unsigned` on to get `config_model` and immediately `unload()`s (no `setup`, no extension registration); an import failure is recorded as no schema and logged, and the reason is reported on enable. An unsigned plugin without `allow_unsigned` still executes no code and has an empty schema. So configuration can be filled and saved before the first enable (the validation of `PUT /plugins/<id>` works too).
- **P4 leftover (b): forms for arrays of objects**. For an `array` field whose elements are objects, `schemaFields()` gives `kind: 'objects'` and `itemFields`, and `PluginSchemaForm` renders each row recursively and offers "add row / delete"; a new row only carries fields with defaults, required fields are left empty, and backend validation returns 422 (the UI only shows the unified save-failure message).
- **P4 leftover (c): the backfill button is provided by the `hardlink` plugin itself**, i.e. the `settings.section` element `ab-plugin-hardlink-backfill` (`web/index.js`, native ES module without a build), which calls the plugin's own `POST /backfill` and shows the four counts. This also verifies that a built-in plugin can ship a frontend; no host button is used.
- **Example plugin `examples/plugins/manual-pick/`** (not in the Docker image; the README says to copy it into `config/plugins/local/`): a `bangumi.detail.tab` element lists the rule's torrents through the host's read-only API, the choice is stored in the plugin KV via the plugin's own `PUT /picks/<bangumi_id>` and publishes a `manual-pick.picked` event, and an open detail page refreshes via `host.events.on`. SDK 0.x has no interface to "make the downloader download a given torrent", so the plugin only records the choice and triggers no download.
- **Verification**: besides vitest / pytest, it was run with `vite preview` (with CSP) plus a real backend in headless system Chrome: the detail page tab lists torrents and selects one, the choice refreshes via the SSE `bus` frame, the settings page backfill button returns counts, the `page` / `bangumi.card.action` slots work, crashes and undefined elements show the failure message, and the page reported no CSP violations.
- Pitfall: UnoCSS attributify treats `` `[plugin:${id}]` `` in source code as a style rule and fails the build; do not write logs in `plugin-slot.vue` that way.

### Adjustments during implementation (P6 review fixes)

- **Secret field masking covers nested structures** (`module/plugin/secrets.py`): `mask_options` / `restore_options` recurse along the JSON Schema (`$ref`, `anyOf` / `oneOf`, objects, array `items`, dict `additionalProperties`), so `secret_field()` in rows of object arrays is masked too. Without a schema all strings are still treated as secrets, now also recursively. `secret_keys()` had no other callers and was removed; `/config/update` now uses the return value.
- **Array rows have no stable id, so restore matches saved rows by "same content after masking"**: deleting or swapping rows does not mix up passwords. When a row's content was also changed, it is matched by position if the row count is unchanged; if the count changed it cannot be determined, so the masked field is discarded (the password is left empty, handled by plugin validation or user re-entry) rather than taking another row's password.
- **The schema of disabled plugins is re-read after every rediscovery** (`_probe_schemas`): the form updates after a plugin directory upgrade, and a first import failure is no longer cached forever as "no schema". The cost is that every `apply_settings` re-imports disabled trusted plugins once.
- **A custom element name belongs to its plugin**: the manifest requires `element` to be `ab-plugin-<id>` or to start with `ab-plugin-<id>-`. When ids contain hyphens the namespaces overlap (the prefix of `foo` also matches `ab-plugin-foo-bar`), so `PluginManager.ui_slots()` attributes it to the longest id among all discovered plugins, and other declarations are ignored with a warning logged on rediscovery.
- **The frontend checks elements by definer** (`services/plugin-loader.ts`): the loader wraps `customElements.define` and records which plugin defined each name from the nearest `/plugins/<id>/web/` script address in the call stack; when a slot finds that the element was defined by another plugin, it refuses to instantiate it and shows the failure message. So even if a plugin defines another's element name first in its own module, it cannot get the `host` of another's slot. Attribution relies on browser call stacks carrying script addresses (all three major engines do); elements not defined by plugin scripts (unknown definer) are not blocked.

### Adjustments during implementation (P7 part one: SDK packaging, command line, contract suites and signed catalog)

SDK packaging and manifest:

- **The `autobangumi-sdk` wheel**: `backend/sdk/pyproject.toml` uses setuptools with `package-dir` pointing to `../src`, packages only `ab_sdk`, and takes the version from `ab_sdk.SDK_VERSION`. Dependencies are pydantic, httpx, packaging; the optional `test` dependency is pytest. Build command: `uv build --wheel backend/sdk`. The backend's `dev` dependency group installs it in editable mode (`tool.uv.sources`), so `uv run ab-plugin` works. Production dependencies are unchanged: Docker's `uv sync --frozen --no-dev` does not need the `sdk/` directory (verified with a directory containing only `pyproject.toml` and `uv.lock`). The `revision` of `uv.lock` stays at 3, because the uv in Docker is older.
- **Manifest parsing moves into `ab_sdk.manifest`**: shared by `ab-plugin` and the host, so plugin authors need not install the host. `module.plugin.manifest` only re-exports. `local` is added to the reserved ids (`config/plugins/local/` is the local plugin directory and would clash with the signed catalog's `config/plugins/<id>/`). The manifest gains an optional field `extension_points`, used only for display in the signed catalog; the host goes by actual registrations. `ab_sdk.manifest.check()` validates the manifest, the SDK version range, the entry module, frontend entry files and native extensions (`.so` / `.pyd` / `.dylib` / `.dll`); the loader, `ab-plugin` and the installer all use it or its `native_files()`.

`ab-plugin` command line (`ab_sdk/cli.py`, depends only on `ab_sdk`):

- **`new <id> [--kind rename|notifier|search]`**: generates `plugin.toml`, the package directory `<id with underscores>/__init__.py` (layout of section 2.2), `tests/test_contract.py`, a development-only `pyproject.toml` and a README. The generated contract test inherits the corresponding suite of `ab_sdk.testing`, and the test cases run once on each of the three skeletons. There is no `downloader` skeleton: a downloader plugin needs a real backend, and a skeleton that passes the contract right away would be meaningless.
- **`validate [path]`**: the result of `check()`; exit code 1 when there are problems.
- **`pack [path] [-o dist]`**: validates then packs. The zip content is at the zip root, like the `llm-plugins` packages. It excludes `tests/`, `pyproject.toml`, `uv.lock`, caches and `dist/`. File order and timestamps are fixed, so the same content yields the same sha256.
- **`dev [path] [--config-dir config]`**: symlinks to `<config-dir>/plugins/local/<id>` and writes `plugins.dev_mode`, `plugins.allow_unsigned` and `plugins.enabled.<id>` into the host config file (looking for `config_dev.json` first, then `config.json`). It refuses to run when the config file does not exist instead of creating an incomplete one: once the host sees a config file it no longer initializes from environment variables. A running AutoBangumi does not re-read the config file and needs one restart. It refuses when the same id is already linked elsewhere.

`dev_mode` file watching:

- New config item `plugins.dev_mode` (default `false`). When on, `PluginManager` computes every second (`watch_interval`) a file fingerprint (relative path, modification time, size, ignoring `__pycache__`) for "local plugins that should be running", and on change rediscovers and reloads the plugin. Plugins that failed to load last time are watched too, so they recover automatically once the source is fixed. The baseline is taken synchronously when the watch task is created, so changes between task creation and the first poll are not missed.
- New `PluginManager.reload(plugin_id)`: rediscovers, unloads and loads one plugin, ignoring the config snapshot. `apply_settings` only reloads when the config changes, so upgrading an installed plugin (config unchanged) needs it.
- Polling instead of `watchfiles`, to add no dependency; only the local directory source is watched, not pip packages, and newly appearing directories are not discovered (wait for the next `apply_settings` or a restart). `GET /api/v1/plugins` does not return `dev_mode` for now; the WebUI hint is left to part two.

Contract suites (`ab_sdk.testing`):

- `DownloaderContract`, `RenameStrategyContract`, `NotifierContract`, `SearchSiteContract`. Subclasses implement `create()`, and pytest collects the `test_*` in them. Test cases are synchronous (with `asyncio.run` inside) and do not require pytest-asyncio; `ab_sdk.testing` itself does not import pytest.
- `DownloaderContract` always checks structure (satisfies `CoreDownloaderClient`, declares `DownloaderCapabilities`, every declared capability has a corresponding method); behavior checks (login/logout, adding a torrent, querying a nonexistent torrent) run only when the subclass sets `behavioral = True`. In the host only `mock` has a usable backend, so `qbittorrent` and `aria2` only pass the structure checks.
- The contract object of `NotifierContract` is the SDK's `Notifier` (`send(NotificationMessage)`). Host built-in channels receive the whole config and a `Notification`, so tests wrap them in an adapter and replace the HTTP layer with a fixed-status-code stub; all 8 built-in channels thus verify "returns `False` without raising when the backend refuses".
- The host-side `test_provider_contracts.py` verifies `mock` / `qbittorrent` / `aria2`, `none` / `pn` / `advance` / `template` (built-in plugin `rename`), 8 notification channels and 4 default search sites. The search sites are not registered as `core` (they are the defaults of `search_provider.json`), so the suite constructs `SearchSite` directly from `DEFAULT_PROVIDER`. This adds the `RenameStrategyContract` postponed from P4.

Signed catalog source (generalizing the LLM installer):

- **Shared pipeline `SignedCatalogInstaller`** (`module/plugin/installer.py`): signature verification of catalog and packages, sha256, zip-slip protection, writing to `<root>/<id>/<version>/` and `installed.json`. Subclasses decide the release tag, the manifest format and the post-install refresh. `PluginInstaller` (general plugins) uses tag `plugins` and catalog schema 2, with entries containing `id`, `name`, `version`, `kind`, `extension_points`, `sdk`, `min_ab_version`, `asset`, `sha256`, `description`. The LLM installer (`module/llm_plugins/installer.py`) becomes a subclass of the same base class, with the tag still `llm-plugins` and the manifest still `plugin.json`, behavior and existing tests unchanged.
- **`module/llm_plugins/` was not removed as section 8.3 says**: the two released LLM plugins (`plugins/codex-chatgpt`, `plugins/github-copilot`) are still in the `plugin.json` + `LLMProviderAdapter` format; merging them requires rewriting them as `Plugin` + `llm_provider` Providers and republishing. That step is left to the release stage.
- **The loader gains a `catalog` source**: priority builtin > catalog > local > pip. a plugin counts only when the version directory pointed to by `config/plugins/<id>/installed.json` contains `plugin.toml`; the `local` directory, LLM plugins (only `plugin.json`) and broken pointers are all ignored. The `catalog` source is considered signed (`signed`) and is not subject to `allow_unsigned`.
- **Path safety**: the `id` is joined into file system paths. The general installer refuses, before any download, ids that do not match the id rule, reserved ones (`core`, `local`) and ones with the same name as a built-in plugin; uninstall only deletes directories that have `installed.json`, so `DELETE /plugins/local` will not delete the user's local plugins. After install, `check()` validates, the manifest's id and version must match the catalog entry, and the `sdk` range must include the current SDK version.
- **API**: `GET /api/v1/plugins/catalog` (catalog entries plus the locally installed version, 502 when the catalog is unreachable), `POST /api/v1/plugins/{id}/install`, `DELETE /api/v1/plugins/{id}`. A successful install writes `plugins.enabled.<id> = true` right away (the user clicked install, taken as consent to run it) and then calls `PluginManager.reload`; if required plugin config is missing it goes into the error state and recovers after the user fills the form, like built-in plugins. `/plugins/{id}/install` and `/plugins/catalog` are registered by the host before the dispatch route, so a plugin's own `api_router` cannot use `install` or `catalog` as a route path (a limit similar to P6's `web/`).
- **Release script** `scripts/build_plugin_catalog.py`: takes the zips of `ab-plugin pack` and outputs `catalog.json`, the zips and their `.sig` (ed25519, base64); the whole directory is uploaded to the release `plugins`. Tests run the installer on the script's output to guarantee that both ends use the same format. The release `plugins` itself and listing the first plugins are left to the release stage.

Old bark / wecom field aliases:

- The Bark channel no longer reads `token` (only `device_key`), and WeCom no longer reads `chat_id` (only `webhook_url`). **Removing them outright would silently break 3.3 configurations**, so the v3 → v4 migrator moves these two old fields into the new ones: the old value is taken when the new field is empty, and discarded when both exist (consistent with 3.x's `new field or old field`). WeCom's `token` (`key`) and the `token` / `chat_id` of other channels are untouched. Like the downloader fields, this step backs up `config.json.v3.bak`.

### Adjustments during implementation (P7 part two: example plugins, documentation and release attachments)

Example plugins (`examples/plugins/`, not in the Docker image):

- **6 examples**: `manual-pick` (P6), `webhook-on-event`, `custom-rss-site`, `template-rename`, `nfo-writer` and the unplanned `ntfy-notifier`. The design document requires "6 or more" and the task list only had 5; one `notifier` example was added so that the three contract suites (rename, notification, search site) each have a real implementation, and every extension point page of the docs has an example to point to.
- **Each example uses the `ab-plugin new` directory layout** (package directory, `tests/`, development-only `pyproject.toml`) and can run `uv run pytest` separately in its directory. `nfo-writer` replaces the originally planned `jellyfin-refresh`: media library refresh already has the built-in plugin `media-server-refresh`.
- **"Passing the contract suite" applies only to the three with a suite**: `template-rename` (`RenameStrategyContract`), `ntfy-notifier` (`NotifierContract`, including the backend-refusal case), `custom-rss-site` (`SearchSiteContract`). `webhook-on-event` and `nfo-writer` have no corresponding Provider suite and use `create_plugin` to write behavior tests. The contract suite immediately found a real defect in `ntfy-notifier` (with a title containing Chinese, httpx's `str` request headers only accept ASCII, so `send` raised `UnicodeEncodeError`), fixed by sending the headers as UTF-8 `bytes`.
- **`template-rename` does not use Jinja2**: the built-in `template` already uses Jinja2; third-party plugins cannot rely on the host shipping jinja2, so the example brings its own small `{field|filter:argument}` syntax and filter table (`pad`, `sanitize`, `short`, `upper`, `lower`). When a usable file name cannot be rendered it raises `RenameSkipped` instead of falling back to another naming.
- **CI**: `scripts/test_example_plugins.sh` runs `ab-plugin validate` and its own tests for each example (`-c <example>/pyproject.toml --rootdir <example>`, consistent with an author running them in the example directory), wired into the `test` job of `build.yml`. `backend/src/test/test_plugin_examples.py` has another host-side test: load all examples into a real `PluginManager` and assert that all become `active` and register the expected Providers and hooks. The file's original `manual-pick` case therefore now gets the state by id.

Documentation (`docs/dev/plugins.md` and `docs/dev/plugins/`, one each in Chinese / English / Japanese):

- `docs/dev/plugins.md` stays as the overview and navigation (the sidebar link is unchanged); the old 529-line content is split into pages under `plugins/`: core concepts, config forms, events, frontend slots, command line, signing and distribution, built-in plugins, examples, plus one page per extension point under `points/` (16 pages: `mcp_tool` and `mcp_resource` share one, every other point has its own). 25 files per language, and the sidebar is generated from a page table in `docs/.vitepress/config.ts`. `vitepress build` passes (including the dead link check).
- **Places in the old docs that did not match reality were corrected too**: the downloader is no longer `downloader.type` but `plugins.instances[].provider`; `hardlink`'s `path_map` now has an object array form; the backfill button is provided since P6; `file.renamed` / `torrent.organized` gain `downloader_id`.
- The signing and distribution page states truthfully that the WebUI's Settings → Plugins page **does not yet have** catalog browsing and install buttons (API only; the UI was added at the end of 4.0 and the docs rewritten accordingly), and that the listing process can only be performed by maintainers who hold the signing private key. "Open an issue to request listing" is a provisional convention written in the docs, with no corresponding automation.

Plugin author skill (`skills/autobangumi-plugin/`): `SKILL.md` (trigger description, workflow, extension point cheat sheet, error-prone rules) plus three files in `references/` (extension point details, testing / CLI / manifest, frontend). The content targets models, is in English, and shares its source with the docs without copying them verbatim.

Release wiring (the `release` job of `.github/workflows/build.yml`):

- Two new steps: `uv build --wheel backend/sdk --out-dir sdk-dist` and `zip -r autobangumi-plugin-skill-<version>.zip autobangumi-plugin` (zipped inside `skills/`, unpacking to an `autobangumi-plugin/` directory). The `files` of `softprops/action-gh-release` gain `sdk-dist/*.whl` and that zip. The wheel version is `ab_sdk.SDK_VERSION` (currently 0.5.0), not the version of the release tag.
- **The premise that "today only stable versions can create a release" does not hold**: `scripts/classify_release.py` already outputs `release=1`, `dev=1` for beta tags, the `release` job sets `prerelease` to true when `dev == 1`, and there are tests for the classification result. So neither the classification script nor the Docker tags were changed (beta still pushes `<version>` and `dev-latest`). A new test reads `build.yml` and asserts that the release job has the pre-release flag and the two new attachments, and that the skill files exist.
- Validation: `uvx check-jsonschema --builtin-schema vendor.github-workflows` passes; `actionlint` only reports SC2086 hints on existing steps (present before this change).
- **Not verified**: wheel build and release upload run in CI only on a real tag push; locally only `uv build --wheel backend/sdk` (part one), YAML syntax and the tests above were verified.

### Adjustments during implementation (P7 review fixes)

- **The native extension scan and file watching skip tooling directories**: `native_files()` used to walk the whole plugin directory, so the `.venv` that `uv run pytest` creates inside a plugin directory (with the `.so` of `pydantic_core`) made `validate` / `pack` / `dev` and the host loader all report "contains native extensions", and the `dev_mode` fingerprint polling walked `.venv` every second. `ab_sdk.manifest.TOOLING_DIRS` (`__pycache__`, `.git`, `.venv`, `dist`, `node_modules`, various caches) is now shared by the native extension scan, `pack` and the file fingerprint; `pack` additionally excludes `tests`.
- **The v3 migration no longer treats `null` as an old field**: `Settings.save()` always writes Bark's `token` and WeCom's `chat_id` back as `null`, so `old in provider` was true on every start, adding a `config.json.v3.bak.N` and rewriting the config each time. Migration now happens only when the old field has a value.
- **Two isolations for general plugins and LLM plugins sharing `config/plugins/<id>/`**: the LLM registry scan skips directories whose version directory is a `plugin.toml` one (before, it logged a `Skipping broken plugin` warning on every listing); the general installer's uninstall requires the version directory pointed to by `installed.json` to contain `plugin.toml`, so `DELETE /plugins/{id}` can no longer delete an LLM plugin (its credential cleanup is in the LLM installer and will not be skipped).
- **The online update bundle carries `ab_sdk` (option 2 in the PR description)**. `build.yml` packs `backend/src/ab_sdk` into the bundle and sets `min_image_version` to `4.0.0-beta.1`; `boot_overlay.py` requires a verified bundle to contain both the `module` and `ab_sdk` trees, swaps `/app/ab_sdk` first and then `/app/module`, and does not apply it if either is missing. A released 3.3 image picks the latest pre-release on the beta channel, but the 3.3 updater checks `min_image_version` when applying (same code as 4.0, covered by existing tests), does not keep the bundle after refusing, and so 3.3's `boot_overlay` never applies it. The two replacements are not one transaction: if `ab_sdk` is swapped and `module` fails, the new SDK and the old module remain.

Plugin catalog UI (4.0 finishing):

- A "plugin catalog" area is added at the bottom of the Settings → Plugins card: `GET /plugins/catalog` is requested only when "browse catalog" is clicked (it needs GitHub access, so it is not requested when the settings page opens), with `silent`; on failure the backend's reason is shown inside the area with a refresh to retry, without a global toast. Each entry shows "install", "update" or "installed" according to the locally installed version; install and update use the same endpoint, and on success the returned plugin list refreshes the card, along with the Provider dropdowns and frontend slots (same as enable/disable).
- Installed plugin cards show a "signed" or "unsigned" badge. The "uninstall" button appears only on plugins whose source is `catalog`, and goes through a danger confirmation dialog. This is the same condition as the backend's uninstall prerequisite: the loader only marks as `catalog` plugins whose `installed.json` points to a version directory containing `plugin.toml`, and the uninstall endpoint only accepts such directories. LLM provider plugins are not in `GET /plugins` and are still installed and uninstalled in the LLM settings. Catalog plugins are considered signed, independent of `allow_unsigned`, and the help text on the UI says so.
- Fixes: the frontend type `PluginInfo.source` lacked `catalog`, and both languages lacked `source_catalog`, so a catalog-installed plugin showed an untranslated key on its card.
- Version comparison only checks whether "the installed version equals the catalog version"; when not equal it shows "update", even if the catalog version is lower. The UI does not check `min_ab_version` in advance; the reason comes from the install endpoint's 400.

Not done (listed in part one and not done in this part either):

- **Plugin management page** (the catalog part is now added, see the next section): there is still no `dev_mode` hint, and `GET /plugins` still does not return `dev_mode`.
- **Template repository** (a separate GitHub repository with a frontend template): the frontend template is in `webui/packages/plugin-ui/template/`, `ab-plugin new` covers the backend skeletons, and no separate repository was created.
- **The scaffolded `pyproject.toml` depends on `autobangumi-sdk`** but has no uv source: independent authors can only `uv run pytest` once the wheel is on a release. The getting-started steps in the docs work around it with `uv tool install` of a local wheel file.

### Adjustments during implementation (final)

The finishing stage before 4.0.0-beta.1 (branch `refactor/4.0-final`, stacked on P7). The details of each item are already written in the entries of the corresponding stages above; only the summary list follows:

- **P7 leftovers**: the online update bundle carries `ab_sdk`, with `min_image_version` `4.0.0-beta.1`; when deleting a rule while the downloader is unavailable, the rule and torrent rows are kept and 500 is returned to wait for a retry; the aria2 gid mapping is separated per instance (database migration v27, primary key changed to `(downloader_id, gid)`, `DownloaderConnection` gains `instance_id`); Settings → Plugins gains browsing, install, update and uninstall of the signed catalog.
- **Plugin runtime and installer**: both installers share id validation and the uninstall ownership check (LLM uninstall can no longer delete general plugin directories and returns 400 when not installed); manifest decode failures and pip entry point import failures are reported as load failures; `setup()` failure or timeout calls `teardown`, registration stage failures do not; a subscriber success resets the circuit breaker count; after a failed plugin is disabled its status shows `disabled`; an expired circuit breaker no longer disables the new instance after a reload; `build_plugin_catalog.py` defaults `min_ab_version` to `4.0.0-beta.1`.
- **Upgrade and configuration**: the setup wizard writes Bark / WeCom credentials into `device_key` / `webhook_url`; the `data.json` check moves before the first start, and without `version.info`, 3.0 data is recognized by whether the database has an `rssitem` table, requiring an upgrade to 3.1.x first; the refusal message says to restore `config.json.v3.bak` first; when config migration fails, the backup is moved back to the original file, so a restart loop no longer piles up `.v3.bak.N`.
- **Multiple downloaders**: updating a rule first matches torrents on all instances, and changes nothing if any instance is unavailable; WebUI torrent batch operations summarize results per instance with `downloader id:hash` as the selection key, and the downloader page judges emptiness by any configured instance.
- **Organize pipeline**: `conflict_policy` and `media_files` plugins are called through the circuit breaker and fall back to the host implementation on failure; `torrent.organized` is not published when an unregistered rename strategy is handled as `none`; torrents with `ab:renamed` re-publish `torrent.organized` once per process (hard link backfills once after a restart); hard link no longer recreates files the user deleted (`backfill` still restores them); a new internal event `hardlink.linked` lets media library refresh run again after hard link has placed the files, and events arriving during a refresh request trigger another refresh.
- **Secret fields**: masking also applies when the marker is on the outer level of `anyOf` / `$ref` or on a container (`list` / `dict` / nested model); `/config/get` treats all undeclared fields of plugin notification channels as secrets and restores by identity. Known limitation: two channel rows of the same plugin type that differ only in these fields have the same identity, and adding or removing rows returns 400 asking for re-entry.
- **WebUI plugin card**: refresh `allow_unsigned` after saving; rebuild only plugin drafts whose server config changed; integer enum dropdowns keep the numeric type.
- **Cleanup** (net −24 lines): removed 13 entries no longer needed from the vulture allowlist; `ab-plugin` reuses `ab_sdk.manifest.ID_RE`; removed the frontend `OpenAIModel` / `OpenAIType`; corrected comments and docstrings describing old behavior.

## 1. Background and goals

The only real runtime plugin system AB has today is for **LLM providers**: signed download, directory loading, lazy import, hot reload.
All other customizable behavior is static dicts, `if/elif` or `Literal`s in the configuration.

| Existing extension point | Current state | Selection |
|---|---|---|
| LLM providers | `BUILTIN` + `PRESET_ADAPTERS` + signed plugins in `config/plugins` | `llm.provider` |
| Notification | static `PROVIDER_REGISTRY` dict | `notification.providers[].type` |
| Downloader | if/elif at `download_client.py:150` (qb/aria2/mock) | `downloader.type` |
| Search sites | `config/search_provider.json` data | site key |
| Metadata (mikan/tmdb) | if/elif in `rss/analyser.py` | `RSSItem.parser` |
| Title parsing engine | if/else in `selector.py` | `rss_parser.engine` |
| Rename method | if/elif at `renamer.py:132` | `bangumi_manage.rename_method` |
| Revision conflict policy | inlined at `renamer.py:1459` | `revision_conflict_policy` |
| Scheduled tasks | fixed list in `AppContext.build()` | not configurable |
| System events | closed `SystemEvent` Union | not extensible |
| MCP tools / resources | static list + if/elif | not extensible |

What users want to customize, such as a custom rename format, an include filter, hard linking or Jellyfin refresh after import, private RSS sites or new downloaders, currently requires forking and editing the source.

**Goals**

1. Every behavior that "users may want to replace or add to" becomes an **extension point**, and the built-in implementations are plugins themselves (bootstrapping / dogfooding).
2. Offer a **stable, versioned plugin SDK** (`ab_sdk`) decoupled from the internal implementation. Internal refactors should not break third-party plugins.
3. Plugins can declare a configuration schema and the WebUI **renders the config form automatically** without frontend changes; a frontend component can be provided when a custom interface is needed (section 3.8).
4. A plugin crash or timeout **does not take down the main flow**: isolation, circuit breaking, auto disable.
5. Use the major version window to **clean up dead code and the 3.x compatibility layer** (see section 8).

**Non-goals**

- No process-level sandbox. Plugins run in the same process with the same permissions as AB; trust relies on the "signed catalog + user explicitly allowing local plugins".
- The external API semantics of qB/aria2 are not changed.

## 2. Core concepts

### 2.1 Two kinds of extension: Provider and Hook

| Kind | Semantics | Examples |
|---|---|---|
| **Provider (slot)** | One selectable implementation of a capability, chosen by id | downloader, rename strategy, metadata source, title parsing engine |
| **Hook** | Inserts logic at a point of the pipeline; can be multiple, chained by priority | torrent filter, post-import processing, event subscription |

Hooks are further divided into three kinds:

- A **Filter hook** returns `accept / reject(reason)`; any reject short-circuits.
- A **Transform hook** receives and returns a modified context, used to rewrite titles or paths.
- An **Observer hook** only subscribes to events (`@subscribe`), runs asynchronously, and failures do not affect the main flow.

### 2.2 Plugin package structure

```
my-plugin/
├── plugin.toml          # manifest
├── my_plugin/
│   ├── __init__.py      # exports the Plugin subclass
│   └── ...
└── README.md
```

```toml
# plugin.toml
[plugin]
id = "hardlink-organizer"        # globally unique, [a-z0-9-]
name = "Hardlink organizer"
version = "1.2.0"
sdk = ">=4.0,<5"                 # required ab_sdk version range (replaces min_ab_version)
entry = "my_plugin:HardlinkPlugin"
authors = ["..."]
description = "..."

[plugin.requires]
python = []                      # extra pip deps (only pip/dev mode may, see 2.4)
permissions = ["fs.write", "downloader.read"]   # declared, shown to the user, see 6.2
```

### 2.3 Plugin entry point: one class registers several extensions

```python
from ab_sdk import Plugin, Verdict, hook, provider, subscribe
from ab_sdk.rename import RenameStrategy, RenameInput   # provided by P4
from ab_sdk.events import FileRenamed                   # provided by P4
from pydantic import BaseModel

class Config(BaseModel):
    target_root: str = "/media/anime"
    mode: Literal["hardlink", "symlink", "copy"] = "hardlink"

class HardlinkPlugin(Plugin):
    config_model = Config                     # WebUI form is generated; self.ctx.config is the validated instance

    async def setup(self): ...                # lifecycle: rebuilt after load / config change
    async def teardown(self): ...

    @subscribe("file.renamed")                # Observer: event subscription, own queue, async
    async def link(self, event: FileRenamed): ...

    @hook("torrent.filter", priority=50)      # Filter / Transform: must be a host-declared point
    def only_hevc(self, torrent, release) -> Verdict: ...

    @provider("rename_strategy", id="jellyfin-style")   # Provider: factory returns the impl
    def jellyfin(self) -> RenameStrategy:
        return JellyfinRename(self.ctx.config)
```

Observers use a separate `@subscribe` rather than `@hook`: `@hook` only accepts declared filter / transform extension points, so a misspelled name raises "unknown extension point" at load time instead of silently becoming a subscription that never receives events.

pluggy is not used: it is a synchronous model, while AB is fully async and needs typed contexts and timeout control.
A small in-house typed registry is used, implemented in `module/plugin/registry.py`.

### 2.4 Plugin sources and discovery

In priority order, highest first:

1. **Built-in**: `module/plugins/builtin/<id>/`, shipped with the image, cannot be uninstalled but can be disabled.
2. **Signed catalog**: generalizes the existing `llm_plugins/installer.py`.
   - The catalog tag changes from `llm-plugins` to `plugins`, and `catalog.json` gains `kind` / `extension_points` fields.
   - Keep ed25519 signatures, sha256, zip-slip protection, the version pointer `installed.json`, and hot loading with versioned module names.
3. **Local directory**: `config/plugins/local/<id>/`, for user development.
   - Off by default. Requires `plugins.allow_unsigned = true`.
   - The WebUI shows an "unsigned" warning.
   - With development mode (`plugins.dev_mode`) on, file changes are watched and hot reloaded automatically.
4. **pip entry point**: `[project.entry-points."autobangumi.plugins"]`.
   - For non-Docker deployments and local testing by plugin authors.
   - Dependencies are handled by the user's pip environment; AB only validates the `sdk` version range.

**Dependency rules** (apply to both the signed catalog and local directory sources):

- A plugin can bundle pure Python dependencies in a `vendor/` directory. At load time `vendor/` is inserted into the module search path under a plugin-private prefix, to avoid conflicts with same-named packages of the host or other plugins.
- C extensions are forbidden. Both `ab-plugin validate` and the installer must reject `.so` / `.pyd` files.
- No pip install at runtime: the Docker image stays immutable and the attack surface is not enlarged.
- Existing host dependencies (httpx, pydantic, Jinja2, etc.) are listed as "directly usable" in the SDK docs and guaranteed to exist for the SDK major version.

An id can come from only one source; on conflict the higher priority wins and a warning is raised.

## 3. Extension point list

Interface signatures are SDK drafts. The "current state" column gives the code to extract (relative to `backend/src/module/`).

### 3.1 Source / fetch

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `feed_source` | Provider | `fetch(feed: FeedConfig) -> list[RawItem]` | `network/request_contents.py:15` + `network/site/mikan.py:6` (the only generic RSS parsing) |
| `search_provider` | Provider | `build_query(keywords) -> FeedConfig`; `parse(...)` | data in `conf/search_provider.py` + `searcher/provider.py` |
| `http.request` | Transform hook | modify request headers, cookies, UA, for private sites or PT | UA hard-coded at `network/request_url.py:112` |

`feed_source` is selected by `FeedConfig.source` (replacing the currently muddled semantics of `RSSItem.parser`), default `rss2`.
Built in are `rss2`, `mikan`, `dmhy`, `nyaa`, `anibt`: the first is the generic implementation, the others handle site-specific fields (homepage, release group, size).
The search site JSON configuration stays, as the configuration of the `generic-search` built-in plugin.

### 3.2 Parse

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `title_parser` | Provider | `parse(raw: str) -> ParsedRelease \| None` | `parser/analyser/selector.py` (classic / tokenizer) |
| `title.parsed` | Transform hook | correct `ParsedRelease` (subtitle group aliases, season correction rules) | none |
| `llm_provider` | Provider | the existing `LLMProviderAdapter` moves into the SDK as is | `parser/analyser/providers/` |
| `file_parser` | Provider | `parse(path, ctx) -> EpisodeFile \| SubtitleFile` | `parser/analyser/torrent_parser.py` (`RULES`, `SUBTITLE_LANG`) |
| `admission_policy` | Provider | `target(release) -> bangumi \| movie \| None` | `parser/release_policy.py:53` |

The LLM `primary` / `fallback` orchestration becomes a kind of **composition** of `title_parser`: a built-in `chain` parser tries several parsers in the configured order.
The `ParserEngine` Literal becomes a registry id.

### 3.3 Match / filter / decide

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `torrent.filter` | Filter hook | `accept(torrent, release, bangumi) -> Verdict` | `rss/engine.py:165` (only an exclude regex) |
| `bangumi_matcher` | Provider | `match(torrent, release, rules) -> Bangumi \| None` | `database/bangumi.py:151` |
| `release_ranker` | Provider | `score(release, bangumi) -> tuple` | `rss/engine.py:44` + `_select_preference_skips` |
| `rule.created` | Transform hook | modify or reject a new bangumi rule before it is stored | `rss/analyser.py:108` + `database/bangumi.py:106` |

The built-in `torrent.filter` is split into three: `exclude-regex` (existing behavior), new `include-regex`, new `size-limit`.
All can be overridden per subscription. Per-subscription configuration hangs on a new column `Bangumi.plugin_options: JSON`.

### 3.4 Metadata (enrich)

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `metadata_provider` | Provider (chainable) | `enrich(item, hint) -> MetadataPatch` | if/elif at `rss/analyser.py:25-97`; `mikan_parser.py`, `tmdb_parser.py` |
| `calendar_provider` | Provider | `fetch() -> list[CalendarItem]`; `match(bangumi, items)` | `parser/analyser/bgm_calendar.py` |
| `offset_advisor` | Provider | `suggest(bangumi, info, latest_ep) -> OffsetSuggestion \| None` | `parser/analyser/offset_detector.py` |
| `poster_provider` | Provider | `fetch(bangumi) -> bytes \| url` | scattered across mikan / tmdb |

`metadata_provider` runs as a chain, the previous result passed to the next as a hint, e.g. mikan first, then tmdb to fill in year and poster.
Plugins for Bangumi.tv, AniList and others can follow.
TMDB constants (genre 16, `w780`, `gap_months=6`) move into plugin configuration.

### 3.5 Download

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `downloader` | Provider | the existing `DownloaderClient` Protocol + `DownloaderCapabilities` | `downloader/download_client.py:150` |
| `save_path` | Provider | `save_path(item) -> str`; `parse_save_path(path) -> (name, season)` | `downloader/path.py:91`, `:54` |
| `torrent.adding` | Transform hook | modify category, tag, save_path, paused state | `download_client.py:424` (hard-coded `"Bangumi"`, `ab:<id>`) |

**Downloader selection per subscription**: downloaders become **multi-instance**.

- Several downloader instances can be configured in `plugins.instances` (e.g. `qb-main`, `aria2-nas`), one of which is set as default.
- `Bangumi` and `Movie` gain a `downloader_id` column. Empty means the default instance. RSS subscriptions can set a default downloader too, inherited by new rules.
- The `torrent` table records the `downloader_id` actually used, and rename, torrent deletion and offset lookup route by it.
- The organize pipeline pulls completed torrents **instance by instance**. When one instance is unavailable only it is skipped, and a `DownloaderUnavailable(instance)` event is published.
- The semantics of the existing `ab:<id>` tag and `Bangumi` category are unchanged, independent within each instance.
- `_client_cache` changes from "a single settings key" to caching by instance id. Credential latches and reference counting are isolated per instance too.

The downloader factory is unified as `create(config: PluginConfig) -> DownloaderClient`.
This removes the inconsistent constructor parameters between backends.
Cache, reference counting and credential latch stay in the facade, independent of the concrete backend.

### 3.6 Organize / rename

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `rename_strategy` | Provider | `target_name(f: RenameInput) -> str` | `manager/renamer.py:113-167` |
| `media_files` | Provider | `classify(path) -> media \| subtitle \| ignore` | `downloader/path.py:22` (only mp4/mkv/ass/srt), `is_ep` depth ≤ 2 |
| `conflict_policy` | Provider | `decide(owner, incoming, files) -> hold \| replace` | `manager/revision_policy.py` + `renamer.py:1441` |
| `file.renamed` | Observer hook | `(bangumi, old_path, new_path, file_kind)` | none |
| `torrent.organized` | Observer hook | the whole torrent has been processed | none |

The built-in `rename_strategy` includes `pn`, `advance`, `none`, and adds `template`:
::: v-pre
- `template` uses a sandboxed Jinja2 template, e.g. `{{ title }} - S{{ season|pad(2) }}E{{ episode|pad(2) }}`. The project already depends on Jinja2, which covers 80% of customization needs.
:::
- Subtitles are no longer parallel `subtitle_*` methods but `RenameInput.kind`.
- Remove the deprecated `normal`.

`file.renamed` is the biggest new value: it can drive hard links, NFO, Jellyfin/Plex/Emby refresh, rclone upload.
A built-in `media-server-refresh` example plugin comes first.

`renamer.py` has 1856 lines; this is the opportunity to split it into:
- orchestration (pull the list, look up offset, call the strategy)
- strategies (plugins)
- the revision replacement transaction (`manager/revision_saga.py`)

### 3.7 Notification / events

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `notifier` | Provider (multi-instance) | `send(message: RenderedMessage)`; `test()` | `notification/providers/*` + static `PROVIDER_REGISTRY` |
| `message_template` | Transform hook | render title / body by event type | `notification/base.py:89` (only 4 variables) |
| any event | Observer hook | see 4.2 | — |

The `NotificationProvider` configuration changes from "a large union of all fields" to each plugin's own `config_model`.

### 3.8 Frontend components (WebUI extension)

The approach is **Web Components**, not iframes. Reason: the plugin backend already runs in the same process with the same trust level as AB, so iframe isolation brings limited security benefit at high cost for theming, sizing and communication.

- A plugin can provide built ES modules in a `web/` directory, defining custom elements (e.g. `<ab-plugin-manual-pick>`) in them. The host serves these files via `/api/v1/plugins/<id>/web/<file>`, with authentication required.
- The manifest declares the slots:

  ```toml
  [[plugin.ui]]
  slot = "bangumi.detail.tab"    # tab on the bangumi detail page
  element = "ab-plugin-manual-pick"
  entry = "web/index.js"
  title = { zh-CN = "手动选种", en-US = "Manual pick" }
  ```

- Initial slots:
  - `settings.section`: a settings page section, replacing or supplementing the JSON Schema form
  - `bangumi.detail.tab`: a tab on the bangumi detail page
  - `bangumi.card.action`: the bangumi card action menu
  - `page`: a standalone page in the sidebar, route `/plugins/<id>`
  - `dashboard.widget`: a home page widget
- **Host bridge**: components interact with the host only through the injected `host` object, never using the global axios or store directly.

  ```ts
  interface AbHost {
    pluginId: string
    api: { get, post, put, delete }   // auth added; limited to the /api/v1/plugins/<id>/ prefix and public read-only APIs
    i18n: { locale: string; t(key: string): string }
    theme: { mode: 'light' | 'dark'; tokens: Record<string, string> }  // CSS variables
    toast(msg: string, kind?: 'info' | 'error'): void
    events: { on(kind: string, cb): () => void }  // subscribe to the SSE event bus
  }
  ```

- Components render with Shadow DOM, and the theme is passed down through CSS variables.
- Load failures or thrown errors are caught by the host's error boundary: only "plugin component failed to load" is shown and the rest of the page is unaffected.
- Security:
  - Components run in the main site's origin, equivalent to being able to run arbitrary JS. Signed catalog plugins are signed with the package; local plugins remain gated by `allow_unsigned`.
  - UI assets are read only from the plugin directory, and CSP forbids remote scripts.
- Provide an `@autobangumi/plugin-ui` npm package: `AbHost` type definitions, theme CSS variables, base styles and a Vite library mode template.

### 3.9 Scheduling / API / MCP

| Extension point | Type | Interface | Current state |
|---|---|---|---|
| `scheduled_task` | Provider | `ScheduledTask(name, interval(), enabled(), run(ctx))` | fixed list at `core/context.py:116`; interval constants at `:50` |
| `api_router` | Provider | returns an `APIRouter`, mounted at `/api/v1/plugins/<id>/` | static include in `api/__init__.py` |
| `mcp_tool` / `mcp_resource` | Provider | `Tool` definition + handler | if/elif at `mcp/tools.py:216`, `mcp/resources.py:56` |

The existing rss / rename / offset_scan / calendar / update_check are all registered as built-in `scheduled_task`s.
Intervals are configurable, fixing the problem that "6h / 24h cannot be changed".
New built-in `metadata_refresh` task: `refresh_metadata` can currently only be triggered through the API.

## 4. Runtime architecture

### 4.1 Module layout

```
backend/src/
├── ab_sdk/                  # stable public API (only types, Protocols, base classes, decorators, events)
│   ├── __init__.py          # Plugin, hook, provider, PluginContext
│   ├── models.py            # ParsedRelease, Bangumi(read-only view), RawItem, ...
│   ├── events.py
│   ├── source.py / parse.py / match.py / download.py / rename.py / notify.py ...
│   └── testing.py           # FakeContext, contract test suites
└── module/
    ├── plugin/              # runtime: discovery, loading, registry, lifecycle, isolation
    │   ├── manifest.py
    │   ├── loader.py        # generalized from llm_plugins/loader.py
    │   ├── installer.py     # generalized from llm_plugins/installer.py
    │   ├── registry.py      # ExtensionRegistry: providers + hooks
    │   ├── runner.py        # calls hooks: priority, timeout, circuit breaker
    │   ├── bus.py           # EventBus
    │   └── config.py        # plugin config storage + JSON Schema
    ├── plugins/builtin/     # all built-in implementations (qb, aria2, tmdb, mikan, pn, telegram ...)
    └── pipeline/            # pipeline orchestration (only calls extension points, no concrete policy)
        ├── ingest.py        # Source → Parse → Match → Download
        └── organize.py      # completed torrent → classify → rename → post-process
```

The **dependency direction** is `ab_sdk` ← `module.plugins.*` ← `module.pipeline` ← `module.api/core`.
`ab_sdk` must not import `module.*`. This is enforced with an import-linter architecture test, matching the "architecture tests" proposed in the 07-09 design document.

### 4.2 Event bus

Replaces the closed `SystemEvent` Union and the pattern of producers returning event lists:

```python
bus.publish(TorrentAdded(bangumi_id=..., name=...))
```

- Events are frozen dataclasses in `ab_sdk.events`, keeping the existing `kind / severity / once / dedup_key / describe`. Plugins can define and publish their own events, prefixed with `<plugin-id>.`.
- Subscribers include: the notification manager (replacing `send_event`), inbox records, SSE push (replacing the 1s polling + `inbox_revision` of `api/events.py`), plugin observer hooks.
- Delivery is an `asyncio` queue + one task per subscriber; exceptions and timeouts of a single subscriber are isolated.
- New events: `feed.fetched`, `torrent.added`, `torrent.completed`, `file.renamed`, `rule.created`, `rule.archived`, `settings.reloaded`.

### 4.3 PluginContext (what a plugin can see)

Plugins access the host **only** through `ctx` and do not import `module.*`:

```python
class PluginContext(Protocol):
    plugin_id: str
    config: BaseModel                         # validated plugin config
    log: logging.Logger                       # prefix [plugin:<id>]
    http: HttpClient                          # shared proxy / UA / retry
    bus: EventBus
    kv: KeyValueStore                         # plugin-private persistence (plugin_kv table)
    secrets: SecretStore                      # generalized from the llm CredentialStore
    data_dir: Path                            # config/plugin-data/<id>/
    bangumi: BangumiReadAPI                   # read-only queries + limited writes
    downloader: DownloaderFacade
```

Database sessions are **not exposed** to plugins: following the "session per operation" convention, plugins should not hold ORM objects either.

### 4.4 Configuration

```jsonc
// config.json
{
  "plugins": {
    "allow_unsigned": false,
    "dev_mode": false,
    "enabled": { "hardlink-organizer": true },
    "options": { "hardlink-organizer": { "target_root": "/media" } },
    "slots": {                                // Provider selection
      "downloader": "qbittorrent",
      "rename_strategy": "pn",
      "title_parser": ["tokenizer", "llm"],   // chain
      "metadata_provider": ["mikan", "tmdb"]
    },
    "hook_order": { "torrent.filter": ["exclude-regex", "include-regex"] }
  }
}
```

- Multi-instance plugins (several Telegrams, several downloaders) use `instances: [{id, plugin, options, default?}]`. `slots.downloader` points to the default downloader instance id.
- `GET /api/v1/plugins` returns each plugin's `config_model.model_json_schema()`. The frontend renders it with a generic JSON Schema form component, and dedicated pages such as `config-notification.vue` gradually degrade into the generic form.
- Secret fields are marked with `Field(json_schema_extra={"secret": True})` and not returned by read APIs, following the existing "secrets are not sent back" rule.
- `AppContext.reload_settings()` becomes: revalidate plugin configuration and call `teardown` + `setup` on affected plugins. The various `reset_cache()` calls explicitly imported at `context.py:405` move into the plugins handling the `settings.reloaded` event themselves.

### 4.5 Isolation and reliability

- Every hook / provider call has a timeout (default 30s, can be declared in the manifest).
- Every plugin has a circuit breaker: after N consecutive failures it is disabled automatically and a `PluginDisabled` event is published to the inbox. It reuses the LLM circuit breaker implementation.
- Handling Provider failures:
  - Filters are **fail-open** by default (no filtering), configurable to fail-closed.
  - Downloader and rename failures keep the existing "skip and log" semantics.
- A load failure (import error, SDK version mismatch, invalid manifest) only disables that plugin and does not block startup. The WebUI shows the reason.

## 5. Pipeline rewrite

`_refresh_rss` of `rss/engine.py` and `rename` of `manager/renamer.py` are rewritten into explicit stages, each only calling extension points:

```
ingest:  feed_source.fetch → http.request(hook)
       → title_parser(chain) → title.parsed(hook) → admission_policy
       → bangumi_matcher → torrent.filter(hooks) → release_ranker
       → [new title] metadata_provider(chain) → rule.created(hook)
       → save_path → torrent.adding(hook) → downloader.add
       → bus: torrent.added

organize: downloader.completed → media_files.classify → file_parser
        → offset lookup → rename_strategy → conflict_policy
        → downloader.rename → bus: file.renamed → torrent.organized
```

The "one engine fixed per workflow" semantics of `parser_engine_snapshot()` becomes a snapshot of the slot configuration at the pipeline entry.

## 6. Security model

### 6.1 Trust levels

| Source | Default | Notes |
|---|---|---|
| Built-in | enabled | issued with the image |
| Signed catalog | user must click "install" | reuses ed25519 verification |
| Local directory / pip | **denied by default** | requires `allow_unsigned`, the UI keeps showing a warning |

### 6.2 Permission declarations

`permissions` are **informational** only, not enforced (cannot be enforced within one process), shown in the install confirmation dialog.
The exception is limited capability gating at the `ctx` layer, e.g. `ctx.downloader` is read-only when `downloader.write` is not declared.
This prevents misuse but not malicious code. The docs must say so clearly.

### 6.3 Other

Routes mounted by `api_router` **must** pass the existing auth dependency; plugins cannot register anonymous endpoints.

## 7. Developer experience

- **SDK documentation**: `docs/dev/plugins/`, including concepts, a reference for each extension point, the event list and config form conventions.
- **Template repository**: `autobangumi-plugin-template` (cookiecutter), containing `pyproject`, manifest, example hook, pytest contract test, and the packaging and signing submission process.
- **CLI**: `uv run ab-plugin new | validate | pack | dev`.
  - `validate` checks the manifest and SDK version.
  - `dev` symlinks the current directory into `config/plugins/local/` and enables hot reload.
- **Contract tests**: `ab_sdk.testing` provides parameterized test suites for each kind of Provider, e.g. `DownloaderContract`, `RenameStrategyContract`. Built-in plugins must pass them too.
- **Example plugins** (released with 4.0): `template-rename`, `include-filter`, `hardlink-organizer`, `jellyfin-refresh`, `webhook-on-event`, `custom-rss-site`.

## 8. Cleanup of dead code and old logic

The following were found with `vulture` + a repository-wide reference check (0 references in production code).
False positives were removed: FastAPI routes, `@model_validator` / `@field_validator`, middleware `dispatch`.
Items marked "tests only" are deleted together with their tests.

### 8.1 Confirmed deletable (0 production references)

| Location | Item | Notes |
|---|---|---|
| `ab_decorator/__init__.py:47` | `api_failed` | |
| `network/site/mikan.py:25` | `mikan_title` | |
| `network/request_contents.py:62` | `post_form_json` | |
| `downloader/path.py:120,125,142` | `gen_movie_save_path`, `movie_rule_name`, `join_path` | |
| `downloader/client/qb_downloader.py:274` | `check_rss` | |
| `manager/renamer.py:71` | `print_result` | |
| `manager/renamer.py:327` | `rename_movie_file` | movie renaming goes through `rename_collection`; this function has no callers |
| `rss/engine.py:424` | `download_movie` | |
| `database/bangumi.py` | `update_rss`, `update_poster`, `not_added` (`:527/538/686`) | |
| `database/movie.py:171` | `not_added` | |
| `database/torrent.py` | `update_one_user` (`:36`) | |
| `database/passkey.py:45` | `get_passkey_by_id` | |
| `database/user.py:104` | `set_enabled` | delete after confirming the user management API does not need it |
| `database/rename_operation.py:323` | `release_replacement_lease` | the state transition method (around `:300`) already clears `lease_owner` on commit, and the lease expires by itself, so it is most likely redundant; before deleting, check the two claims at `renamer.py:799` and `:1103` for early-return paths |
| `models/api.py` | `RssLink`, `AddRule`, `ChangeConfig`, `ChangeRule` | the whole file may be deletable |
| `models/bangumi.py:144` | `SeasonInfo` | |
| `models/user.py:72` | `TokenData` | JWT-era leftover |
| `security/api.py:182,192` | `get_token_data`, `update_user_info` | |
| `parser/analyser/raw_parser.py:19` | `_detect_non_episodic_type` | |
| `parser/analyser/tmdb_parser.py:178` | `get_aired_episode_count` | |
| `parser/analyser/tokenizer/classic.py:896` | `_mostly_metadata` | |
| `parser/analyser/tokenizer/candidate.py:178`, `resolver.py:33` | `is_empty`, `selected_candidate_ids` | |
| `update/rss.py` | `update_main_rss` (whole file) | |
| `update/data_migration.py:24` | `database_migration` | |
| `conf/const.py:152-160` | unused ANSI color constants | |

### 8.2 Referenced only by tests (delete or move into test helpers)

`offset_scanner.check_single`, `aria2.set_renamed_path`, `bangumi.get_all_title_patterns`, `bangumi.match_poster`, `torrent.search_by_url`, `torrent.update_qb_hash`, `rename_operation.list_retryable`, `renamer.rename_file`, `searcher._fetch_tmdb_poster`, `security/jwt.create_access_token`.

`jwt.py` is removed as a whole together with the old JWT compatibility, see 8.3.

### 8.3 3.x compatibility layer (removed at the 4.0 break)

4.0 **supports upgrades from 3.3.x only**. Older versions must first be upgraded to 3.3.x. At startup, check `config/version.info`; below 3.3, refuse to start and show a message.

| Compatibility layer | Location | Handling |
|---|---|---|
| 3.0→3.1 and 3.1→3.2 cross-version migrations | `update/cross_version.py` (`from_30_to_31`, `from_31_to_32`), `core/context.py:214-226` | delete |
| Old `data.json` migration | `update/data_migration.py`, `LEGACY_DATA_PATH` | delete |
| `Database.migrate()` dropping and rebuilding tables | `database/combine.py:103` | delete (only the caller above remains) |
| Legacy plaintext bearer token import | `update/auth.py`, `database/auth.py:29` | 3.3 already imported; delete |
| Old JWT cookie exchange | `security/jwt.py` and related | compatibility period is over; delete |
| GET version of control endpoints (3.2 compatibility) | `api/program.py:113-128` (the comment already says "remove in the next major version") | delete |
| `GET /auth/refresh_token` | `api/auth.py:94` | delete |
| `experimental_openai` config section | `models/config.py:327,424`, `title_parser.py:114` | delete after the config migrator converts it to the `llm` section |
| Old single-provider notification fields | `models/config.py:216-246`, `bark.py:22` token, `wecom.py:20` chat_id | delete after migrating to plugin instance config |
| `rename_method = "normal"` | `renamer.py:152` | delete, config migrates to `none` |
| Unused `season_offset` parameter | `renamer.py:119` | delete |
| Old offset suggestion model | `api/bangumi.py:23` | delete after checking the frontend |
| Old `Bangumi` movie flag | `models/bangumi.py:137` | unify into the typed classifier, with a DB migration |
| "old downloaders return bool" compatibility | `download_client.py:337-349` | delete once the Protocol uniformly returns `AddResult` |
| tokenizer → `Episode` projection | `tokenizer/compat.py`, `raw_parser.py`, `title_parser._project_classic_release` | delete once the pipeline uses `ParsedRelease`; `Episode` remains only as the LLM output schema |
| Separate `llm_plugins/` installer | whole directory | merge into `module/plugin/` |
| `LLMParser` backward compatible property proxy | `parser/analyser/llm.py` | delete, updating test patch paths accordingly |
| qB < 4.x API fallback | modern/legacy dual path at `qb_downloader.py:551` | evaluate after fixing a minimum qB version (4.5 suggested) |

### 8.4 Cleanup discipline

- Cleanup goes in **separate PRs** merged before the feature refactor (stage 0). This keeps the diff reviewable and regressions bisectable.
- For every item removed, run `uv run pytest` and `pnpm test:build`. Remove the corresponding frontend API calls (`webui/src/api/`) at the same time.
- Add a `vulture --min-confidence 80` allowlist check in CI to prevent dead code from coming back.

## 9. Configuration and data migration (3.3 → 4.0)

A one-time migration is implemented in `module/update/v4.py`; before migrating, the original config is backed up as `config.json.v3.bak`:

| 3.x | 4.0 |
|---|---|
| `downloader.type` + connection fields | downloader instance `default` (`plugins.instances`), `slots.downloader = "default"`; `downloader_id` of existing `bangumi` / `torrent` set to `default` |
| `rss_parser.engine` + `llm.mode` | `plugins.slots.title_parser` chain |
| `rss_parser.filter` | default options of the `exclude-regex` plugin |
| `bangumi_manage.rename_method` | `plugins.slots.rename_strategy` |
| `revision_conflict_policy` | `plugins.slots.conflict_policy` |
| `notification.providers[]` | notification plugin instances |
| `search_provider.json` | `generic-search` plugin options |
| `RSSItem.parser` column | `rssitem.source` + `metadata` columns (DB migration) |
| `config/plugins/<llm-id>/` | path unchanged, manifest converted from `plugin.json` to `plugin.toml` |

The database gains a `plugin_kv` table, the columns `bangumi.plugin_options`, `bangumi.downloader_id`, `movie.downloader_id`, `rssitem.downloader_id`, `torrent.downloader_id`, and splits a column of `rssitem`.
Append `Migration` entries as described in CLAUDE.md.

## 10. Staged plan

Every stage can be merged into `4.0-dev` on its own, keeping the trunk runnable with all tests green.

| Stage | Content | Output / acceptance |
|---|---|---|
| **P0 cleanup** | Section 8: dead code, 3.x compatibility layer; `renamer.py` first gets a pure-move split (no behavior change) | fewer production code lines; vulture CI; all tests green |
| **P1 plugin runtime + SDK skeleton** | `ab_sdk` package (including `ab_sdk.testing`), `module/plugin/` (manifest, loading, registry, runner, circuit breaker, EventBus, plugin KV), `plugins` config section, `GET /api/v1/plugins`; SDK boundary tests | local plugins can be loaded, configured and reloaded on config change; done. The signed catalog source, generalizing the LLM installer and `dev_mode` file watching moved to P2 |
| **P2 migrate existing registries** | Downloaders, notification, LLM, search sites, scheduled tasks become extension points, built-in implementations registered as `core`; `/api/v1/plugins` (list, enable/disable, config, Provider list) and the WebUI plugin card (JSON Schema form); `secret_field` masking; plugin development docs | done; built-in behavior unchanged (full test run). For adjustments see section 0 |
| **P2.5 multiple downloaders** | Multi-instance downloaders; `downloader_id` columns and migration; route add / rename / delete by instance; organize scans instance by instance | done: `plugins.instances` / `slots` and the 3.3 config migrator (`update/v4.py`); clients cached per instance and delivery, rename and delete routed; rename runs per instance, unavailable instances skipped with notification; WebUI multi-instance management and downloader selection for rules / subscriptions; single-instance behavior unchanged (full test run). The qb + aria2 Docker e2e was not added, replaced by in-process coexistence tests; see section 0 for adjustments |
| **P3 pipeline pluginization: ingest** | `torrent.filter`, `title.parsed`, `torrent.adding`, `http.request` hooks; `metadata_provider` (mikan / tmdb registered as `core`); built-in plugin `ingest-filters` (include filter) | done; behavior unchanged without plugins (full test run). `feed_source`, the `title_parser` chain, `admission_policy`, `matcher`, `ranker`, `save_path`, size filter and per-subscription overrides postponed, see section 0 |
| **P4 pipeline pluginization: organize** | `media_files`, `file_parser`, `rename_strategy` (including `template`), `conflict_policy`, events such as `file.renamed` | done: `revision_saga.py` split out of `renamer.py`; `rename_strategy` / `media_files` / `conflict_policy` extension points and `file.renamed` / `torrent.organized` events; built-in plugins `rename` (pn / advance / template, pn / advance / none output identical to 3.3), `hardlink` (disabled by default) and `media-server-refresh`. `file_parser`, `RenameStrategyContract` and the backfill settings button (P6) postponed, see section 0 |
| **P5 events and external interfaces** | SSE subscribes to the bus; `api_router`, `mcp_tool` extension points; `message_template` | done: system events on the bus, notification center SSE changed to event push, plugin routes / MCP tools and resources / notification templates; snapshot SSE such as status is still sampled on a tick. For adjustments see section 0 |
| **P6 frontend plugins** | Web Component slots, the `AbHost` bridge, error boundary, `/plugins/<id>/web` static assets, the `@autobangumi/plugin-ui` package | done: five slots, `AbHost`, error boundary and CSP; the example plugin "Manual pick" (`examples/plugins/manual-pick`) usable as a detail page tab, the built-in `hardlink` backfill button goes through `settings.section`; config forms for disabled plugins, object array forms, the SSE `bus` frame. For adjustments see section 0 |
| **P7 ecosystem** | Plugin management page (install, enable/disable, logs, errors), signed catalog release process, template repository (with frontend template), `ab-plugin` CLI, docs (Chinese / English / Japanese) | 6 or more example plugins listed. Done: `autobangumi-sdk` wheel, `ab-plugin` CLI (new / validate / pack / dev), `dev_mode` file watching, four contract suites, signed catalog source (`plugins` tag, `catalog` load source, install API, release script), migration of old bark / wecom fields; 6 example plugins (run one by one in CI), Chinese / English / Japanese docs (overview plus 24 pages), plugin author skill, SDK wheel and skill attached to releases. Catalog browse / install / update / uninstall on the management page was added at the end of 4.0; **the separate template repository and the `dev_mode` hint were not done**, see section 0 for adjustments |
| **P8 release** | beta testing, performance comparison (RSS refresh time, memory), upgrade guide, `docs/changelog/4.0.md` | `4.0.0-beta.1` → `4.0.0` |

Stage dependencies: P0 → P1 → P2 → (P2.5 ∥ P3 ∥ P4) → P5 → (P6 ∥ P7) → P8. P2.5, P3 and P4 can run in parallel; P6 depends on the `api_router` and event bus of P5.

## 11. Risks and open questions

For the resolved topics (SDK version, plugin dependencies, frontend plugins, multiple downloaders) see section 0. Remaining risks:

1. **Performance**. Every torrent goes through several hooks, and one RSS fetch can have hundreds of items. Filter hooks need a batch interface `accept_many`, plus benchmarks.
2. ~~**`release_replacement_lease` has no callers**~~. Deleted in P4: the single UPDATE of `set_state_claimed` writes the state and clears the lease; a step that exits abnormally is only reclaimed by expiry, holding for at most one lease period (5 minutes, same as the retry cooldown), which only delays the next attempt.
3. **Translation**. Event `describe()` currently hard-codes Chinese. After pluginization it must use i18n keys, otherwise third-party plugin messages cannot be translated. Frontend components get the current language through `host.i18n`.
4. **Cross-instance consistency with multiple downloaders**. When the downloader of a bangumi changes midway, downloaded torrents stay on the old instance. The renamer can route by `torrent.downloader_id`, but the UI must clearly show the instance of each torrent. No cross-instance migration is done.
5. **API changes of frontend plugins during 0.x**. `AbHost` and slots also follow the SDK's 0.x → 1.0 cadence and may change during 4.0; the docs must mark this.
6. **vendor dependency conflicts**. When two plugins vendor different versions of the same package, private prefix isolation avoids the conflict. But absolute imports inside the package may need rewriting, which must be verified for feasibility in P2. If infeasible, fall back to "vendor packages join the global path, first come first served for same-named packages, with a warning".
