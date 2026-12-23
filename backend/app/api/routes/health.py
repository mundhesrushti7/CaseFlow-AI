"""Health-check endpoint used for liveness/readiness probing."""

import logging

from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine

logger = logging.getLogger(__name__)

router = APIRouter()


async def _check_database() -> str:
    """Return ``"connected"`` if PostgreSQL is reachable, else ``"unavailable"``.

    The check never raises: a health endpoint must always respond so callers can
    distinguish "process is up" from "database is down".
    """
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return "connected"
    except Exception as exc:  # noqa: BLE001 - health checks must not crash
        logger.warning("Database health check failed: %s", exc)
        return "unavailable"


@router.get("/health", summary="Service health check")
async def health_check() -> dict[str, str]:
    """Report service liveness and database connectivity."""
    return {
        "status": "ok",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "database": await _check_database(),
    }
