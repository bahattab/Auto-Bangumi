# vulture whitelist: names registered here are confirmed "not dead code", grouped by
# reason.
# Before adding an entry, confirm it is really used; real dead code should be deleted,
# not added.
# ruff: noqa
# type: ignore
_ = object()

# --- pydantic / SQLModel fields: used through serialization (API responses, DB columns)
# ---
suggested_offset
total_seasons
has_mismatch
created
connected
message_zh
message_en
family
item_count
download_path  # setup status, read by the WebUI wizard
_.download_path
last_seen_at
needs_review_reason
_.needs_review_reason
backup_state
new_revision
model_config
published_at
is_prerelease
applied_version
can_rollback
_.applied_version
_.can_rollback
phase
percent
candidate_ids
extension_points
min_ab_version
authors
has_web
readme
update_available

# --- parameters required by protocol / callback signatures ---
connection_record  # SQLAlchemy connect event callback
exc_value  # __aexit__
traceback  # __aexit__
hash_  # for loop unpacking

# --- module-level __getattr__ (PEP 562): called by the interpreter on missing
# attributes ---
__getattr__

# --- test / e2e support: not called by production paths ---
_.check_single  # e2e worker
_.set_renamed_path  # builds state for aria2 tests
_.add_mock_torrent  # MockDownloader test helper
_.get_state  # MockDownloader test helper
_reset_client_cache  # conftest
create_tables  # synchronous table creation, used by migration tests
clear_network_cache  # isolates lru_cache in tests
_.contains  # tokenizer Span API, covered by tests
_.decision_for  # tokenizer trace API, covered by tests
load_corpus  # tokenizer benchmark tool
run_benchmark
render_text

# --- plugin runtime (module/plugin) ---
_.drain  # waits for events to be processed, used by tests
# module attributes set when plugin packages are created dynamically
_.__path__
_.__package__

# --- P3 ingest ---
# built-in plugins: imported by the loader via plugin.toml entry, hooks registered by
# scanning @hook
IngestFilters
_.include_regex

# --- P4 organize ---
# built-in plugins: loaded by the manager via plugin.toml, registered via @provider /
# @subscribe
RenamePlugin
_.pn_strategy
_.advance_strategy
_.template_strategy
HardlinkPlugin
MediaServerRefresh
_.on_organized  # shared by hardlink and media-server-refresh
_.on_linked  # media-server-refresh subscribes to hardlink.linked
_.api  # plugin HTTP routes, mounted by the host at /api/v1/plugins/<id>/
