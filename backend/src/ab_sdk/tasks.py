"""Scheduled task contract."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class ScheduledTask:
    """A task run periodically by the host scheduler.

    ``run`` executes, waits ``interval`` seconds, then runs again; ``interval`` and
    ``enabled`` may be callables re-read each round, to follow plugin config changes.
    With ``initial_delay`` > 0 it waits before the first run. Tasks run only while the
    program runs (started and stopped with builtins such as RSS refresh), and failures
    count towards the breaker. Provider ids need only be unique within the plugin:
    reloading or unloading one plugin never replaces or stops same-named tasks of
    others.
    """

    run: Callable[[], Awaitable[None]]
    interval: float | Callable[[], float]
    initial_delay: float = 0.0
    enabled: Callable[[], bool] | None = None
