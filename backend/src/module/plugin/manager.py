"""Plugin lifecycle: discover → load → register extensions → setup → run → teardown."""

import asyncio
import inspect
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from ab_sdk import SDK_VERSION, Plugin, PluginDisabled, PluginLoaded
from ab_sdk.hooks import HOOK_ATTR, PROVIDER_ATTR, SUBSCRIBE_ATTR
from ab_sdk.manifest import TOOLING_DIRS

from .bus import EventBus
from .context import PLUGIN_DATA_ROOT, HostPluginContext
from .loader import DiscoveryError, PluginCandidate, PluginLoadError, discover
from .manifest import PluginUi, owns_element
from .registry import ExtensionRegistry, HookEntry, ProviderEntry
from .runner import CircuitBreaker, HookRunner

logger = logging.getLogger(__name__)

PluginState = Literal["active", "disabled", "error"]
DEFAULT_SETUP_TIMEOUT = 30.0
DEFAULT_WATCH_INTERVAL = 1.0

Discover = Callable[[], tuple[list[PluginCandidate], list[DiscoveryError]]]

Fingerprint = tuple[tuple[str, int, int], ...]


def _fingerprint(root: Path) -> Fingerprint:
    """(relative path, mtime, size) of all files in the directory, to tell whether the
    plugin source changed."""
    stamps = []
    for dirpath, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in TOOLING_DIRS]
        for name in names:
            path = Path(dirpath, name)
            try:
                stat = path.stat()
            except OSError:  # editor temp files may vanish during a save
                continue
            stamps.append((str(path.relative_to(root)), stat.st_mtime_ns, stat.st_size))
    return tuple(sorted(stamps))


@dataclass(frozen=True)
class PluginStatus:
    id: str
    name: str
    version: str
    source: str
    signed: bool
    state: PluginState
    description: str = ""
    permissions: list[str] = field(default_factory=list)
    error: str | None = None
    enabled: bool = False
    # JSON Schema of config_model; builtins and plugins with allow_unsigned on have
    # their code imported to get it even when disabled (no setup), others only after
    # being enabled once; None if no config_model is declared
    config_schema: dict[str, Any] | None = None


@dataclass
class _Active:
    candidate: PluginCandidate
    instance: Plugin
    snapshot: str


