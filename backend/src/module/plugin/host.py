"""Process-wide extension registry, plus registration of the host's own implementations.

AB's own downloaders, notification channels and search sites use the same registry
and the same ``ab_sdk`` contract as third-party plugins, only registered as ``core``:
they live as long as the process and are not loaded by the plugin manager, so they
cannot be disabled or tripped by the circuit breaker.

The registry is initialized on first access and does not depend on AppContext, so
module-level code such as the download facade can resolve a Provider in any context.
"""

import logging
from collections.abc import Callable
from typing import Any

from ab_sdk import Event, points
from ab_sdk.downloader import DownloaderConnection
from ab_sdk.manifest import CORE_PLUGIN_ID
from ab_sdk.rename import CORE_ID

from .bus import EventBus
from .registry import ExtensionPoint, ExtensionRegistry, ProviderEntry
from .runner import HookRunner

logger = logging.getLogger(__name__)

CORE = CORE_PLUGIN_ID

POINTS = (
    ExtensionPoint(
        points.DOWNLOADER,
        "provider",
        "Downloader backend (plugins.instances[].provider)",
    ),
    ExtensionPoint(
        points.NOTIFIER,
        "provider",
        "Notification channel (notification.providers[].type)",
    ),
    ExtensionPoint(
        points.LLM_PROVIDER, "provider", "LLM parser provider (llm.provider)"
    ),
    ExtensionPoint(points.SEARCH_SITE, "provider", "Search site"),
    ExtensionPoint(points.SCHEDULED_TASK, "provider", "Scheduled task", scoped=True),
    # --- P3 ingest ---
    ExtensionPoint(
        points.METADATA_PROVIDER,
        "provider",
        "Metadata source (RSS subscription parser)",
    ),
    ExtensionPoint(
        points.TORRENT_FILTER,
        "filter",
        "Whether to download a matched torrent",
        fail_open=True,
    ),
    ExtensionPoint(points.TITLE_PARSED, "transform", "Fix up title parse results"),
    ExtensionPoint(
        points.TORRENT_ADDING, "transform", "Modify downloader add requests"
    ),
    ExtensionPoint(points.HTTP_REQUEST, "transform", "Modify host GET request headers"),
    # --- P5 events/api ---
    ExtensionPoint(
        points.API_ROUTER,
        "provider",
        "Plugin REST routes (/api/v1/plugins/<id>/)",
        scoped=True,
    ),
    ExtensionPoint(points.MCP_TOOL, "provider", "MCP tool", scoped=True),
    ExtensionPoint(points.MCP_RESOURCE, "provider", "MCP resource", scoped=True),
    ExtensionPoint(
        points.MESSAGE_TEMPLATE, "transform", "System event notification text"
    ),
    # --- P4 organize ---
    ExtensionPoint(
        points.RENAME_STRATEGY,
        "provider",
        "Rename method (plugins.slots.rename_strategy)",
    ),
    ExtensionPoint(
        points.MEDIA_FILES, "provider", "Classify torrent files (video / subtitle)"
    ),
    ExtensionPoint(
        points.CONFLICT_POLICY, "provider", "Keep or replace an occupied target path"
    ),
)

_registry: ExtensionRegistry | None = None
# Process-wide event bus and hook runner, set by AppContext at construction (the ones
# owned by PluginManager); when unset (unit tests, scripts, CLI) publishing an event
# is a no-op, all hooks are skipped and only host logic runs
_bus: EventBus | None = None
_runner: HookRunner | None = None


def get_registry() -> ExtensionRegistry:
    global _registry
    if _registry is None:
        registry = ExtensionRegistry()
        for point in POINTS:
            registry.declare(point)
        _register_core(registry)
        _registry = registry
    return _registry


def provider(point: str, provider_id: str) -> Any | None:
    """Call the Provider factory to get an implementation; None if not registered."""
    entry = get_registry().providers(point).get(provider_id)
    return entry.factory() if entry is not None else None


def set_runner(runner: HookRunner | None) -> None:
    global _runner
    _runner = runner


def get_runner() -> HookRunner | None:
    return _runner


def hook_runner(point: str) -> HookRunner | None:
    """Return a runner able to run ``point`` hooks; None if no runner is set or the
    point has no hooks, so the caller takes exactly the same path as without plugins
    (the per-torrent hot path pays nothing for snapshots or coroutine scheduling)."""
    runner = _runner
    if runner is None or not runner.has_hooks(point):
        return None
    return runner


