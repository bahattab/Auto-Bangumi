"""Host capabilities visible to plugins, only through ``self.ctx``."""

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from .events import Event


class KeyValueStore(Protocol):
    """Plugin-private persistent key-value store; values must be JSON serializable."""

    async def get(self, key: str, default: Any = None) -> Any: ...

    async def set(self, key: str, value: Any) -> None: ...

    async def delete(self, key: str) -> None: ...


class EventPublisher(Protocol):
    def publish(self, event: Event) -> None: ...

    def subscribe(
        self, kind: str, handler: Callable[[Event], Awaitable[None] | None]
    ) -> Callable[[], None]: ...


class PluginContext(Protocol):
    """Read-only view: plugins should not replace host-injected capability objects."""

    @property
    def plugin_id(self) -> str: ...

    @property
    def config(self) -> BaseModel | None:
        """Validated by the plugin's config_model; None if none is declared."""
        ...

    @property
    def log(self) -> logging.Logger: ...

    @property
    def bus(self) -> EventPublisher: ...

    @property
    def kv(self) -> KeyValueStore: ...

    @property
    def data_dir(self) -> Path:
        """config/plugin-data/<id>/, created on first access."""
        ...
