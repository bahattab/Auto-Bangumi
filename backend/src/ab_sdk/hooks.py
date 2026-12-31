"""Extension declarations: ``@hook`` marks hook methods, ``@provider`` marks Provider
factory methods, ``@subscribe`` marks event subscriber methods.

The decorators only mark functions and register nothing; at load time the host scans
the Plugin class members, binds marked methods to the instance and registers them.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

HOOK_ATTR = "__ab_hook__"
PROVIDER_ATTR = "__ab_provider__"
SUBSCRIBE_ATTR = "__ab_subscribe__"


@dataclass(frozen=True, slots=True)
class HookSpec:
    point: str
    priority: int
    timeout: float | None


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    point: str
    id: str


@dataclass(frozen=True, slots=True)
class SubscribeSpec:
    kind: str
    timeout: float | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    """Return value of filter hooks. ``reason`` is logged and shown in the UI."""

    accept: bool
    reason: str | None = None

    @classmethod
    def ok(cls) -> Verdict:
        return cls(True)

    @classmethod
    def reject(cls, reason: str) -> Verdict:
        return cls(False, reason)


def hook(point: str, *, priority: int = 100, timeout: float | None = None):
    """Declare a method as a hook of an extension point.

    ``point`` must be a filter / transform point declared by the host, or loading fails.
    Hooks of a point run by ascending ``priority``, ties by plugin id; users can set an
    explicit order in ``plugins.hook_order``. ``timeout`` overrides the host default
    (seconds).

    - filter hooks return :class:`Verdict` (or bool); any rejection short-circuits.
    - transform hooks get the previous result and return a new value; None = unchanged.
    """

    def mark(func: F) -> F:
        setattr(func, HOOK_ATTR, HookSpec(point, priority, timeout))
        return func

    return mark


def provider(point: str, *, id: str):
    """Declare a method as the implementation factory of a Provider point.

    The method takes no arguments (besides ``self``) and returns the implementation
    object the point expects; the host calls it when needed, and it can read plugin
    config via ``self.ctx``.
    """

    def mark(func: F) -> F:
        setattr(func, PROVIDER_ATTR, ProviderSpec(point, id))
        return func

    return mark


def subscribe(kind: str, *, timeout: float | None = None):
    """Declare a method as an event subscriber taking the event object.

    Subscribers run asynchronously in publish order from their own queue; failures or
    timeouts do not affect publishers. ``kind="*"`` receives everything. ``timeout``
    overrides the default per-event timeout (seconds), e.g. for copying large files.
    """

    def mark(func: F) -> F:
        setattr(func, SUBSCRIBE_ATTR, SubscribeSpec(kind, timeout))
        return func

    return mark