def call_sync(
    entry: ProviderEntry,
    point: str,
    method: Callable[[Any], Any],
    check: Callable[[Any], bool],
) -> tuple[bool, Any]:
    """Synchronously call ``method(impl)`` on a Provider; returns ``(ok, result)``.

    core implementations are called directly; plugin ones go through the runner, where
    exceptions and return values rejected by ``check`` count towards the circuit
    breaker. Without a runner (scripts, CLI), plugin failures are only logged.
    ``check`` also receives None.
    """
    if entry.plugin_id == CORE:
        return True, method(entry.factory())
    runner = _runner
    if runner is not None:
        ok, result = runner.call_provider_sync(
            entry.plugin_id, point, lambda: method(entry.factory()), check=check
        )
    else:
        try:
            result = method(entry.factory())
        except Exception as e:
            logger.warning("[Plugin:%s] %s failed: %s", entry.plugin_id, point, e)
            return False, None
        ok = True
    # The runner does not validate None (a hook returning None means "no change");
    # None from a Provider is likewise invalid
    return ok and check(result), result


def provider_impls(
    point: str, valid: Callable[[Any], bool] = lambda impl: True
) -> dict[str, Any]:
    """Call every Provider factory of the point; factories that fail or return an
    object breaking the contract (``valid`` returns False) are skipped and logged
    without affecting other Providers."""
    impls: dict[str, Any] = {}
    for provider_id, entry in get_registry().providers(point).items():
        try:
            impl = entry.factory()
            if not valid(impl):
                raise TypeError(f"return value breaks the contract: {impl!r}")
        except Exception as e:
            logger.warning(
                "[Plugin:%s] failed to create %s %s: %s",
                entry.plugin_id,
                point,
                provider_id,
                e,
            )
            continue
        impls[provider_id] = impl
    return impls


def plugin_provider_ids(point: str, plugin_id: str | None = None) -> list[str]:
    """Provider ids from plugins (not core), merged into the settings page candidates.

    With ``plugin_id``, only that plugin's ids are returned, so the settings page can
    warn about the impact before disabling/uninstalling it.
    """
    return sorted(
        pid
        for pid, entry in get_registry().providers(point).items()
        if entry.plugin_id != CORE
        and (plugin_id is None or entry.plugin_id == plugin_id)
    )


def _core(registry: ExtensionRegistry, point: str, provider_id: str, impl: Any) -> None:
    registry.add_provider(point, ProviderEntry(CORE, provider_id, lambda: impl))


def _register_core(registry: ExtensionRegistry) -> None:
    # Concrete downloaders are imported on use, like the old if/elif lazy loading
    def qbittorrent(conn: DownloaderConnection):
        from module.downloader.client.qb_downloader import QbDownloader

        return QbDownloader(conn.host, conn.username, conn.password, conn.ssl)

    def aria2(conn: DownloaderConnection):
        from module.downloader.client.aria2_downloader import Aria2Downloader

        return Aria2Downloader(
            conn.host, conn.username, conn.password, conn.instance_id
        )

    def mock(conn: DownloaderConnection):
        from module.downloader.client.mock_downloader import MockDownloader

        return MockDownloader()

    for provider_id, factory in (
        ("qbittorrent", qbittorrent),
        ("aria2", aria2),
        ("mock", mock),
    ):
        _core(registry, points.DOWNLOADER, provider_id, factory)

    from module.notification.providers import PROVIDER_REGISTRY

    for provider_id, provider_cls in PROVIDER_REGISTRY.items():
        _core(registry, points.NOTIFIER, provider_id, provider_cls)

    # Metadata sources: reuse RSSItem.parser values (mikan / tmdb), imported lazily
    def metadata(name: str):
        def factory():
            from module.rss import metadata as core_metadata

            return core_metadata.CORE_PROVIDERS[name]

        return factory

    for provider_id in ("mikan", "tmdb"):
        registry.add_provider(
            points.METADATA_PROVIDER,
            ProviderEntry(CORE, provider_id, metadata(provider_id)),
        )

    # organize: rename method none (pn / advance / template come from the builtin
    # rename plugin), classification by extension, version conflict policy
    from module.downloader.path import SuffixMediaFiles
    from module.manager.rename_strategies import NO_RENAME, NoRename
    from module.manager.revision_policy import CoreConflictPolicy

    _core(registry, points.RENAME_STRATEGY, NO_RENAME, NoRename())
    _core(registry, points.MEDIA_FILES, CORE_ID, SuffixMediaFiles())
    _core(registry, points.CONFLICT_POLICY, "hold", CoreConflictPolicy("hold"))
    _core(registry, points.CONFLICT_POLICY, "replace", CoreConflictPolicy("replace"))


# --- P5 events/api ---------------------------------------------------------


def get_bus() -> EventBus | None:
    return _bus


def set_bus(bus: EventBus | None) -> None:
    global _bus
    _bus = bus


def publish(event: Event) -> None:
    """Publish a host event to the process-wide bus; no-op if the bus is unset.

    Publishing only enqueues, so subscriber failures never affect the caller. Without
    a running event loop (sync context) delivery is impossible: log and ignore.
    """
    bus = _bus
    if bus is None:
        return
    try:
        bus.publish(event)
    except RuntimeError:
        logger.debug("[EventBus] no event loop, dropping event %s", event.kind)
