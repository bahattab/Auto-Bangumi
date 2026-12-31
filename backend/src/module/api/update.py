"""In-app update API: check / apply / roll back.

All three endpoints require ``get_current_user``. A successful ``apply`` or
``rollback`` schedules a delayed exit: ``config/updates/.restart`` is written first,
so the loop inside the entrypoint applies the overlay again and restarts the app.

The exit lives in ``schedule_restart`` so that tests can stub it and assert that a
restart was scheduled without exiting the process.
"""

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from module.conf import settings
from module.core import AppContext
from module.notification import UpdateAppliedEvent
from module.security.api import get_current_user
from module.update.updater import ApplyResult, updater

from .deps import get_context

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/update", tags=["update"], dependencies=[Depends(get_current_user)]
)


# Delay before exiting, so the HTTP response and the last SSE progress frame go out.
_RESTART_DELAY_SECONDS = 1.5
RESTART_SENTINEL = Path("config") / "updates" / ".restart"
_RESTART_TASKS: set[asyncio.Task] = set()


def _request_restart() -> None:
    """Ask the entrypoint loop to restart the process and apply the overlay again."""
    logger.info("restarting process to apply update")
    RESTART_SENTINEL.parent.mkdir(parents=True, exist_ok=True)
    RESTART_SENTINEL.touch()
    os.kill(os.getpid(), signal.SIGINT)


async def _delayed_restart() -> None:
    await asyncio.sleep(_RESTART_DELAY_SECONDS)
    _request_restart()


def schedule_restart() -> None:
    """Schedule a delayed restart (a separate function so that tests can stub it)."""
    task = asyncio.create_task(_delayed_restart())
    _RESTART_TASKS.add(task)
    task.add_done_callback(_RESTART_TASKS.discard)


@router.get("/check")
async def check_update(channel: str | None = None, force: bool = False):
    """Return the latest GitHub release, the update hint and the local overlay state.

    ``force=True`` (the user clicked "Check for updates") bypasses the 15-minute
    result cache; the automatic check on the settings page uses ``force=False`` so
    the GitHub API is not called too often.
    """
    ch = channel or settings.update.channel
    result = await updater.check_update(ch, force=force)
    return result.model_dump()


async def _notify_apply_result(ctx: AppContext, result) -> None:
    """Store the result in the notification center, before the restart is scheduled."""
    try:
        await ctx.notifier.send_event(
            UpdateAppliedEvent(
                version=result.version or "",
                success=result.success,
                message=result.message or "",
            )
        )
    except Exception:
        logger.warning("Failed to emit update-result notification", exc_info=True)


@router.post("/apply")
async def apply_update(
    channel: str | None = None, ctx: AppContext = Depends(get_context)
):
    """Download and install the latest update; on success, schedule a restart."""
    if getattr(sys, "frozen", False):
        # The code is inside the .exe: an overlay in config/updates is never loaded
        result = ApplyResult(
            success=False,
            message="Download the new AutoBangumi.exe to update this version.",
        )
        return JSONResponse(status_code=400, content=result.model_dump())
    ch = channel or settings.update.channel
    result = await updater.apply_update(ch)
    await _notify_apply_result(ctx, result)
    if result.success and result.restart_required:
        schedule_restart()
    return JSONResponse(
        status_code=200 if result.success else 400,
        content=result.model_dump(),
    )


@router.post("/rollback")
async def rollback_update(ctx: AppContext = Depends(get_context)):
    """Roll back to the previous overlay (or the image version), then restart."""
    result = await updater.rollback()
    await _notify_apply_result(ctx, result)
    if result.success and result.restart_required:
        schedule_restart()
    return JSONResponse(
        status_code=200 if result.success else 400,
        content=result.model_dump(),
    )
