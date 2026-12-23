"""Application-wide configuration loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings.

    Values are read from environment variables (or a local ``.env`` file).
    Sensible development defaults are provided so the app can start without a
    fully populated environment.
    """

    model_config = SettingsConfigDict(
        # Look for a .env in the working dir first, then the repository root
        # (handy when uvicorn is started from inside ``backend/``).
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application metadata
    PROJECT_NAME: str = "CaseFlow AI"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"

    # Database (SQLAlchemy async URL, asyncpg driver)
    DATABASE_URL: str = (
        "postgresql+asyncpg://caseflow:caseflow@localhost:5432/caseflow"
    )

    # Comma-separated list of allowed CORS origins (frontend dev server).
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origins(self) -> list[str]:
        """Return ``CORS_ORIGINS`` parsed into a clean list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached ``Settings`` instance."""
    return Settings()


settings = get_settings()
