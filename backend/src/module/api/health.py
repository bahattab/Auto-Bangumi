"""Unauthenticated liveness probe for container/orchestrator health checks.

Unlike /status in program.py, this route is not mounted under the /api/v1 prefix and
does not depend on get_current_user, so external probes such as Docker HEALTHCHECK
can access it directly.
"""

import logging

from fastapi import APIRouter
from sqlalchemy import text

from module.conf import VERSION
from module.database import Database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    """Liveness probe: always returns 200; db_ok reflects whether a simple query
    succeeded."""
    try:
        async with Database() as db:
            await db.session.execute(text("SELECT 1"))
        db_ok = True
    except Exception as e:
        logger.warning(f"DB check failed: {e}")
        db_ok = False
    return {"status": "ok", "version": VERSION, "db_ok": db_ok}
