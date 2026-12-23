"""Tests for the LLM service orchestration (Parts 6-8).

Provider behaviour is mocked; retries/fallback/usage are asserted deterministically.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from pydantic import BaseModel, Field

from app.core.config import settings
from app.services.llm.base import LLMProvider, LLMRequest, ProviderResult
from app.services.llm.exceptions import (
    LLMAuthenticationError,
    LLMInputTooLargeError,
    LLMProviderError,
    LLMQuotaExceededError,
    LLMStructuredOutputError,
)
from app.services.llm.prompts import UntrustedBlock
from app.services.llm.schemas import TokenUsage
from app.services.llm.service import LLMService
from app.services.llm.usage import (
    UsageBudget,
    estimate_cost,
    record_usage,
    resolve_pricing,
)


class PersonInfo(BaseModel):
    name: str
    age: int = Field(ge=0, le=120)


def _pr(
    text: str,
    *,
    provider: str = "fake",
    model: str = "fake-1",
    finish: str = "stop",
    inp: int = 10,
    out: int = 5,
    total: int = 15,
) -> ProviderResult:
    return ProviderResult(
        text=text,
        provider=provider,
        model=model,
        usage=TokenUsage(input_tokens=inp, output_tokens=out, total_tokens=total),
        finish_reason=finish,
    )


class FakeProvider(LLMProvider):
    """Deterministic provider returning queued results/exceptions."""

    def __init__(self, name: str, responses: list) -> None:
        self.name = name
        self._responses = list(responses)
        self.calls = 0

    def is_configured(self) -> bool:
        return True

    async def generate(self, request: LLMRequest) -> ProviderResult:
        index = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        item = self._responses[index]
        if isinstance(item, Exception):
            raise item
        return item


class _FakeSavepoint:
    """Async context manager mimicking ``AsyncSession.begin_nested``."""

    def __init__(self, session: "FakeSession") -> None:
        self._session = session

    async def __aenter__(self) -> "_FakeSavepoint":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            # A SAVEPOINT rollback discards only the tracking insert; the caller's
            # session (and its other pending work) is deliberately left intact.
            self._session.savepoint_rolled_back = True
        return False


class FakeSession:
    """Minimal async session capturing persisted records."""

    def __init__(self, *, fail_flush: bool = False) -> None:
        self.added: list = []
        self.fail_flush = fail_flush
        self.rolled_back = False
        self.savepoint_rolled_back = False

    def add(self, obj) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        if self.fail_flush:
            raise RuntimeError("database unavailable")

    def begin_nested(self) -> _FakeSavepoint:
        return _FakeSavepoint(self)

    async def rollback(self) -> None:
        self.rolled_back = True


def make_sleep():
    delays: list[float] = []

    async def _sleep(seconds: float) -> None:
        delays.append(seconds)

    return _sleep, delays


# ---------------------------------------------------------------------------
# Text generation
# ---------------------------------------------------------------------------


async def test_generate_text_success():
    provider = FakeProvider("fake", [_pr("hello world")])
    service = LLMService(provider=provider)

    result = await service.generate_text("Say hello", system="sys")

    assert result.text == "hello world"
    assert result.provider == "fake"
    assert result.usage.total_tokens == 15
    assert provider.calls == 1


async def test_retry_with_exponential_backoff_then_success():
    sleep, delays = make_sleep()
    provider = FakeProvider(
        "fake", [LLMProviderError("temp"), LLMProviderError("temp"), _pr("ok")]
    )
    service = LLMService(provider=provider, sleep=sleep)

    result = await service.generate_text("hi")

    assert result.text == "ok"
    assert result.retry_count == 2
    assert provider.calls == 3
    assert delays == [1.0, 2.0]  # base, base*2


async def test_bounded_retry_gives_up_after_max_attempts():
    sleep, _ = make_sleep()
    provider = FakeProvider("fake", [LLMProviderError("always down")])
    service = LLMService(provider=provider, sleep=sleep)

    with pytest.raises(LLMProviderError):
        await service.generate_text("hi")
    assert provider.calls == settings.LLM_MAX_RETRY_ATTEMPTS


async def test_permanent_error_is_not_retried():
    sleep, delays = make_sleep()
    provider = FakeProvider("fake", [LLMAuthenticationError("bad key")])
    service = LLMService(provider=provider, sleep=sleep)

    with pytest.raises(LLMAuthenticationError):
        await service.generate_text("hi")
    assert provider.calls == 1
    assert delays == []


# ---------------------------------------------------------------------------
# Provider fallback
# ---------------------------------------------------------------------------


async def test_fallback_used_on_retryable_failure():
    sleep, _ = make_sleep()
    primary = FakeProvider("primary", [LLMProviderError("down")])
    fallback = FakeProvider("fallback", [_pr("from fallback", provider="fallback")])
    service = LLMService(provider=primary, fallback_provider=fallback, sleep=sleep)

    result = await service.generate_text("hi")

    assert result.text == "from fallback"
    assert result.provider == "fallback"
    assert fallback.calls == 1


async def test_fallback_not_used_for_permanent_error():
    sleep, _ = make_sleep()
    primary = FakeProvider("primary", [LLMAuthenticationError("bad key")])
    fallback = FakeProvider("fallback", [_pr("nope", provider="fallback")])
    service = LLMService(provider=primary, fallback_provider=fallback, sleep=sleep)

    with pytest.raises(LLMAuthenticationError):
        await service.generate_text("hi")
    assert fallback.calls == 0


# ---------------------------------------------------------------------------
# Structured generation
# ---------------------------------------------------------------------------


async def test_generate_structured_success():
    provider = FakeProvider("fake", [_pr('{"name": "Ada", "age": 36}')])
    service = LLMService(provider=provider)

    result = await service.generate_structured("Return a person", PersonInfo)

    assert isinstance(result.structured, PersonInfo)
    assert result.structured.age == 36


async def test_generate_structured_retries_on_invalid_output():
    provider = FakeProvider(
        "fake", [_pr("not json at all"), _pr('{"name": "Ada", "age": 36}')]
    )
    service = LLMService(provider=provider)

    result = await service.generate_structured("Return a person", PersonInfo)

    assert provider.calls == 2
    assert result.structured.name == "Ada"


async def test_generate_structured_fails_after_bounded_attempts():
    provider = FakeProvider("fake", [_pr("still not json")])
    service = LLMService(provider=provider)

    with pytest.raises(LLMStructuredOutputError):
        await service.generate_structured("Return a person", PersonInfo)
    assert provider.calls == 2  # MAX_VALIDATION_ATTEMPTS


async def test_truncated_response_is_flagged():
    provider = FakeProvider("fake", [_pr("partial", finish="length")])
    service = LLMService(provider=provider)

    result = await service.generate_text("hi")
    assert result.truncated is True


# ---------------------------------------------------------------------------
# Input-size guardrail
# ---------------------------------------------------------------------------


async def test_oversized_untrusted_input_is_rejected():
    provider = FakeProvider("fake", [_pr("ok")])
    service = LLMService(provider=provider)
    huge = "x" * (settings.LLM_MAX_INPUT_CHARS + 1)

    with pytest.raises(LLMInputTooLargeError):
        await service.generate_text(
            "Summarise", untrusted=[UntrustedBlock(content=huge, label="DOCUMENT")]
        )
    assert provider.calls == 0


# ---------------------------------------------------------------------------
# Usage / cost tracking
# ---------------------------------------------------------------------------


async def test_usage_is_recorded_when_claim_and_session_present():
    provider = FakeProvider("fake", [_pr("ok")])
    session = FakeSession()
    service = LLMService(provider=provider)

    await service.generate_text(
        "hi", claim_id=uuid.uuid4(), session=session, agent_name="test_agent"
    )

    assert len(session.added) == 1
    record = session.added[0]
    assert record.input_tokens == 10
    assert record.output_tokens == 5
    assert record.total_tokens == 15
    assert record.agent_name == "test_agent"
    assert record.model_name == "fake:fake-1"


async def test_usage_tracking_failure_does_not_break_generation():
    provider = FakeProvider("fake", [_pr("ok")])
    session = FakeSession(fail_flush=True)
    service = LLMService(provider=provider)

    result = await service.generate_text("hi", claim_id=uuid.uuid4(), session=session)

    assert result.text == "ok"  # the business operation still succeeds
    # The failure is isolated to a SAVEPOINT: the caller's session is not rolled
    # back wholesale, so the successful operation cannot become data loss.
    assert session.savepoint_rolled_back is True
    assert session.rolled_back is False


async def test_budget_exhaustion_blocks_calls():
    import app.services.llm.usage as usage_module

    original = usage_module.usage_budget
    usage_module.usage_budget = UsageBudget(0)
    try:
        provider = FakeProvider("fake", [_pr("ok")])
        service = LLMService(provider=provider)
        with pytest.raises(LLMQuotaExceededError):
            await service.generate_text("hi")
        assert provider.calls == 0
    finally:
        usage_module.usage_budget = original


def test_estimate_cost_known_and_unknown_models():
    usage = TokenUsage(input_tokens=1000, output_tokens=1000, total_tokens=2000)
    assert estimate_cost("openai", "gpt-4o-mini", usage) == Decimal("0.000750")
    # Unknown model -> no invented cost.
    assert estimate_cost("openai", "some-unknown-model", usage) is None
    assert resolve_pricing("openai", "some-unknown-model") is None


# ---------------------------------------------------------------------------
# Usage persistence against the real (SQLite) session
# ---------------------------------------------------------------------------


async def test_record_usage_persists_cost_record(session, make_claim):
    from sqlalchemy import select

    from app.models.cost_record import CostRecord

    claim = await make_claim()
    record = await record_usage(
        session,
        claim_id=uuid.UUID(claim["id"]),
        agent_name="test_agent",
        provider="openai",
        model="gpt-4o-mini",
        usage=TokenUsage(input_tokens=1000, output_tokens=1000, total_tokens=2000),
        correlation_id="corr-123",
    )
    await session.commit()

    assert record is not None
    rows = (await session.execute(select(CostRecord))).scalars().all()
    assert len(rows) == 1
    assert rows[0].model_name == "openai:gpt-4o-mini"
    assert rows[0].total_tokens == 2000
    # 1000/1000 tokens at 0.00015/0.0006 per 1K -> 0.000750 (estimated).
    assert rows[0].estimated_cost == Decimal("0.000750")


async def test_record_usage_failure_is_isolated_to_savepoint(session):
    from sqlalchemy import select

    from app.models.cost_record import CostRecord

    # A non-existent claim id violates the FK on flush; tracking must fail softly
    # without poisoning the caller's session.
    result = await record_usage(
        session,
        claim_id=uuid.uuid4(),
        agent_name="test_agent",
        provider="openai",
        model="gpt-4o-mini",
        usage=TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15),
    )

    assert result is None
    # The session is still usable after the savepoint rollback.
    rows = (await session.execute(select(CostRecord))).scalars().all()
    assert rows == []


# ---------------------------------------------------------------------------
# Status endpoint
# ---------------------------------------------------------------------------


async def test_ai_status_endpoint_disabled(client):
    response = await client.get("/api/v1/ai/status")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["available"] is False
    # Never expose credentials.
    assert "API_KEY" not in response.text


async def test_ai_status_endpoint_reports_configured(monkeypatch, client):
    monkeypatch.setattr(settings, "LLM_ENABLED", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")

    response = await client.get("/api/v1/ai/status")
    body = response.json()
    assert body["enabled"] is True
    assert body["available"] is True
    assert body["provider"] == "openai"
    assert "test-key" not in response.text
