"""Hook and Provider calls: priority order, timeouts, error isolation and per-plugin
circuit breaking."""

import asyncio
import inspect
import logging
from collections.abc import Callable
from typing import Any

from ab_sdk import Verdict

from .registry import ExtensionRegistry, HookEntry

logger = logging.getLogger(__name__)

DEFAULT_HOOK_TIMEOUT = 30.0
DEFAULT_FAILURE_THRESHOLD = 5

TripCallback = Callable[[str, str], None]
# Validates plugin return values (None skips validation and means "no change")
Check = Callable[[Any], bool]


class CircuitBreaker:
    """Calls ``on_trip`` (once) after ``threshold`` consecutive failures of a plugin.

    Any successful call resets the count; once tripped the host disables the plugin
    and calls :meth:`reset` when it is re-enabled.
    """

    def __init__(
        self,
        threshold: int = DEFAULT_FAILURE_THRESHOLD,
        on_trip: TripCallback | None = None,
    ) -> None:
        self._threshold = threshold
        self._failures: dict[str, int] = {}
        self._tripped: set[str] = set()
        self.on_trip = on_trip

    def record_success(self, plugin_id: str) -> None:
        self._failures.pop(plugin_id, None)

    def record_failure(self, plugin_id: str, reason: str) -> None:
        if plugin_id in self._tripped:
            return
        count = self._failures.get(plugin_id, 0) + 1
        self._failures[plugin_id] = count
        if count >= self._threshold:
            self._tripped.add(plugin_id)
            if self.on_trip is not None:
                self.on_trip(
                    plugin_id,
                    f"{count} consecutive failures, disabled automatically; "
                    f"last: {reason}",
                )

    def reset(self, plugin_id: str) -> None:
        self._failures.pop(plugin_id, None)
        self._tripped.discard(plugin_id)


class HookRunner:
    def __init__(
        self,
        registry: ExtensionRegistry,
        breaker: CircuitBreaker,
        *,
        order: Callable[[str], list[str]] = lambda point: [],
        default_timeout: float = DEFAULT_HOOK_TIMEOUT,
    ) -> None:
        self._registry = registry
        self._breaker = breaker
        self._order = order
        self._default_timeout = default_timeout

    async def filter(self, point: str, *args: Any, **kwargs: Any) -> Verdict:
        """Run filter hooks in order, returning at the first rejection; ``Verdict.ok()``
        if all pass."""
        fail_open = self._registry.point(point).fail_open
        for entry in self._registry.hooks(point, self._order(point)):
            ok, result = await self._call(entry, point, args, kwargs)
            if not ok:
                if fail_open:
                    continue
                return Verdict.reject(f"plugin {entry.plugin_id} failed")
            verdict = _as_verdict(result)
            if verdict is None:
                logger.warning(
                    "[Plugin:%s] %s returned an invalid result %r; treating as pass",
                    entry.plugin_id,
                    point,
                    result,
                )
                continue
            if not verdict.accept:
                return verdict
        return Verdict.ok()

    def has_hooks(self, point: str) -> bool:
        return self._registry.has_hooks(point)

    async def transform(
        self,
        point: str,
        value: Any,
        *args: Any,
        expect: type | tuple[type, ...] | None = None,
        check: Check | None = None,
        **kwargs: Any,
    ) -> Any:
        """Pass ``value`` through transform hooks; keep it if a hook fails or returns
        None.

        With ``expect``, results of another type count as hook failures (towards the
        circuit breaker); ``check`` then validates field values. This keeps one
        plugin's bad return value away from later hooks and the host.
        """

        def valid(result: Any) -> bool:
            return (expect is None or isinstance(result, expect)) and (
                check is None or check(result)
            )

        for entry in self._registry.hooks(point, self._order(point)):
            ok, result = await self._call(entry, point, (value, *args), kwargs, valid)
            if not ok or result is None:
                continue
            value = result
        return value

    async def call_provider(
        self,
        plugin_id: str,
        point: str,
        func: Callable[..., Any],
        *args: Any,
        timeout: float | None = None,
        check: Check | None = None,
    ) -> tuple[bool, Any]:
        """Call a plugin Provider method under the same timeout and breaker rules as
        hooks.

        Returns ``(ok, result)``; failures (including ``check``) are already logged
        and counted towards the breaker.
        """
        entry = HookEntry(plugin_id, func, 0, timeout)
        return await self._call(entry, point, args, {}, check)

    def call_provider_sync(
        self,
        plugin_id: str,
        point: str,
        func: Callable[..., Any],
        *args: Any,
        check: Check | None = None,
    ) -> tuple[bool, Any]:
        """Synchronous Provider method calls (e.g. rename strategies): no timeout;
        failure and return validation rules as in :meth:`call_provider`."""
        try:
            result = func(*args)
            _check(result, check)
        except Exception as e:
            self._fail(plugin_id, f"{point}: {type(e).__name__}: {e}")
            return False, None
        self._breaker.record_success(plugin_id)
        return True, result

    async def _call(
        self,
        entry: HookEntry,
        point: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        check: Check | None = None,
    ) -> tuple[bool, Any]:
        timeout = entry.timeout or self._default_timeout
        try:
            result = entry.func(*args, **kwargs)
            if inspect.isawaitable(result):
                result = await asyncio.wait_for(result, timeout)
            _check(result, check)
        except Exception as e:
            self._fail(
                entry.plugin_id,
                (
                    f"{point} timed out ({timeout}s)"
                    if isinstance(e, TimeoutError)
                    else f"{point}: {type(e).__name__}: {e}"
                ),
            )
            return False, None
        self._breaker.record_success(entry.plugin_id)
        return True, result

    def _fail(self, plugin_id: str, reason: str) -> None:
        logger.warning("[Plugin:%s] hook failed: %s", plugin_id, reason)
        self._breaker.record_failure(plugin_id, reason)


def _check(result: Any, check: Check | None) -> None:
    # Validate before recording success: an invalid result must count towards the
    # breaker, not reset the counter and then count once
    if result is not None and check is not None and not check(result):
        raise TypeError(f"returned an invalid result {type(result).__name__}; ignored")


def _as_verdict(result: Any) -> Verdict | None:
    if isinstance(result, Verdict):
        return result
    if isinstance(result, bool):
        return Verdict(result)
    return None
