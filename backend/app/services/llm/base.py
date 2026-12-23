"""Provider-independent interface for the LLM layer.

Every provider adapter implements :class:`LLMProvider` and returns a normalised
:class:`ProviderResult`. Application services depend only on this interface, so
provider SDK objects and protocol details never leak out of the adapters.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from app.services.llm.schemas import ChatMessage, TokenUsage


@dataclass(slots=True)
class LLMRequest:
    """A provider-independent generation request.

    ``json_mode`` asks the adapter to request JSON output where the provider
    supports it; parsing/validation still happens in the structured-output
    layer, not in the adapter.
    """

    messages: list[ChatMessage]
    system: str | None = None
    model: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    json_mode: bool = False
    correlation_id: str | None = None


@dataclass(slots=True)
class ProviderResult:
    """A normalised provider response.

    Any subset of token counts may be missing; callers must treat ``None`` as
    "unknown" rather than zero.
    """

    text: str
    provider: str
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    finish_reason: str | None = None
    raw: dict[str, Any] | None = None

    @property
    def truncated(self) -> bool:
        """Whether the provider stopped because the token limit was reached."""
        reason = (self.finish_reason or "").strip().lower()
        return reason in {"length", "max_tokens", "max_output_tokens", "truncated"}

    @property
    def is_empty(self) -> bool:
        """Whether the provider returned no meaningful text."""
        return not self.text.strip()


class LLMProvider(ABC):
    """Common interface implemented by every provider adapter."""

    #: Short provider identifier, e.g. ``"openai"`` / ``"gemini"``.
    name: str = "base"
    #: Whether the provider can be asked for structured JSON output.
    supports_structured_output: bool = True

    @abstractmethod
    def is_configured(self) -> bool:
        """Return ``True`` when the adapter has the credentials it needs."""

    @abstractmethod
    async def generate(self, request: LLMRequest) -> ProviderResult:
        """Run a generation call and return a normalised result.

        Implementations must translate all SDK failures into the LLM exception
        hierarchy (``app.services.llm.exceptions``).
        """

    def default_model(self) -> str:
        """Return the model this adapter was configured with."""
        return getattr(self, "_model", "")


# Type alias kept for readability in signatures that take a response schema.
ResponseSchema = type[BaseModel]


__all__ = ["LLMProvider", "LLMRequest", "ProviderResult", "ResponseSchema"]
