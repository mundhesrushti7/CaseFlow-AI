"""Reusable internal LLM service.

This is the single entry point application code (and, later, agents) calls.
It ties together provider selection, guardrails, structured-output validation,
bounded retries with exponential backoff, provider fallback and usage tracking,
and always raises the consistent application-level exceptions from
``app.services.llm.exceptions`` - never raw SDK errors.

It deliberately exposes no public, unrestricted endpoint: it is an internal
service object only.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.llm import factory, structured as structured_io, usage as usage_io
from app.services.llm.base import LLMProvider, LLMRequest, ProviderResult, ResponseSchema
from app.services.llm.exceptions import (
    LLMError,
    LLMInputError,
    LLMQuotaExceededError,
    LLMStructuredOutputError,
)
from app.services.llm.guardrails import (
    UNTRUSTED_DATA_NOTICE,
    delimit_untrusted_content,
    guard_system_instruction,
    validate_untrusted_text,
)
from app.services.llm.prompts import PromptTemplate, UntrustedBlock
from app.services.llm.schemas import (
    ChatMessage,
    LLMStatusResponse,
    MessageRole,
    TokenUsage,
)

logger = logging.getLogger(__name__)

# Bounded number of re-prompts allowed after a schema validation failure.
MAX_VALIDATION_ATTEMPTS = 2


@dataclass(slots=True)
class LLMResult:
    """A normalised, guardrailed result returned by :class:`LLMService`."""

    text: str
    provider: str
    model: str
    usage: TokenUsage
    latency_ms: float
    retry_count: int = 0
    finish_reason: str | None = None
    structured: BaseModel | None = None
    correlation_id: str | None = None

    @property
    def truncated(self) -> bool:
        """Whether the provider stopped because the token limit was reached."""
        reason = (self.finish_reason or "").strip().lower()
        return reason in {"length", "max_tokens", "max_output_tokens", "truncated"}


@dataclass(slots=True)
class _Completion:
    """Internal: a single provider completion plus timing/retry metadata."""

    result: ProviderResult
    latency_ms: float
    retry_count: int = 0


class LLMService:
    """Provider-independent service for text and structured generation."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        fallback_provider: LLMProvider | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        # Explicit provider overrides are used by tests; production code resolves
        # adapters from configuration.
        self._provider_override = provider
        self._fallback_override = fallback_provider
        self._sleep = sleep or asyncio.sleep

    # --- provider resolution ------------------------------------------------
    def _resolve_provider(self, provider_name: str | None) -> LLMProvider:
        if self._provider_override is not None:
            return self._provider_override
        if provider_name:
            return factory.get_provider(provider_name)
        return factory.get_primary_provider()

    def _resolve_fallback(self) -> LLMProvider | None:
        if self._fallback_override is not None:
            return self._fallback_override
        return factory.get_fallback_provider()

    # --- reliability --------------------------------------------------------
    @staticmethod
    def _backoff_delay(attempt: int, retry_after: float | None) -> float:
        cap = settings.LLM_RETRY_MAX_DELAY_SECONDS
        if retry_after is not None:
            return max(0.0, min(retry_after, cap))
        base = settings.LLM_RETRY_BASE_DELAY_SECONDS
        return min(base * (2 ** (attempt - 1)), cap)

    async def _complete(self, provider: LLMProvider, request: LLMRequest) -> _Completion:
        """Call ``provider`` with bounded retries and exponential backoff."""
        max_attempts = max(1, settings.LLM_MAX_RETRY_ATTEMPTS)
        attempt = 0
        while True:
            attempt += 1
            start = time.perf_counter()
            try:
                result = await provider.generate(request)
            except LLMError as exc:
                if not exc.retryable or attempt >= max_attempts:
                    raise
                delay = self._backoff_delay(attempt, exc.retry_after)
                logger.warning(
                    "LLM provider %s failed (attempt %d/%d); retrying in %.2fs: %s",
                    provider.name,
                    attempt,
                    max_attempts,
                    delay,
                    exc.detail,
                )
                await self._sleep(delay)
                continue
            latency_ms = (time.perf_counter() - start) * 1000
            return _Completion(result=result, latency_ms=latency_ms, retry_count=attempt - 1)

    async def _complete_with_fallback(
        self, provider: LLMProvider, fallback: LLMProvider | None, request: LLMRequest
    ) -> _Completion:
        """Complete via ``provider``; on a retryable failure try the fallback.

        Fallback only happens when an explicit fallback policy is configured.
        Permanent errors (auth/config) never trigger a fallback. The same
        request (and therefore the same requested schema/validation) is used.
        """
        try:
            return await self._complete(provider, request)
        except LLMError as exc:
            if fallback is None or fallback is provider or not exc.retryable:
                raise
            logger.warning(
                "Primary LLM provider %s failed; trying configured fallback %s.",
                provider.name,
                fallback.name,
            )
            return await self._complete(fallback, request)

    # --- guardrails ---------------------------------------------------------
    def _build_prompt(
        self,
        instruction: str,
        system: str | None,
        untrusted: Sequence[UntrustedBlock] | None,
    ) -> tuple[str | None, str]:
        """Validate/sanitise inputs and keep untrusted content delimited.

        The trusted ``instruction``/``system`` are never mixed with untrusted
        content; untrusted blocks are validated, sanitised and fenced.
        """
        if not isinstance(instruction, str) or not instruction.strip():
            raise LLMInputError("The instruction must not be empty.")

        parts = [instruction]
        has_untrusted = False
        for block in untrusted or []:
            content = validate_untrusted_text(
                block.content, field=f"{block.label.lower()} content"
            )
            parts.append(delimit_untrusted_content(content, label=block.label))
            has_untrusted = True

        user = "\n\n".join(parts)
        if has_untrusted:
            final_system = guard_system_instruction(system) if system else UNTRUSTED_DATA_NOTICE
        else:
            final_system = system
        return final_system, user

    def _check_budget(self) -> None:
        if usage_io.usage_budget.exceeded:
            raise LLMQuotaExceededError(
                "The configured LLM usage budget has been exhausted."
            )

    # --- usage tracking -----------------------------------------------------
    @staticmethod
    def _effective_total(usage: TokenUsage) -> int | None:
        if usage.total_tokens is not None:
            return usage.total_tokens
        if usage.input_tokens is not None or usage.output_tokens is not None:
            return (usage.input_tokens or 0) + (usage.output_tokens or 0)
        return None

    async def _track(
        self,
        completion: _Completion,
        *,
        claim_id: Any | None,
        agent_name: str,
        session: AsyncSession | None,
        correlation_id: str | None,
    ) -> None:
        """Record usage/cost without ever affecting the caller's success.

        Tracking is best-effort: any failure is logged and swallowed.
        """
        result = completion.result
        try:
            usage_io.usage_budget.record(self._effective_total(result.usage))
        except Exception:  # noqa: BLE001 - budget tracking is advisory
            pass
        try:
            await usage_io.record_usage(
                session,
                claim_id=claim_id,
                agent_name=agent_name,
                provider=result.provider,
                model=result.model,
                usage=result.usage,
                correlation_id=correlation_id,
            )
        except Exception as exc:  # noqa: BLE001 - never break the caller
            logger.warning("LLM usage tracking skipped: %s", exc)

    # --- generation parameters ---------------------------------------------
    @staticmethod
    def _resolve_generation_params(
        temperature: float | None, max_output_tokens: int | None
    ) -> tuple[float, int]:
        temp = settings.LLM_TEMPERATURE if temperature is None else temperature
        tokens = (
            settings.LLM_MAX_OUTPUT_TOKENS
            if max_output_tokens is None
            else max_output_tokens
        )
        return temp, tokens

    # --- public API ---------------------------------------------------------
    async def generate_text(
        self,
        instruction: str,
        *,
        system: str | None = None,
        untrusted: Sequence[UntrustedBlock] | None = None,
        provider_name: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        claim_id: Any | None = None,
        agent_name: str = "llm",
        session: AsyncSession | None = None,
        correlation_id: str | None = None,
    ) -> LLMResult:
        """Generate free-form text with input guardrails applied."""
        correlation_id = correlation_id or uuid.uuid4().hex
        final_system, user = self._build_prompt(instruction, system, untrusted)
        temp, tokens = self._resolve_generation_params(temperature, max_output_tokens)
        request = LLMRequest(
            messages=[ChatMessage(role=MessageRole.USER, content=user)],
            system=final_system,
            model=model,
            temperature=temp,
            max_output_tokens=tokens,
            json_mode=False,
            correlation_id=correlation_id,
        )

        provider = self._resolve_provider(provider_name)
        fallback = self._resolve_fallback()
        self._check_budget()

        completion = await self._complete_with_fallback(provider, fallback, request)
        await self._track(
            completion,
            claim_id=claim_id,
            agent_name=agent_name,
            session=session,
            correlation_id=correlation_id,
        )
        return LLMResult(
            text=completion.result.text,
            provider=completion.result.provider,
            model=completion.result.model,
            usage=completion.result.usage,
            latency_ms=completion.latency_ms,
            retry_count=completion.retry_count,
            finish_reason=completion.result.finish_reason,
            correlation_id=correlation_id,
        )

    async def generate_structured(
        self,
        instruction: str,
        schema: ResponseSchema,
        *,
        system: str | None = None,
        untrusted: Sequence[UntrustedBlock] | None = None,
        provider_name: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        claim_id: Any | None = None,
        agent_name: str = "llm",
        session: AsyncSession | None = None,
        correlation_id: str | None = None,
        max_validation_attempts: int = MAX_VALIDATION_ATTEMPTS,
    ) -> LLMResult:
        """Generate and validate structured output against a Pydantic schema.

        Validation is retried a bounded number of times (never indefinitely);
        after the budget is exhausted an :class:`LLMStructuredOutputError` is
        raised. Invalid fields are never replaced with guessed values.
        """
        correlation_id = correlation_id or uuid.uuid4().hex
        final_system, user = self._build_prompt(instruction, system, untrusted)
        base_user = f"{user}\n\n{structured_io.schema_instruction(schema)}"
        temp, tokens = self._resolve_generation_params(temperature, max_output_tokens)

        provider = self._resolve_provider(provider_name)
        fallback = self._resolve_fallback()
        self._check_budget()

        max_attempts = max(1, max_validation_attempts)
        messages = [ChatMessage(role=MessageRole.USER, content=base_user)]
        total_retries = 0
        validation_attempt = 0

        while True:
            validation_attempt += 1
            request = LLMRequest(
                messages=list(messages),
                system=final_system,
                model=model,
                temperature=temp,
                max_output_tokens=tokens,
                json_mode=True,
                correlation_id=correlation_id,
            )
            completion = await self._complete_with_fallback(provider, fallback, request)
            total_retries += completion.retry_count
            await self._track(
                completion,
                claim_id=claim_id,
                agent_name=agent_name,
                session=session,
                correlation_id=correlation_id,
            )

            try:
                parsed = structured_io.parse_structured(completion.result.text, schema)
            except LLMStructuredOutputError as exc:
                if validation_attempt >= max_attempts:
                    raise
                logger.warning(
                    "Structured output invalid (attempt %d/%d): %s",
                    validation_attempt,
                    max_attempts,
                    exc.detail,
                )
                messages.append(
                    ChatMessage(
                        role=MessageRole.ASSISTANT,
                        content=(completion.result.text or "")[:2000],
                    )
                )
                messages.append(
                    ChatMessage(
                        role=MessageRole.USER,
                        content=(
                            "Your previous response could not be parsed as JSON "
                            "matching the required schema. Reply with ONLY a "
                            "corrected JSON object that strictly conforms to the "
                            "schema. Do not add any prose."
                        ),
                    )
                )
                continue

            return LLMResult(
                text=completion.result.text,
                provider=completion.result.provider,
                model=completion.result.model,
                usage=completion.result.usage,
                latency_ms=completion.latency_ms,
                retry_count=total_retries,
                finish_reason=completion.result.finish_reason,
                structured=parsed,
                correlation_id=correlation_id,
            )

    async def generate_from_template(
        self,
        template: PromptTemplate,
        *,
        variables: dict[str, object] | None = None,
        untrusted: Sequence[UntrustedBlock] | None = None,
        schema: ResponseSchema | None = None,
        **kwargs: Any,
    ) -> LLMResult:
        """Render a :class:`PromptTemplate` and run text/structured generation."""
        rendered = template.render(variables=variables, untrusted=untrusted)
        if schema is not None:
            return await self.generate_structured(
                rendered.user, schema, system=rendered.system, **kwargs
            )
        return await self.generate_text(rendered.user, system=rendered.system, **kwargs)

    # --- status -------------------------------------------------------------
    @staticmethod
    def describe_status() -> LLMStatusResponse:
        """Return a non-sensitive availability summary (never exposes keys)."""
        statuses = factory.provider_statuses()
        enabled = settings.LLM_ENABLED
        provider = settings.llm_provider if enabled else None
        model = settings.model_for(provider) if provider else None
        available = enabled and bool(settings.api_key_for(settings.llm_provider))
        return LLMStatusResponse(
            enabled=enabled,
            provider=provider,
            model=model,
            available=available,
            structured_output=available,
            fallback_enabled=settings.LLM_ALLOW_FALLBACK,
            fallback_provider=settings.llm_fallback_provider,
            providers=statuses,
            max_input_chars=settings.LLM_MAX_INPUT_CHARS,
            has_usage_budget=settings.LLM_USAGE_BUDGET_TOKENS is not None,
        )


def get_llm_service() -> LLMService:
    """Return a new :class:`LLMService` (stateless; safe to call per request)."""
    return LLMService()


__all__ = ["LLMResult", "LLMService", "MAX_VALIDATION_ATTEMPTS", "get_llm_service"]
