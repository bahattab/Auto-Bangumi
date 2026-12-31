"""Mount table of plugin REST routes (points.API_ROUTER).

FastAPI cannot unmount routes at runtime, so the host registers only one fixed
dispatch route ``/api/v1/plugins/{plugin_id}/{path:path}`` (see
``module/api/plugin_routes.py``, where authentication is enforced), which forwards by
plugin_id to the ASGI apps maintained here, built from plugin ``APIRouter``s. After
plugins are loaded/reloaded/disabled, :meth:`PluginRoutes.sync` rebuilds the table,
so routes appear and disappear with plugins.
"""

import logging

from fastapi import APIRouter
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from ab_sdk import points
from module.plugin.registry import ExtensionRegistry, ProviderEntry
from module.plugin.runner import CircuitBreaker

logger = logging.getLogger(__name__)


class PluginRoutes:
    def __init__(self, registry: ExtensionRegistry, breaker: CircuitBreaker) -> None:
        self._registry = registry
        self._breaker = breaker
        # plugin_id -> (Provider registrations at build time, combined router)
        self._apps: dict[str, tuple[tuple[ProviderEntry, ...], APIRouter]] = {}

    def sync(self) -> None:
        """Rebuild from the registry: after a plugin reload the registrations are new
        objects, so routes are replaced with those of the new instance."""
        grouped: dict[str, list[ProviderEntry]] = {}
        for entry in self._registry.providers(points.API_ROUTER).values():
            grouped.setdefault(entry.plugin_id, []).append(entry)
        apps: dict[str, tuple[tuple[ProviderEntry, ...], APIRouter]] = {}
        for plugin_id, entries in grouped.items():
            key = tuple(sorted(entries, key=lambda e: e.id))
            current = self._apps.get(plugin_id)
            if current is not None and current[0] == key:
                apps[plugin_id] = current
                continue
            router = self._build(plugin_id, key)
            if router is not None:
                apps[plugin_id] = (key, router)
        self._apps = apps

    def plugin_ids(self) -> list[str]:
        return sorted(self._apps)

    def _build(
        self, plugin_id: str, entries: tuple[ProviderEntry, ...]
    ) -> APIRouter | None:
        combined = APIRouter()
        for entry in entries:
            try:
                router = entry.factory()
                if not isinstance(router, APIRouter):
                    raise TypeError(f"expected fastapi.APIRouter, got {type(router)}")
                combined.include_router(router)
            except Exception as e:
                reason = f"{points.API_ROUTER} {entry.id}: {type(e).__name__}: {e}"
                logger.warning(
                    "[Plugin:%s] Failed to create routes: %s", plugin_id, reason
                )
                self._breaker.record_failure(plugin_id, reason)
                return None
        logger.debug("[Plugin:%s] Routes mounted", plugin_id)
        return combined

    async def dispatch(
        self, plugin_id: str, scope: Scope, receive: Receive, send: Send
    ) -> bool:
        """Hand the request to the plugin routes; return False if the plugin has no
        routes (the caller answers 404).

        ``scope`` should already have ``root_path`` set per the Starlette ``Mount``
        convention, so plugin routes only see the path after
        ``/api/v1/plugins/<id>``. Exceptions raised by plugin handlers are counted by
        the circuit breaker and re-raised; the host's exception middleware returns
        500.
        """
        found = self._apps.get(plugin_id)
        if found is None:
            return False
        app: ASGIApp = found[1]
        try:
            await app(scope, receive, send)
        except HTTPException:
            # Unmatched path (404/405) or an HTTP error deliberately raised by the
            # plugin: not a plugin fault
            raise
        except Exception as e:
            self._breaker.record_failure(
                plugin_id, f"{points.API_ROUTER}: {type(e).__name__}: {e}"
            )
            raise
        self._breaker.record_success(plugin_id)
        return True
