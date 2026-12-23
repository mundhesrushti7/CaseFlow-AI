"""CaseFlow AI - FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (registers ORM models on Base.metadata)
from app.api.errors import register_exception_handlers
from app.api.router import api_router
from app.core.config import settings
from app.services.llm import factory as llm_factory


def create_app() -> FastAPI:
    """Build and configure the FastAPI application.

    Kept as a factory so tests can create isolated app instances.
    """
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description=(
            "AI-powered multi-agent insurance claim processing and "
            "intelligence system."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)

    # Validate optional LLM configuration at startup. Problems are logged as
    # warnings only: an unconfigured optional provider must never stop the app.
    llm_factory.validate_configuration()
    return app


app = create_app()