class PluginManager:
    def __init__(
        self,
        settings_obj,
        *,
        registry: ExtensionRegistry | None = None,
        discover_fn: Discover = discover,
        setup_timeout: float = DEFAULT_SETUP_TIMEOUT,
        data_root: Path = PLUGIN_DATA_ROOT,
        watch_interval: float = DEFAULT_WATCH_INTERVAL,
    ) -> None:
        self._settings = settings_obj
        self._watch_interval = watch_interval
        self._watcher: asyncio.Task | None = None
        self._stamps: dict[str, Fingerprint] = {}
        self._discover = discover_fn
        self._setup_timeout = setup_timeout
        self._data_root = data_root
        self.registry = registry if registry is not None else ExtensionRegistry()
        self.breaker = CircuitBreaker(on_trip=self._on_trip)
        self.bus = EventBus(
            on_error=self.breaker.record_failure,
            on_success=self.breaker.record_success,
        )
        self.runner = HookRunner(
            self.registry,
            self.breaker,
            order=lambda point: self._settings.plugins.hook_order.get(point, []),
        )
        self._candidates: dict[str, PluginCandidate] = {}
        self._active: dict[str, _Active] = {}
        # Failures: (config snapshot at failure, reason). Not retried while the config
        # is unchanged, so saving settings does not reload the same broken plugin.
        self._failed: dict[str, tuple[str, str]] = {}
        self._models: dict[str, type[BaseModel] | None] = {}
        self._lock = asyncio.Lock()
        self._pending: set[asyncio.Task] = set()
        # Callback after the plugin set changes (the host syncs derived state such as
        # plugin scheduled tasks)
        self.on_change: Callable[[], Awaitable[None]] | None = None

    # ------------------------------------------------------------ lifecycle

    async def start(self) -> None:
        async with self._lock:
            self._rediscover()
            self._probe_schemas()
            for candidate in self._candidates.values():
                if self._blocked_reason(candidate) is None:
                    await self._activate(candidate)
            self._sync_watcher()
        logger.info(
            "[Plugin] %d plugins enabled, %d discovered",
            len(self._active),
            len(self._candidates),
        )
        await self._notify_change()

    async def stop(self) -> None:
        if self._watcher is not None:
            self._watcher.cancel()
            await asyncio.gather(self._watcher, return_exceptions=True)
            self._watcher = None
        for task in list(self._pending):
            task.cancel()
        await asyncio.gather(*self._pending, return_exceptions=True)
        async with self._lock:
            for plugin_id in list(self._active):
                await self._deactivate(plugin_id)
        await self.bus.close()

    async def apply_settings(self) -> None:
        """Called on config changes: stop plugins that were disabled / reconfigured /
        removed, start newly enabled ones."""
        async with self._lock:
            self._rediscover()
            self._probe_schemas()
            for plugin_id, active in list(self._active.items()):
                candidate = self._candidates.get(plugin_id)
                if (
                    candidate is None
                    or self._blocked_reason(candidate) is not None
                    or self._snapshot(plugin_id) != active.snapshot
                ):
                    await self._deactivate(plugin_id)
            for plugin_id, candidate in self._candidates.items():
                if plugin_id in self._active:
                    continue
                if self._blocked_reason(candidate):
                    # Disabled plugins drop their old failure reason and are retried
                    # when re-enabled
                    self._failed.pop(plugin_id, None)
                    continue
                failed = self._failed.get(plugin_id)
                if failed is not None and failed[0] == self._snapshot(plugin_id):
                    continue
                await self._activate(candidate)
            self._sync_watcher()
        await self._notify_change()

    async def reload(self, plugin_id: str) -> None:
        """Rediscover and reload one plugin from disk (including ones that failed to
        load), ignoring the config snapshot.

        Used for source changes in dev_mode and after installing / upgrading a plugin.
        """
        async with self._lock:
            await self._deactivate(plugin_id)
            self._failed.pop(plugin_id, None)
            self._rediscover()
            self._probe_schemas()
            candidate = self._candidates.get(plugin_id)
            if candidate is not None and self._blocked_reason(candidate) is None:
                await self._activate(candidate)
        await self._notify_change()

    # ------------------------------------------------------------ dev_mode

    def _sync_watcher(self) -> None:
        """Start/stop file watching according to ``plugins.dev_mode``."""
        if self._settings.plugins.dev_mode and self._watcher is None:
            # Take the baseline synchronously so changes made before the watch task
            # starts are still detected
            self._stamps = {i: _fingerprint(r) for i, r in self._watched()}
            self._watcher = asyncio.create_task(self._watch())
        elif not self._settings.plugins.dev_mode and self._watcher is not None:
            self._watcher.cancel()
            self._watcher = None

    def _watched(self) -> list[tuple[str, Path]]:
        """Watched plugins: local plugins that should be running (including ones that
        failed to load and await a fix)."""
        return [
            (plugin_id, candidate.root)
            for plugin_id, candidate in self._candidates.items()
            if candidate.source == "local"
            and candidate.root is not None
            and self._blocked_reason(candidate) is None
        ]

    async def _watch(self) -> None:
        # ponytail: poll mtimes; switch to watchfiles if plugin dirs get large
        while True:
            await asyncio.sleep(self._watch_interval)
            try:
                for plugin_id, root in self._watched():
                    stamp = await asyncio.to_thread(_fingerprint, root)
                    if self._stamps.setdefault(plugin_id, stamp) != stamp:
                        self._stamps[plugin_id] = stamp
                        logger.info("[Plugin:%s] source changed, reloading", plugin_id)
                        await self.reload(plugin_id)
            except Exception:
                logger.exception("[Plugin] dev_mode file watcher error")

    # ------------------------------------------------------------ status

    def statuses(self) -> list[PluginStatus]:
        result = []
        for plugin_id in sorted(self._candidates):
            candidate = self._candidates[plugin_id]
            manifest = candidate.manifest
            state: PluginState
            if plugin_id in self._active:
                state, error = "active", None
            elif plugin_id in self._failed:
                state, error = "error", self._failed[plugin_id][1]
            else:
                state, error = "disabled", self._blocked_reason(candidate)
            result.append(
                PluginStatus(
                    id=plugin_id,
                    name=manifest.name,
                    version=manifest.version,
                    source=candidate.source,
                    signed=candidate.signed,
                    state=state,
                    description=manifest.description,
                    permissions=list(manifest.permissions),
                    error=error,
                    enabled=self._enabled(candidate),
                    config_schema=self._schema(plugin_id),
                )
            )
        return result

    def ui_slots(self) -> list[tuple[str, PluginUi]]:
        """Frontend mount points declared by enabled plugins, sorted by plugin id."""
        return [
            (plugin_id, ui)
            for plugin_id, active in sorted(self._active.items())
            for ui in active.candidate.manifest.ui
            if self._element_owner(ui.element) == plugin_id
        ]

    def _element_owner(self, element: str) -> str | None:
        """Owner of a custom element name: the longest id among namespace matches.

        The namespace prefix of ``foo`` also matches ``ab-plugin-foo-bar``, which
        belongs to ``foo-bar``. Decided over all discovered plugins, so enabling or
        disabling plugins never changes ownership."""
        owners = [i for i in self._candidates if owns_element(i, element)]
        return max(owners, key=len, default=None)

    def web_dir(self, plugin_id: str) -> Path | None:
        """``web/`` dir of an enabled plugin; None if not enabled or no such dir."""
        active = self._active.get(plugin_id)
        if active is None or active.candidate.root is None:
            return None
        web = active.candidate.root / "web"
        return web if web.is_dir() else None

    def validate_options(self, plugin_id: str, options: dict[str, Any]) -> None:
        """Validate config against the plugin's config_model (skipped if the plugin
        code was never loaded).

        Raises:
            pydantic.ValidationError: the config is invalid.
        """
        model = self._models.get(plugin_id)
        if model is not None:
            model.model_validate(options)

    # ------------------------------------------------------------ internals

    def _schema(self, plugin_id: str) -> dict[str, Any] | None:
        model = self._models.get(plugin_id)
        return model.model_json_schema() if model is not None else None

    def _probe_schemas(self) -> None:
        """Trusted plugins not yet loaded: import code only to get config_model, so
        the settings form works before first enable. Unsigned plugins need
        allow_unsigned first; an import failure is recorded as no schema, and a real
        enable loads again and reports why. Re-fetched after every rediscovery, so the
        form follows plugin upgrades and a first failure is not cached forever."""
        conf = self._settings.plugins
        for plugin_id, candidate in self._candidates.items():
            if plugin_id in self._active:
                continue
            if not (candidate.signed or conf.allow_unsigned):
                continue
            if not candidate.manifest.sdk_compatible():
                continue
            try:
                self._models[plugin_id] = candidate.load().config_model
            except Exception as e:
                self._models[plugin_id] = None
                logger.warning(
                    "[Plugin:%s] failed to read config schema: %s", plugin_id, e
                )
            finally:
                candidate.unload()

    def _rediscover(self) -> None:
        # Manifest errors were already logged in discover()
        candidates, _ = self._discover()
        self._candidates = {c.manifest.id: c for c in candidates}
        for plugin_id, candidate in self._candidates.items():
            for ui in candidate.manifest.ui:
                if self._element_owner(ui.element) != plugin_id:
                    logger.warning(
                        "[Plugin:%s] element %s belongs to a plugin with a longer id; "
                        "mount point ignored",
                        plugin_id,
                        ui.element,
                    )
        for plugin_id in [p for p in self._failed if p not in self._candidates]:
            del self._failed[plugin_id]

    def _blocked_reason(self, candidate: PluginCandidate) -> str | None:
        """Reason code why the plugin should not run (translated by the frontend);
        None means it should be enabled."""
        conf = self._settings.plugins
        if not self._enabled(candidate):
            return "not_enabled"
        if not candidate.signed and not conf.allow_unsigned:
            return "unsigned_blocked"
        return None

    def _enabled(self, candidate: PluginCandidate) -> bool:
        """Enable switch; when unset, builtin plugins are enabled by default (except
        manifest ``default_enabled = false``), other sources are disabled."""
        default = candidate.source == "builtin" and candidate.manifest.default_enabled
        return self._settings.plugins.enabled.get(candidate.manifest.id, default)

    def _snapshot(self, plugin_id: str) -> str:
        conf = self._settings.plugins
        return json.dumps(
            {
                "enabled": conf.enabled.get(plugin_id),
                "options": conf.options.get(plugin_id, {}),
            },
            sort_keys=True,
            default=str,
        )

    async def _activate(self, candidate: PluginCandidate) -> None:
        manifest = candidate.manifest
        plugin_id = manifest.id
        snapshot = self._snapshot(plugin_id)
        # Instance whose setup has started; on failure teardown releases the tasks,
        # connections etc. it already created
        started: Plugin | None = None
        try:
            if not manifest.sdk_compatible():
                raise PluginLoadError(
                    f"requires ab_sdk {manifest.sdk}, current is {SDK_VERSION}"
                )
            cls = candidate.load()
            self._models[plugin_id] = cls.config_model
            config = self._validate_config(cls, plugin_id)
            ctx = HostPluginContext(plugin_id, config, self.bus, self._data_root)
            instance = cls(ctx)
            self._register(plugin_id, instance)
            started = instance
            await asyncio.wait_for(instance.setup(), self._setup_timeout)
        except Exception as e:
            reason = (
                f"setup timed out ({self._setup_timeout}s)"
                if isinstance(e, TimeoutError)
                else str(e) or type(e).__name__
            )
            self.registry.remove_plugin(plugin_id)
            await self.bus.close_owner(plugin_id)
            if started is not None:
                await self._teardown(plugin_id, started)
            candidate.unload()
            self._failed[plugin_id] = (snapshot, reason)
            logger.error("[Plugin:%s] failed to load: %s", plugin_id, reason)
            self.bus.publish(PluginDisabled(plugin_id=plugin_id, reason=reason))
            return
        self._failed.pop(plugin_id, None)
        self.breaker.reset(plugin_id)
        self._active[plugin_id] = _Active(candidate, instance, snapshot)
        logger.info(
            "[Plugin:%s] loaded %s (%s)", plugin_id, manifest.version, candidate.source
        )
        self.bus.publish(PluginLoaded(plugin_id=plugin_id, version=manifest.version))

    def _validate_config(
        self, cls: type[Plugin[Any]], plugin_id: str
    ) -> BaseModel | None:
        options = self._settings.plugins.options.get(plugin_id, {})
        if cls.config_model is None:
            if options:
                logger.warning(
                    "[Plugin:%s] plugin declares no config_model; ignoring config %s",
                    plugin_id,
                    sorted(options),
                )
            return None
        return cls.config_model.model_validate(options)

    def _register(self, plugin_id: str, instance: Plugin) -> None:
        for name, member in inspect.getmembers(type(instance), callable):
            hook_spec = getattr(member, HOOK_ATTR, None)
            provider_spec = getattr(member, PROVIDER_ATTR, None)
            subscribe_spec = getattr(member, SUBSCRIBE_ATTR, None)
            if not (hook_spec or provider_spec or subscribe_spec):
                continue
            bound = getattr(instance, name)
            if hook_spec is not None:
                self.registry.add_hook(
                    hook_spec.point,
                    HookEntry(plugin_id, bound, hook_spec.priority, hook_spec.timeout),
                )
            if provider_spec is not None:
                self.registry.add_provider(
                    provider_spec.point,
                    ProviderEntry(plugin_id, provider_spec.id, bound),
                )
            if subscribe_spec is not None:
                self.bus.subscribe(
                    subscribe_spec.kind,
                    bound,
                    owner=plugin_id,
                    timeout=subscribe_spec.timeout,
                )

    async def _deactivate(self, plugin_id: str) -> None:
        active = self._active.pop(plugin_id, None)
        if active is None:
            return
        self.registry.remove_plugin(plugin_id)
        await self.bus.close_owner(plugin_id)
        await self._teardown(plugin_id, active.instance)
        active.candidate.unload()
        logger.info("[Plugin:%s] stopped", plugin_id)

    async def _teardown(self, plugin_id: str, instance: Plugin) -> None:
        try:
            await asyncio.wait_for(instance.teardown(), self._setup_timeout)
        except Exception as e:
            logger.warning("[Plugin:%s] teardown failed: %s", plugin_id, e)

    def _on_trip(self, plugin_id: str, reason: str) -> None:
        # Remember the instance that tripped the breaker: the plugin may have been
        # reloaded before the disable task got the lock
        tripped = self._active.get(plugin_id)
        task = asyncio.create_task(self._disable(plugin_id, reason, tripped))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _disable(
        self, plugin_id: str, reason: str, tripped: _Active | None
    ) -> None:
        async with self._lock:
            if tripped is None or self._active.get(plugin_id) is not tripped:
                return
            await self._deactivate(plugin_id)
            self._failed[plugin_id] = (tripped.snapshot, reason)
        logger.error("[Plugin:%s] %s", plugin_id, reason)
        self.bus.publish(PluginDisabled(plugin_id=plugin_id, reason=reason))
        await self._notify_change()

    async def _notify_change(self) -> None:
        if self.on_change is None:
            return
        try:
            await self.on_change()
        except Exception:
            logger.exception("[Plugin] plugin change callback failed")
