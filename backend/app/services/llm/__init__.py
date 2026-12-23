"""Provider-independent LLM integration layer (Level 4).

Public entry points:

* :class:`LLMService` - text/structured generation with guardrails, retries,
  fallback and usage tracking.
* :class:`LLMProvider` - the interface every provider adapter implements.
* The guardrail helpers in :mod:`app.services.llm.guardrails`.
* The prompt template system in :mod:`app.services.llm.prompts`.

Nothing here performs automatic claim decisions; all AI actions are constrained
by the code-enforced permission policy in ``guardrails``.
"""

from app.services.llm.base import LLMProvider, LLMRequest, ProviderResult
from app.services.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMDisabledError,
    LLMError,
    LLMInputError,
    LLMInputTooLargeError,
    LLMOutputError,
    LLMProviderError,
    LLMQuotaExceededError,
    LLMRateLimitError,
    LLMStructuredOutputError,
    LLMTimeoutError,
    PermissionDeniedError,
)
from app.services.llm.prompts import (
    PromptRegistry,
    PromptTemplate,
    RenderedPrompt,
    UntrustedBlock,
    prompt_registry,
)
from app.services.llm.schemas import (
    ChatMessage,
    LLMStatusResponse,
    MessageRole,
    ProviderStatus,
    TokenUsage,
)
from app.services.llm.service import LLMResult, LLMService, get_llm_service

__all__ = [
    "ChatMessage",
    "LLMAuthenticationError",
    "LLMConfigurationError",
    "LLMDisabledError",
    "LLMError",
    "LLMInputError",
    "LLMInputTooLargeError",
    "LLMOutputError",
    "LLMProvider",
    "LLMProviderError",
    "LLMQuotaExceededError",
    "LLMRateLimitError",
    "LLMRequest",
    "LLMResult",
    "LLMService",
    "LLMStatusResponse",
    "LLMStructuredOutputError",
    "LLMTimeoutError",
    "MessageRole",
    "PermissionDeniedError",
    "PromptRegistry",
    "PromptTemplate",
    "ProviderResult",
    "ProviderStatus",
    "RenderedPrompt",
    "TokenUsage",
    "UntrustedBlock",
    "get_llm_service",
    "prompt_registry",
]
