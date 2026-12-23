"""OpenAI provider adapter (official ``openai`` Python SDK).

All OpenAI SDK usage lives here. Failures are translated into the LLM exception
hierarchy so callers never see SDK types, provider stack traces or secrets.
Provider SDK retries are disabled (``max_retries=0``); retry/backoff is owned
by :class:`~app.services.llm.service.LLMService` so behaviour is consistent
across providers.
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
from app.services.llm.schemas import MessageRole, TokenUsage

logger = logging.getLogger(__name__)


def _retry_after_seconds(exc: Exception) -> float | None:
    """Best-effort read of a provider ``retry-after`` hint (in seconds)."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    try:
        value = headers.get("retry-after")
    except Exception:  # noqa: BLE001 - header access must never crash
        return None
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


class OpenAIProvider(LLMProvider):
    """Adapter around ``openai.AsyncOpenAI``."""

    name = "openai"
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
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                api_key=self._api_key,
                timeout=self._timeout,
                max_retries=0,
            )
        return self._client

    @staticmethod
    def _build_messages(request: LLMRequest) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for message in request.messages:
            messages.append({"role": message.role.value, "content": message.content})
        return messages

    async def generate(self, request: LLMRequest) -> ProviderResult:
        if not self.is_configured():
            raise LLMAuthenticationError("OpenAI API key is not configured.")

        model = request.model or self._model
        payload: dict[str, Any] = {
            "model": model,
            "messages": self._build_messages(request),
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            payload["max_tokens"] = request.max_output_tokens
        if request.json_mode:
            payload["response_format"] = {"type": "json_object"}

        client = self._get_client()
        try:
            completion = await client.chat.completions.create(**payload)
        except Exception as exc:  # noqa: BLE001 - normalised below
            raise self._translate(exc) from exc

        choice = completion.choices[0]
        content = choice.message.content or ""
        usage_obj = getattr(completion, "usage", None)
        usage = TokenUsage(
            input_tokens=getattr(usage_obj, "prompt_tokens", None),
            output_tokens=getattr(usage_obj, "completion_tokens", None),
            total_tokens=getattr(usage_obj, "total_tokens", None),
            estimated=False,
        )
        return ProviderResult(
            text=content,
            provider=self.name,
            model=model,
            usage=usage,
            finish_reason=getattr(choice, "finish_reason", None),
        )

    @staticmethod
    def _translate(exc: Exception) -> Exception:
        """Map an OpenAI SDK exception to the LLM exception hierarchy."""
        from openai import (
            APIConnectionError,
            APIStatusError,
            APITimeoutError,
            AuthenticationError,
            BadRequestError,
            PermissionDeniedError,
            RateLimitError,
        )

        if isinstance(exc, (AuthenticationError, PermissionDeniedError)):
            return LLMAuthenticationError("OpenAI rejected the configured credentials.")
        if isinstance(exc, RateLimitError):
            return LLMRateLimitError(
                "OpenAI rate limit exceeded.", retry_after=_retry_after_seconds(exc)
            )
        if isinstance(exc, APITimeoutError):
            return LLMTimeoutError("OpenAI request timed out.")
        if isinstance(exc, APIConnectionError):
            return LLMProviderError("Could not reach the OpenAI API.")
        if isinstance(exc, BadRequestError):
            error = LLMProviderError("OpenAI rejected the request as invalid.")
            error.retryable = False
            return error
        if isinstance(exc, APIStatusError):
            status = getattr(exc, "status_code", None)
            if status is not None and status >= 500:
                return LLMProviderError(f"OpenAI server error (HTTP {status}).")
            error = LLMProviderError(f"OpenAI request failed (HTTP {status}).")
            error.retryable = False
            return error
        return LLMProviderError("Unexpected error while calling the OpenAI API.")


# Keep the role import referenced for readability/documentation purposes.
_ = MessageRole

__all__ = ["OpenAIProvider"]
