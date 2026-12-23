"""CRUD operations for claims and read access to their related records."""

import uuid
from typing import Any, TypeVar

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.db.base import utcnow
from app.models import (
    AgentExecution,
    Approval,
    Claim,
    ClaimEvent,
    ClaimHistory,
    ClaimSnapshot,
    CostRecord,
    Customer,
    Document,
    Policy,
)
from app.schemas.claim import ClaimCreate, ClaimUpdate

_ModelT = TypeVar("_ModelT")


async def create_claim(session: AsyncSession, data: ClaimCreate) -> Claim:
    """Create a claim after validating its references.

    Rejects claims whose customer or policy does not exist, and claims whose
    policy belongs to a different customer.
    """
    customer = await session.get(Customer, data.customer_id)
    if customer is None:
        raise NotFoundError(f"Customer {data.customer_id} not found.")

    policy = await session.get(Policy, data.policy_id)
    if policy is None:
        raise NotFoundError(f"Policy {data.policy_id} not found.")

    if policy.customer_id != data.customer_id:
        raise BadRequestError("Policy does not belong to the specified customer.")

    claim = Claim(**data.model_dump())
    session.add(claim)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            f"Could not create claim: '{data.claim_number}' may already exist."
        ) from exc
    await session.refresh(claim)
    return claim


async def get_claim(
    session: AsyncSession, claim_id: uuid.UUID, *, include_deleted: bool = False
) -> Claim:
    """Return a claim by id or raise :class:`NotFoundError`.

    Soft-deleted claims are hidden by default; pass ``include_deleted=True`` to
    retrieve them (used to keep audit records readable after archival).
    """
    claim = await session.get(Claim, claim_id)
    if claim is None or (claim.is_deleted and not include_deleted):
        raise NotFoundError(f"Claim {claim_id} not found.")
    return claim


async def list_claims(
    session: AsyncSession, *, limit: int, offset: int, include_deleted: bool = False
) -> tuple[list[Claim], int]:
    """Return a page of claims and the total count.

    Soft-deleted claims are excluded unless ``include_deleted`` is true.
    """
    filters = [] if include_deleted else [Claim.is_deleted.is_(False)]
    total = await session.scalar(
        select(func.count()).select_from(Claim).where(*filters)
    )
    result = await session.scalars(
        select(Claim)
        .where(*filters)
        .order_by(Claim.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.all()), int(total or 0)


async def update_claim(
    session: AsyncSession, claim_id: uuid.UUID, data: ClaimUpdate
) -> Claim:
    """Apply a partial update to a claim."""
    claim = await get_claim(session, claim_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(claim, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Could not update claim: constraint violation.") from exc
    await session.refresh(claim)
    return claim


async def delete_claim(session: AsyncSession, claim_id: uuid.UUID) -> None:
    """Soft-delete (archive) a claim.

    The claim row is retained and only flagged as deleted so that its audit
    trail (history, events, approvals, documents, ...) is preserved. Physical
    deletion remains blocked by ``ON DELETE RESTRICT`` while dependent records
    exist, so audit data can never be removed by accident.
    """
    claim = await get_claim(session, claim_id)
    claim.is_deleted = True
    claim.deleted_at = utcnow()
    await session.commit()


async def _list_related(
    session: AsyncSession,
    model: type[_ModelT],
    claim_id: uuid.UUID,
    *,
    order_by: Any,
    limit: int,
    offset: int,
) -> tuple[list[_ModelT], int]:
    """Return a page of claim-scoped rows plus the total count."""
    total = await session.scalar(
        select(func.count()).select_from(model).where(model.claim_id == claim_id)
    )
    result = await session.scalars(
        select(model)
        .where(model.claim_id == claim_id)
        .order_by(order_by.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.all()), int(total or 0)


async def list_claim_documents(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[Document], int]:
    """Return a page of documents for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, Document, claim_id, order_by=Document.uploaded_at, limit=limit, offset=offset
    )


async def list_claim_history(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[ClaimHistory], int]:
    """Return a page of status history for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, ClaimHistory, claim_id, order_by=ClaimHistory.created_at, limit=limit, offset=offset
    )


async def list_claim_events(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[ClaimEvent], int]:
    """Return a page of events for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, ClaimEvent, claim_id, order_by=ClaimEvent.created_at, limit=limit, offset=offset
    )


async def list_claim_agent_executions(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[AgentExecution], int]:
    """Return a page of agent executions for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, AgentExecution, claim_id, order_by=AgentExecution.agent_name, limit=limit, offset=offset
    )


async def list_claim_approvals(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[Approval], int]:
    """Return a page of approvals for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, Approval, claim_id, order_by=Approval.created_at, limit=limit, offset=offset
    )


async def list_claim_snapshots(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[ClaimSnapshot], int]:
    """Return a page of snapshots for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, ClaimSnapshot, claim_id, order_by=ClaimSnapshot.created_at, limit=limit, offset=offset
    )


async def list_claim_cost_records(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[CostRecord], int]:
    """Return a page of cost records for a claim."""
    await get_claim(session, claim_id, include_deleted=True)
    return await _list_related(
        session, CostRecord, claim_id, order_by=CostRecord.created_at, limit=limit, offset=offset
    )
