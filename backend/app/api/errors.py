"""Registers consistent exception handlers on the FastAPI application."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError


def register_exception_handlers(app: FastAPI) -> None:
    """Attach handlers that turn exceptions into ``{"detail": "..."}`` JSON."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(IntegrityError)
    async def _handle_integrity_error(
        _request: Request, _exc: IntegrityError
    ) -> JSONResponse:
        # Safety net; services normally translate IntegrityError themselves.
        return JSONResponse(
            status_code=409, content={"detail": "Database integrity error."}
        )
