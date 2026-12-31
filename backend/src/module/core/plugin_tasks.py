"""Sync tasks registered by plugins via points.SCHEDULED_TASK into the scheduler."""

import logging

from ab_sdk import points
from ab_sdk.tasks import ScheduledTask
from module.plugin.registry import ExtensionRegistry, ProviderEntry
from module.plugin.runner import CircuitBreaker

from .scheduler import PeriodicTask, Scheduler

logger = logging.getLogger(__name__)


class PluginTasks:
    def __init__(
        self,
        scheduler: Scheduler,
        registry: ExtensionRegistry,
        breaker: CircuitBreaker,
    ) -> None:
        self._scheduler = scheduler
        self._registry = registry
        self._breaker = breaker
        self._current: dict[str, tuple[ProviderEntry, PeriodicTask]] = {}

    async def sync(self) -> None:
        """Called after plugins are loaded/reloaded/disabled: remove stale tasks and
        register new ones.

        Change is detected by ProviderEntry object identity: a plugin reloaded due to
        a config change registers new entries, and the old tasks are replaced by
        tasks bound to the new plugin instance.
        """
        entries = self._registry.providers(points.SCHEDULED_TASK)
        for task_id, (entry, task) in list(self._current.items()):
            if entries.get(task_id) is not entry:
                del self._current[task_id]
                await self._scheduler.remove(task)
        for task_id, entry in entries.items():
            if task_id in self._current:
                continue
            new_task = self._build(task_id, entry)
            if new_task is not None:
                self._current[task_id] = (entry, new_task)
                self._scheduler.add(new_task)

    def _build(self, task_id: str, entry: ProviderEntry) -> PeriodicTask | None:
        plugin_id = entry.plugin_id
        try:
            spec: ScheduledTask = entry.factory()
            spec_run, interval_src = spec.run, spec.interval
            initial_delay = float(spec.initial_delay)
            enabled = spec.enabled or (lambda: True)

            def read_interval() -> float:
                src = interval_src
                if isinstance(src, (int, float)) or not callable(src):
                    return float(src)
                return float(src())

            # The interval is supplied by plugin code and read only inside the
            # guarded run(); the scheduler gets a validated value, so plugin errors
            # do not break the scheduling loop
            interval = read_interval()
        except Exception as e:
            reason = f"{points.SCHEDULED_TASK} {entry.id}: {type(e).__name__}: {e}"
            logger.warning(
                "[Plugin:%s] Failed to create scheduled task: %s", plugin_id, reason
            )
            self._breaker.record_failure(plugin_id, reason)
            return None

        async def run() -> None:
            # enabled and interval are re-read every round (ScheduledTask contract);
            # the scheduler reads enabled only at startup, so the task is always
            # started and idles when disabled
            nonlocal interval
            try:
                ran = enabled()
                if ran:
                    await spec_run()
                interval = read_interval()
            except Exception as e:
                reason = f"scheduled task {entry.id}: {type(e).__name__}: {e}"
                logger.warning("[Plugin:%s] %s", plugin_id, reason)
                self._breaker.record_failure(plugin_id, reason)
                return
            if ran:
                self._breaker.record_success(plugin_id)

        return PeriodicTask(
            name=f"plugin:{task_id}",
            run=run,
            interval=lambda: interval,
            initial_delay=initial_delay,
        )
