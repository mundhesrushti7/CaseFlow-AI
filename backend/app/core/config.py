"""Application-wide configuration loaded from environment variables."""

import json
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

    # --- LLM integration (Level 4) -----------------------------------------
    # Master switch. When False the LLM layer is unavailable but the API and
    # the Levels 1-3 features remain fully functional (LLM is optional).
    LLM_ENABLED: bool = False
    # Active provider adapter: "openai" or "gemini".
    LLM_PROVIDER: str = "openai"
    # Optional fallback provider, only used when LLM_ALLOW_FALLBACK is True.
    LLM_FALLBACK_PROVIDER: str | None = None
    LLM_ALLOW_FALLBACK: bool = False

    # Credentials. Never hardcode these; leave blank to keep a provider off.
    OPENAI_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None

    # Model selection per provider.
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_MODEL: str = "gemini-2.0-flash"

    # Default generation parameters.
    LLM_TEMPERATURE: float = 0.0
    LLM_MAX_OUTPUT_TOKENS: int = 1024

    # Reliability / retry policy.
    LLM_REQUEST_TIMEOUT_SECONDS: float = 30.0
    LLM_MAX_RETRY_ATTEMPTS: int = 3
    LLM_RETRY_BASE_DELAY_SECONDS: float = 1.0
    LLM_RETRY_MAX_DELAY_SECONDS: float = 30.0

    # Guardrail input limit (characters) applied to any single untrusted input.
    LLM_MAX_INPUT_CHARS: int = 20000

    # Optional global token budget across the process (None = unlimited).
    LLM_USAGE_BUDGET_TOKENS: int | None = None

    # Optional JSON object overriding the built-in per-model pricing table,
    # e.g. {"openai:gpt-4o-mini": {"input": 0.00015, "output": 0.0006}}.
    LLM_PRICING_JSON: str | None = None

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

    # --- LLM helpers --------------------------------------------------------
    @property
    def llm_provider(self) -> str:
        """Return the configured provider name, normalised."""
        return self.LLM_PROVIDER.strip().lower()

    @property
    def llm_fallback_provider(self) -> str | None:
        """Return the configured fallback provider name, or ``None``."""
        value = (self.LLM_FALLBACK_PROVIDER or "").strip().lower()
        return value or None

    def api_key_for(self, provider: str) -> str | None:
        """Return the API key for ``provider``, or ``None`` when unset."""
        key = {
            "openai": self.OPENAI_API_KEY,
            "gemini": self.GEMINI_API_KEY,
        }.get(provider.strip().lower())
        key = (key or "").strip()
        return key or None

    def model_for(self, provider: str) -> str:
        """Return the configured model name for ``provider``."""
        return {
            "openai": self.OPENAI_MODEL,
            "gemini": self.GEMINI_MODEL,
        }.get(provider.strip().lower(), "")

    def llm_pricing_overrides(self) -> dict[str, object]:
        """Parse ``LLM_PRICING_JSON`` into a dict (empty on any error)."""
        if not self.LLM_PRICING_JSON:
            return {}
        try:
            data = json.loads(self.LLM_PRICING_JSON)
        except (ValueError, TypeError):
            return {}
        return data if isinstance(data, dict) else {}


@lru_cache
def get_settings() -> Settings:
    """Return a cached ``Settings`` instance."""
    return Settings()


settings = get_settings()
