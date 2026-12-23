"""Consistent application-level exceptions for the LLM layer.

Every provider/transport failure is translated into one of these so callers and
API clients never see raw SDK exceptions, provider stack traces or secrets.
They extend :class:`AppError`, so if they surface through an endpoint the API
layer maps them to a consistent ``{"detail": "..."}`` response.
"""

from __future__ import annotations

from app.core.exceptions import AppError


class LLMError(AppError):
    """Base class for all LLM-layer errors."""

    status_code = 502
    # Whether the orchestrator may retry the request. Only *transient*
    # failures are retryable; authentication/configuration errors never are.
    retryable: bool = False

    def __init__(self, detail: str, *, retry_after: float | None = None) -> None:
        super().__init__(detail)
        # Optional provider-guided delay (seconds) before a retry.
        self.retry_after = retry_after
        # Number of retries already performed when this error was raised.
        self.retry_count = 0


class LLMConfigurationError(LLMError):
    """The LLM layer is misconfigured (missing key, unknown provider, ...).

    Permanent: never retried.
    """

    status_code = 500
    retryable = False


class LLMDisabledError(LLMConfigurationError):
    """LLM features are disabled or no provider is configured/available."""

    status_code = 503


class LLMAuthenticationError(LLMError):
    """The provider rejected our credentials. Permanent - never retried."""

    status_code = 502
    retryable = False


class LLMProviderError(LLMError):
    """A provider/network/availability failure (transient, retryable)."""

    status_code = 502
    retryable = True


class LLMRateLimitError(LLMProviderError):
    """The provider rate limit was hit (retryable; honour ``retry_after``)."""

    status_code = 429


class LLMQuotaExceededError(LLMProviderError):
    """Provider quota or the configured token budget is exhausted."""

    status_code = 429


class LLMTimeoutError(LLMProviderError):
    """The provider did not respond within the configured timeout."""

    status_code = 504


class LLMOutputError(LLMError):
    """AI output failed validation or grounding rules. Permanent per request."""

    status_code = 502
    retryable = False


class LLMStructuredOutputError(LLMOutputError):
    """A structured response could not be parsed/validated within the budget."""


class LLMInputError(AppError):
    """An input request failed guardrail validation (client error)."""

    status_code = 400


class LLMInputTooLargeError(LLMInputError):
    """An input exceeded the configured size limit."""

    status_code = 413


class PermissionDeniedError(AppError):
    """An AI action is not permitted by the central role policy."""

    status_code = 403


__all__ = [
    "LLMAuthenticationError",
    "LLMConfigurationError",
    "LLMDisabledError",
    "LLMError",
    "LLMInputError",
    "LLMInputTooLargeError",
    "LLMOutputError",
    "LLMProviderError",
    "LLMQuotaExceededError",
    "LLMRateLimitError",
    "LLMStructuredOutputError",
    "LLMTimeoutError",
    "PermissionDeniedError",
]
