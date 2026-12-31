"""Host-side PluginContext implementation."""

import asyncio
import logging
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ab_sdk import Event
from ab_sdk.events import SystemEvent

from .bus import EventBus, Handler

PLUGIN_DATA_ROOT = Path("config") / "plugin-data"

# Fire-and-forget send tasks for plugin notification events; strong refs prevent GC
_notify_tasks: set[asyncio.Task] = set()


def _database():
    # Deferred import: module.plugin.host is imported by low-level modules (network,
    # parser), so a top-level import of module.database would be a circular dependency
    from module.database import Database

    return Database()


class DatabaseKV:
    """Opens a separate session per read/write ("session per operation" rule)."""

    def __init__(self, plugin_id: str) -> None:
        self._plugin_id = plugin_id

    async def get(self, key: str, default: Any = None) -> Any:
        async with _database() as db:
            found, value = await db.plugin_kv.get(self._plugin_id, key)
        return value if found else default

    async def set(self, key: str, value: Any) -> None:
        async with _database() as db:
            await db.plugin_kv.set(self._plugin_id, key, value)

    async def delete(self, key: str) -> None:
        async with _database() as db:
            await db.plugin_kv.delete(self._plugin_id, key)


class PluginBus:
    """The bus as seen by a plugin: subscriptions belong to the plugin (cleaned up
    together on unload, failures count towards the circuit breaker), and published
    event kinds must start with ``<plugin-id>.`` so host events cannot be spoofed.

    A :class:`SystemEvent` published by a plugin takes the same notification path as
    host events (``NotificationManager.send_event``: notification center → event
    bus → external channels).
    """

    def __init__(self, bus: EventBus, plugin_id: str) -> None:
        self._bus = bus
        self._plugin_id = plugin_id

    def publish(self, event: Event) -> None:
        if not event.kind.startswith(f"{self._plugin_id}."):
            raise ValueError(
                f"Plugin {self._plugin_id} may only publish events starting with "
                f"'{self._plugin_id}.', got {event.kind!r}"
            )
        if isinstance(event, SystemEvent):
            # Deferred import: notification depends on module.plugin.host
            from module.notification import NotificationManager

            task = asyncio.create_task(NotificationManager().send_event(event))
            _notify_tasks.add(task)
            task.add_done_callback(_notify_tasks.discard)
            return
        self._bus.publish(event)

    def subscribe(self, kind: str, handler: Handler):
        return self._bus.subscribe(kind, handler, owner=self._plugin_id)


class HostPluginContext:
    def __init__(
        self,
        plugin_id: str,
        config: BaseModel | None,
        bus: EventBus,
        data_root: Path = PLUGIN_DATA_ROOT,
    ) -> None:
        self.plugin_id = plugin_id
        self.config = config
        self.log = logging.getLogger(f"plugin.{plugin_id}")
        self.bus = PluginBus(bus, plugin_id)
        self.kv = DatabaseKV(plugin_id)
        self._data_dir = data_root / plugin_id

    @property
    def data_dir(self) -> Path:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        return self._data_dir
