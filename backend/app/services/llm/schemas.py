"""Pydantic models shared across the LLM layer.

These are the *internal* request/response contracts (provider-independent) plus
the response models for the guarded internal status endpoint. Provider SDK
objects never leave their adapters - everything crossing a boundary is one of
these plain models.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class MessageRole(str, Enum):
    """Role of a chat message (provider-independent)."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(BaseModel):
    """A single chat message passed to a provider adapter."""

    model_config = ConfigDict(frozen=True)

    role: MessageRole
    content: str


class TokenUsage(BaseModel):
    """Normalised token accounting for a single generation call.

    ``estimated`` is ``True`` when the numbers were derived locally instead of
    being reported by the provider, so downstream consumers can label them.
    """

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated: bool = False

    @property
    def has_counts(self) -> bool:
        """Whether any token count is available."""
        return any(
            value is not None
            for value in (self.input_tokens, self.output_tokens, self.total_tokens)
        )


class ProviderStatus(BaseModel):
    """Availability summary of a single provider adapter."""

    provider: str
    model: str
    configured: bool
    supports_structured_output: bool
    is_active: bool = False
    is_fallback: bool = False


class LLMStatusResponse(BaseModel):
    """Response for the guarded internal LLM status endpoint.

    Deliberately exposes only non-sensitive configuration (never keys).
    """

    enabled: bool
    provider: str | None = None
    model: str | None = None
    available: bool = False
    structured_output: bool = False
    fallback_enabled: bool = False
    fallback_provider: str | None = None
    providers: list[ProviderStatus] = Field(default_factory=list)
    max_input_chars: int
    has_usage_budget: bool = False


__all__ = [
    "ChatMessage",
    "LLMStatusResponse",
    "MessageRole",
    "ProviderStatus",
    "TokenUsage",
]
