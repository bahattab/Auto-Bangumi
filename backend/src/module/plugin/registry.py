"""Extension point registry: host declares points, plugins register Providers/hooks."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

PointKind = Literal["provider", "filter", "transform"]


class RegistryError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ExtensionPoint:
    name: str
    kind: PointKind
    description: str = ""
    # filter only: whether a failing / timed-out hook lets items pass (True) or rejects
    fail_open: bool = True
    # provider only: when True a Provider id need only be unique within its plugin
    # (the host prefixes the plugin id when exposing it, e.g. plugin routes, MCP
    # tools), and the registry stores it as ``<plugin_id>/<id>``
    scoped: bool = False


@dataclass(frozen=True, slots=True)
class HookEntry:
    plugin_id: str
    func: Callable[..., Any]
    priority: int
    timeout: float | None


@dataclass(frozen=True, slots=True)
class ProviderEntry:
    plugin_id: str
    id: str
    factory: Callable[[], Any]


class ExtensionRegistry:
    def __init__(self) -> None:
        self._points: dict[str, ExtensionPoint] = {}
        self._hooks: dict[str, list[HookEntry]] = {}
        self._providers: dict[str, dict[str, ProviderEntry]] = {}

    # ------------------------------------------------------------ points

    def declare(self, point: ExtensionPoint) -> None:
        existing = self._points.get(point.name)
        if existing is not None and existing != point:
            raise RegistryError(
                f"Extension point {point.name} already declared with another definition"
            )
        self._points[point.name] = point

    def point(self, name: str) -> ExtensionPoint:
        try:
            return self._points[name]
        except KeyError:
            raise RegistryError(f"Unknown extension point: {name}") from None

    # ------------------------------------------------------------ registration

    def add_hook(self, point_name: str, entry: HookEntry) -> None:
        point = self.point(point_name)
        if point.kind == "provider":
            raise RegistryError(f"{point_name} is a Provider point; use @provider")
        self._hooks.setdefault(point_name, []).append(entry)

    def add_provider(self, point_name: str, entry: ProviderEntry) -> None:
        point = self.point(point_name)
        if point.kind != "provider":
            raise RegistryError(f"{point_name} is a {point.kind} point; use @hook")
        slot = self._providers.setdefault(point_name, {})
        key = f"{entry.plugin_id}/{entry.id}" if point.scoped else entry.id
        owner = slot.get(key)
        if owner is not None:
            raise RegistryError(
                f"Provider id {entry.id!r} of {point_name} is already taken by plugin "
                f"{owner.plugin_id}"
            )
        slot[key] = entry

    def remove_plugin(self, plugin_id: str) -> None:
        for name, entries in self._hooks.items():
            self._hooks[name] = [e for e in entries if e.plugin_id != plugin_id]
        for slot in self._providers.values():
            for pid in [k for k, e in slot.items() if e.plugin_id == plugin_id]:
                del slot[pid]

    # ------------------------------------------------------------ lookup

    def hooks(self, point_name: str, order: list[str] | None = None) -> list[HookEntry]:
        """Hooks in execution order: plugins listed in ``order`` come first in that
        order, the rest are sorted by (priority, plugin_id)."""
        self.point(point_name)
        rank = {pid: i for i, pid in enumerate(order or [])}
        return sorted(
            self._hooks.get(point_name, []),
            key=lambda e: (rank.get(e.plugin_id, len(rank)), e.priority, e.plugin_id),
        )

    def has_hooks(self, point_name: str) -> bool:
        """Whether any hook is registered; hot paths use this to skip empty points."""
        return bool(self._hooks.get(point_name))

    def providers(self, point_name: str) -> dict[str, ProviderEntry]:
        """Indexed by Provider id; ``scoped`` points key by ``<plugin_id>/<id>``."""
        self.point(point_name)
        return dict(self._providers.get(point_name, {}))
