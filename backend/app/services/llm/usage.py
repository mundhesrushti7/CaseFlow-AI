"""Token, cost and budget accounting for the LLM layer.

Design notes
------------
* Token counts come from the provider when available; otherwise a clearly
  flagged local estimate is used (``TokenUsage.estimated``).
* Costs are *estimates* derived from a maintainable pricing table (USD per
  1K tokens). Pricing is configurable via ``LLM_PRICING_JSON`` and never
  asserted as an exact billed amount.
* Persistence reuses the existing ``cost_records`` table (Part 7). Recording is
  best-effort: a tracking failure must never turn a successful LLM call into a
  failed business operation.
"""

from __future__ import annotations

import logging
import threading
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.cost_record import CostRecord
from app.services.llm.schemas import TokenUsage

logger = logging.getLogger(__name__)

# USD per 1,000 tokens. These are approximate public list prices used to *estimate*
# spend; they are not billed amounts and will drift as providers change pricing.
# Override per model with the ``LLM_PRICING_JSON`` environment variable.
_DEFAULT_PRICING: dict[str, dict[str, Decimal]] = {
    "openai:gpt-4o-mini": {"input": Decimal("0.00015"), "output": Decimal("0.0006")},
    "openai:gpt-4o": {"input": Decimal("0.0025"), "output": Decimal("0.01")},
    "gemini:gemini-2.0-flash": {"input": Decimal("0.0001"), "output": Decimal("0.0004")},
    "gemini:gemini-1.5-flash": {"input": Decimal("0.000075"), "output": Decimal("0.0003")},
}


def _pricing_key(provider: str, model: str) -> str:
    return f"{provider.strip().lower()}:{model.strip().lower()}"


def resolve_pricing(provider: str, model: str) -> dict[str, Decimal] | None:
    """Return ``{"input": ..., "output": ...}`` (USD/1K tokens) or ``None``.

    ``LLM_PRICING_JSON`` overrides the built-in table. Unknown models return
    ``None`` so callers can mark cost as unavailable rather than guessing.
    """
    overrides = settings.llm_pricing_overrides()
    raw = overrides.get(_pricing_key(provider, model))
    if raw is None:
        raw = _DEFAULT_PRICING.get(_pricing_key(provider, model))
    if not isinstance(raw, dict):
        return None
    try:
        return {
            "input": Decimal(str(raw.get("input", 0))),
            "output": Decimal(str(raw.get("output", 0))),
        }
    except (ValueError, TypeError):
        return None


def estimate_cost(provider: str, model: str, usage: TokenUsage) -> Decimal | None:
    """Estimate USD cost from token counts; ``None`` when pricing is unknown."""
    pricing = resolve_pricing(provider, model)
    if pricing is None:
        return None
    input_tokens = usage.input_tokens or 0
    output_tokens = usage.output_tokens or 0
    cost = (Decimal(input_tokens) / 1000) * pricing["input"] + (
        Decimal(output_tokens) / 1000
    ) * pricing["output"]
    return cost.quantize(Decimal("0.000001"))


class UsageBudget:
    """A best-effort, in-process token budget guard (optional).

    When ``LLM_USAGE_BUDGET_TOKENS`` is unset the budget is unlimited and this
    class is a no-op. When set it is an **advisory** guard, *not* a hard cap:
    the service refuses to start *new* calls once recorded usage has reached the
    limit, but it does not prevent an in-flight request, concurrent requests
    (check-then-record race), retries or a fallback call from pushing usage past
    the limit. The counter is intentionally in-process: it bounds spend for a
    single worker, not a distributed cluster.
    """

    def __init__(self, limit: int | None) -> None:
        self._limit = limit
        self._used = 0
        self._lock = threading.Lock()

    @property
    def limit(self) -> int | None:
        return self._limit

    @property
    def used(self) -> int:
        with self._lock:
            return self._used

    @property
    def exceeded(self) -> bool:
        if self._limit is None:
            return False
        with self._lock:
            return self._used >= self._limit

    def record(self, total_tokens: int | None) -> None:
        """Add ``total_tokens`` to the running total."""
        if not total_tokens:
            return
        with self._lock:
            self._used += total_tokens


# Module-level budget shared by the process (created from settings).
usage_budget = UsageBudget(settings.LLM_USAGE_BUDGET_TOKENS)


async def record_usage(
    session: AsyncSession | None,
    *,
    claim_id,
    agent_name: str,
    provider: str,
    model: str,
    usage: TokenUsage,
    correlation_id: str | None = None,
) -> CostRecord | None:
    """Persist a :class:`CostRecord` for one LLM call (best-effort).

    Returns the record on success or ``None`` when tracking was skipped/failed.
    Any failure is logged and swallowed, and the insert is isolated in a
    SAVEPOINT so tracking can never break the caller *or* roll back the caller's
    other pending work in the same session.

    The reused ``cost_records`` table has no correlation-id column, so
    ``correlation_id`` is accepted for caller-side context only and is not
    persisted; rows are correlated to a run via ``claim_id`` + ``agent_name``
    (and the id is returned on ``LLMResult.correlation_id``).
    """
    if claim_id is None or session is None:
        return None

    cost = estimate_cost(provider, model, usage)
    total = usage.total_tokens
    if total is None and (usage.input_tokens is not None or usage.output_tokens is not None):
        total = (usage.input_tokens or 0) + (usage.output_tokens or 0)

    record = CostRecord(
        claim_id=claim_id,
        agent_name=agent_name,
        model_name=f"{provider}:{model}"[:150],
        input_tokens=usage.input_tokens or 0,
        output_tokens=usage.output_tokens or 0,
        total_tokens=total or 0,
        estimated_cost=cost if cost is not None else Decimal("0"),
    )
    try:
        # Isolate the insert in a SAVEPOINT: a full session rollback would also
        # discard the caller's other pending work, silently turning a successful
        # business operation into data loss.
        async with session.begin_nested():
            session.add(record)
            await session.flush()
    except Exception as exc:  # noqa: BLE001 - tracking must never break the caller
        logger.warning("Failed to record LLM usage for claim %s: %s", claim_id, exc)
        return None
    return record


__all__ = [
    "UsageBudget",
    "estimate_cost",
    "record_usage",
    "resolve_pricing",
    "usage_budget",
]
