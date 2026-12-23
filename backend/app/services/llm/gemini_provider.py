"""Google Gemini provider adapter (official ``google-genai`` Python SDK).

All Gemini SDK usage lives here. SDK failures are translated into the LLM
exception hierarchy so callers never see SDK types or provider stack traces.
SDK-level retries are left disabled because retry/backoff is owned by
:class:`~app.services.llm.service.LLMService`.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.llm.base import LLMProvider, LLMRequest, ProviderResult
from app.services.llm.exceptions import (
    LLMAuthenticationError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.services.llm.schemas import TokenUsage

logger = logging.getLogger(__name__)


class GeminiProvider(LLMProvider):
    """Adapter around the ``google-genai`` ``Client`` (async surface)."""

    name = "gemini"
    supports_structured_output = True

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        timeout: float,
        client: Any | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip() or None
        self._model = model
        self._timeout = timeout
        self._client = client

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    @staticmethod
    def _build_config(request: LLMRequest) -> Any:
        from google.genai import types

        kwargs: dict[str, Any] = {}
        if request.system:
            kwargs["system_instruction"] = request.system
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            kwargs["max_output_tokens"] = request.max_output_tokens
        if request.json_mode:
            kwargs["response_mime_type"] = "application/json"
        return types.GenerateContentConfig(**kwargs)

    async def generate(self, request: LLMRequest) -> ProviderResult:
        if not self.is_configured():
            raise LLMAuthenticationError("Gemini API key is not configured.")

        from google import genai  # noqa: F401 - ensures import errors surface here

        model = request.model or self._model
        contents = [m.content for m in request.messages]
        config = self._build_config(request)

        client = self._get_client()
        try:
            response = await client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - normalised below
            raise self._translate(exc) from exc

        text = self._extract_text(response)
        usage = self._extract_usage(response)
        finish_reason = self._extract_finish_reason(response)
        return ProviderResult(
            text=text,
            provider=self.name,
            model=model,
            usage=usage,
            finish_reason=finish_reason,
        )

    @staticmethod
    def _extract_text(response: Any) -> str:
        text = getattr(response, "text", None)
        if isinstance(text, str):
            return text
        # Fallback: read the first candidate's first part.
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) or []
            if parts:
                return getattr(parts[0], "text", "") or ""
        return ""

    @staticmethod
    def _extract_usage(response: Any) -> TokenUsage:
        meta = getattr(response, "usage_metadata", None)
        if meta is None:
            return TokenUsage()
        return TokenUsage(
            input_tokens=getattr(meta, "prompt_token_count", None),
            output_tokens=getattr(meta, "candidates_token_count", None),
            total_tokens=getattr(meta, "total_token_count", None),
            estimated=False,
        )

    @staticmethod
    def _extract_finish_reason(response: Any) -> str | None:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return None
        reason = getattr(candidates[0], "finish_reason", None)
        if reason is None:
            return None
        name = getattr(reason, "name", None)
        return name or str(reason)

    @staticmethod
    def _translate(exc: Exception) -> Exception:
        """Map a google-genai / httpx exception to the LLM exception hierarchy."""
        # google-genai API errors expose ``code`` (int status).
        code = getattr(exc, "code", None)
        if isinstance(code, int):
            if code in (401, 403):
                return LLMAuthenticationError(
                    "Gemini rejected the configured credentials."
                )
            if code == 429:
                return LLMRateLimitError("Gemini rate limit or quota exceeded.")
            if code == 400:
                error = LLMProviderError("Gemini rejected the request as invalid.")
                error.retryable = False
                return error
            if code >= 500:
                return LLMProviderError(f"Gemini server error (HTTP {code}).")
            error = LLMProviderError(f"Gemini request failed (HTTP {code}).")
            error.retryable = False
            return error

        # Network-level failures surface as httpx exceptions.
        try:
            import httpx

            if isinstance(exc, httpx.TimeoutException):
                return LLMTimeoutError("Gemini request timed out.")
            if isinstance(exc, httpx.TransportError):
                return LLMProviderError("Could not reach the Gemini API.")
        except Exception:  # noqa: BLE001
            pass

        return LLMProviderError("Unexpected error while calling the Gemini API.")


__all__ = ["GeminiProvider"]
