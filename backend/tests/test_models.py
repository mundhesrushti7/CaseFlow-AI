"""Tests for the SQLAlchemy models: creation, types, relationships, constraints."""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    AgentExecution,
    Approval,
    Claim,
    ClaimEvent,
    ClaimHistory,
    ClaimSnapshot,
    ClaimStatus,
    CostRecord,
    Customer,
    Document,
    Policy,
    PolicyStatus,
)


async def _make_customer(session: AsyncSession, email: str = "c@example.com") -> Customer:
    customer = Customer(full_name="Model Tester", email=email, phone="+1-555-0111")
    session.add(customer)
    await session.commit()
    await session.refresh(customer)
    return customer


async def _make_policy(
    session: AsyncSession, customer: Customer, number: str = "POL-M-1"
) -> Policy:
    policy = Policy(
        customer_id=customer.id,
        policy_number=number,
        policy_type="auto",
        coverage_amount=Decimal("5000.00"),
        premium_amount=Decimal("250.00"),
        start_date=date(2025, 1, 1),
        end_date=date(2026, 1, 1),
        status=PolicyStatus.ACTIVE,
    )
    session.add(policy)
    await session.commit()
    await session.refresh(policy)
    return policy


async def _make_claim(
    session: AsyncSession, customer: Customer, policy: Policy, number: str = "CLM-M-1"
) -> Claim:
    claim = Claim(
        customer_id=customer.id,
        policy_id=policy.id,
        claim_number=number,
        claim_type="auto_collision",
        incident_date=date(2025, 4, 1),
        claimed_amount=Decimal("1200.00"),
        status=ClaimStatus.SUBMITTED,
    )
    session.add(claim)
    await session.commit()
    await session.refresh(claim)
    return claim


async def test_customer_gets_uuid_pk_and_utc_timestamps(session: AsyncSession) -> None:
    customer = await _make_customer(session)

    assert isinstance(customer.id, UUID)
    assert customer.created_at is not None
    assert customer.updated_at is not None
    # Timestamps are stored as UTC. SQLite returns naive datetimes, so compare
    # after stripping tzinfo to keep the assertion database-agnostic.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    created = customer.created_at.replace(tzinfo=None)
    assert abs((now - created).total_seconds()) < 60


async def test_policy_money_columns_are_decimal(session: AsyncSession) -> None:
    customer = await _make_customer(session)
    policy = await _make_policy(session, customer)

    assert isinstance(policy.coverage_amount, Decimal)
    assert isinstance(policy.premium_amount, Decimal)
    # Messy decimals must be preserved exactly (no float drift).
    policy.coverage_amount = Decimal("1234.56")
    await session.commit()
    await session.refresh(policy)
    assert policy.coverage_amount == Decimal("1234.56")


async def test_claim_defaults_to_submitted_status(session: AsyncSession) -> None:
    customer = await _make_customer(session)
    policy = await _make_policy(session, customer)

    # Status is omitted on purpose so the column default applies.
    claim = Claim(
        customer_id=customer.id,
        policy_id=policy.id,
        claim_number="CLM-DEFAULT",
        claim_type="fire",
        incident_date=date(2025, 2, 2),
        claimed_amount=Decimal("100.00"),
    )
    session.add(claim)
    await session.commit()
    await session.refresh(claim)

    assert claim.status == ClaimStatus.SUBMITTED
    assert claim.approved_amount is None


async def test_relationships_are_wired(session: AsyncSession) -> None:
    customer = await _make_customer(session)
    policy = await _make_policy(session, customer)
    claim = await _make_claim(session, customer, policy)

    session.add_all(
        [
            ClaimHistory(
                claim_id=claim.id,
                previous_status=None,
                new_status="submitted",
                changed_by="system",
            ),
            ClaimEvent(
                claim_id=claim.id,
                event_type="claim_submitted",
                description="created",
                event_data={"channel": "web"},
            ),
            Document(
                claim_id=claim.id,
                file_name="policy.pdf",
                file_type="application/pdf",
                file_path="/uploads/policy.pdf",
                file_size=1024,
                document_type="policy_document",
            ),
            AgentExecution(
                claim_id=claim.id,
                agent_name="intake_agent",
                execution_status="success",
            ),
            Approval(claim_id=claim.id, reviewer_name="Reviewer One", decision="approved"),
            ClaimSnapshot(claim_id=claim.id, snapshot_data={"status": "submitted"}),
            CostRecord(
                claim_id=claim.id,
                agent_name="intake_agent",
                model_name="gpt-test",
                input_tokens=10,
                output_tokens=20,
                total_tokens=30,
                estimated_cost=Decimal("0.000123"),
            ),
        ]
    )
    await session.commit()

    # Reload with eager loading so relationship access never triggers a lazy
    # load (which async SQLAlchemy forbids outside an await).
    reloaded = await session.scalar(
        select(Claim)
        .where(Claim.id == claim.id)
        .options(
            selectinload(Claim.history),
            selectinload(Claim.events),
            selectinload(Claim.documents),
            selectinload(Claim.agent_executions),
            selectinload(Claim.approvals),
            selectinload(Claim.snapshots),
            selectinload(Claim.cost_records),
            selectinload(Claim.customer),
            selectinload(Claim.policy),
        )
    )
    assert reloaded is not None

    for related in (
        reloaded.history,
        reloaded.events,
        reloaded.documents,
        reloaded.agent_executions,
        reloaded.approvals,
        reloaded.snapshots,
        reloaded.cost_records,
    ):
        assert len(related) == 1
        assert related[0].claim_id == claim.id

    assert reloaded.customer.id == customer.id
    assert reloaded.policy.id == policy.id


async def test_policy_number_unique_constraint(session: AsyncSession) -> None:
    customer = await _make_customer(session)
    await _make_policy(session, customer, number="POL-DUP")

    session.add(
        Policy(
            customer_id=customer.id,
            policy_number="POL-DUP",
            policy_type="home",
            coverage_amount=Decimal("1.00"),
            premium_amount=Decimal("1.00"),
            start_date=date(2025, 1, 1),
            end_date=date(2025, 6, 1),
        )
    )
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


async def test_claim_number_unique_constraint(session: AsyncSession) -> None:
    customer = await _make_customer(session)
    policy = await _make_policy(session, customer)
    await _make_claim(session, customer, policy, number="CLM-DUP")

    session.add(
        Claim(
            customer_id=customer.id,
            policy_id=policy.id,
            claim_number="CLM-DUP",
            claim_type="fire",
            incident_date=date(2025, 2, 2),
            claimed_amount=Decimal("1.00"),
        )
    )
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


async def test_claim_requires_existing_policy_fk(session: AsyncSession) -> None:
    customer = await _make_customer(session)

    session.add(
        Claim(
            customer_id=customer.id,
            policy_id=uuid4(),  # no such policy
            claim_number="CLM-ORPHAN",
            claim_type="fire",
            incident_date=date(2025, 2, 2),
            claimed_amount=Decimal("1.00"),
        )
    )
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()
