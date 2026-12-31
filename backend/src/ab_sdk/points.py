"""Names of host-declared extension points. Plugins use these, not hand-written strings.

Provider points (``@provider``):

- ``DOWNLOADER``: returns :data:`ab_sdk.downloader.DownloaderFactory`; id is the
  downloader instance's ``provider`` (``plugins.instances[].provider``)
- ``NOTIFIER``: returns :data:`ab_sdk.notify.NotifierFactory`; id is the channel's
  ``type``
- ``LLM_PROVIDER``: returns an :class:`ab_sdk.llm.LLMProviderAdapter` subclass
- ``SEARCH_SITE``: returns :class:`ab_sdk.search.SearchSite`; id is the site name
- ``SCHEDULED_TASK``: returns :class:`ab_sdk.tasks.ScheduledTask`; id need only be
  unique within the plugin
- ``METADATA_PROVIDER``: returns :class:`ab_sdk.ingest.MetadataProvider`; id is the
  value of the RSS subscription's "parser" (``RSSItem.parser``)

Hook points (``@hook``, contracts in :mod:`ab_sdk.ingest`):

- ``TORRENT_FILTER`` (filter): whether to download a torrent matching a rule
- ``TITLE_PARSED`` (transform): fix up title parse results
- ``TORRENT_ADDING`` (transform): modify downloader add requests
- ``HTTP_REQUEST`` (transform): modify host GET request headers
"""

DOWNLOADER = "downloader"
NOTIFIER = "notifier"
LLM_PROVIDER = "llm_provider"
SEARCH_SITE = "search_site"
SCHEDULED_TASK = "scheduled_task"

# --- ingest ---
METADATA_PROVIDER = "metadata_provider"
TORRENT_FILTER = "torrent.filter"
TITLE_PARSED = "title.parsed"
TORRENT_ADDING = "torrent.adding"
HTTP_REQUEST = "http.request"

# --- External interfaces and notification templates ---
#
# Provider points (id unique within the plugin; the host prefixes the plugin id):
#
# - ``API_ROUTER``: returns a ``fastapi.APIRouter`` mounted at
#   ``/api/v1/plugins/<plugin-id>/``, login required
# - ``MCP_TOOL``: returns :class:`ab_sdk.mcp.McpTool`; the MCP tool name is
#   ``<plugin-id>__<id>``
# - ``MCP_RESOURCE``: returns :class:`ab_sdk.mcp.McpResource`; the URI is
#   ``autobangumi://plugins/<plugin-id>/<id>``
#
# Transform hooks (``@hook``):
#
# - ``MESSAGE_TEMPLATE``: signature ``(message: RenderedMessage, event: SystemEvent,
#   channel: str) -> RenderedMessage | None``; rewrites title and body before a system
#   event is pushed to external channels; ``channel`` is the type (e.g. ``telegram``)

API_ROUTER = "api_router"
MCP_TOOL = "mcp_tool"
MCP_RESOURCE = "mcp_resource"
MESSAGE_TEMPLATE = "message_template"

# --- organize (contracts in :mod:`ab_sdk.rename`) ---
#
# Provider points:
#
# - ``RENAME_STRATEGY``: returns :class:`ab_sdk.rename.RenameStrategy`; id is a value
#   of ``plugins.slots.rename_strategy``. The host ships ``none`` (no rename), the
#   builtin ``rename`` plugin provides ``pn``, ``advance``, ``template``
# - ``MEDIA_FILES``: returns :class:`ab_sdk.rename.MediaFiles`
# - ``CONFLICT_POLICY``: returns :class:`ab_sdk.rename.ConflictPolicy`
#
# Events (``@subscribe``): ``file.renamed`` (:class:`ab_sdk.events.FileRenamed`),
# ``torrent.organized`` (:class:`ab_sdk.events.TorrentOrganized`)

RENAME_STRATEGY = "rename_strategy"
MEDIA_FILES = "media_files"
CONFLICT_POLICY = "conflict_policy"
