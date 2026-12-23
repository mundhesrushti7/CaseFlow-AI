"""Application-wide configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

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

    # --- Document uploads (Level 3) ----------------------------------------
    # Local directory where uploaded documents are stored. Treated as untrusted
    # input; files are never executed.
    UPLOAD_DIR: str = "uploads"
    # Maximum accepted upload size in megabytes.
    MAX_UPLOAD_SIZE_MB: int = 10
    # Comma-separated list of allowed file extensions.
    ALLOWED_UPLOAD_EXTENSIONS: str = ".pdf,.png,.jpg,.jpeg"

    # --- OCR (Tesseract) -----------------------------------------------------
    # Optional explicit path to the tesseract executable. When empty the
    # executable is resolved from PATH (pytesseract default).
    TESSERACT_CMD: str | None = None
    OCR_LANGUAGE: str = "eng"
    # Hard timeout (seconds) for a single OCR call, to bound resource usage.
    OCR_TIMEOUT_SECONDS: int = 120

    # --- PDF processing limits ----------------------------------------------
    # Maximum number of PDF pages processed in a single document.
    PDF_MAX_PAGES: int = 50
    # Below this many extractable characters a PDF is treated as "scanned" and
    # falls back to OCR.
    PDF_MIN_TEXT_CHARS: int = 40
    # Render resolution used when rasterising PDF pages for OCR.
    PDF_RENDER_DPI: int = 200

    @property
    def cors_origins(self) -> list[str]:
        """Return ``CORS_ORIGINS`` parsed into a clean list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def allowed_extensions(self) -> set[str]:
        """Return ``ALLOWED_UPLOAD_EXTENSIONS`` as a lower-cased set."""
        return {
            ext.strip().lower()
            for ext in self.ALLOWED_UPLOAD_EXTENSIONS.split(",")
            if ext.strip()
        }

    @property
    def max_upload_size_bytes(self) -> int:
        """Return ``MAX_UPLOAD_SIZE_MB`` converted to bytes."""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        """Return the absolute upload directory (not created here)."""
        path = Path(self.UPLOAD_DIR).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        return path


@lru_cache
def get_settings() -> Settings:
    """Return a cached ``Settings`` instance."""
    return Settings()


settings = get_settings()
