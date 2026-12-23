"""Read-only endpoints for records related to a claim."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import LimitOffset
from app.db.session import get_session
from app.schemas import (
    AgentExecutionResponse,
    ApprovalResponse,
    ClaimEventResponse,
    ClaimHistoryResponse,
    ClaimSnapshotResponse,
    CostRecordResponse,
    DocumentResponse,
    Page,
)
from app.services import claim_service

router = APIRouter(prefix="/claims", tags=["claim records"])


@router.get("/{claim_id}/documents", response_model=Page[DocumentResponse])
async def list_claim_documents(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List documents attached to a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_documents(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{claim_id}/history", response_model=Page[ClaimHistoryResponse])
async def list_claim_history(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List the status history of a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_history(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get(
    "/{claim_id}/agent-executions", response_model=Page[AgentExecutionResponse]
)
async def list_claim_agent_executions(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List agent executions recorded for a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_agent_executions(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{claim_id}/events", response_model=Page[ClaimEventResponse])
async def list_claim_events(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List events recorded for a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_events(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{claim_id}/approvals", response_model=Page[ApprovalResponse])
async def list_claim_approvals(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List approvals recorded for a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_approvals(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{claim_id}/snapshots", response_model=Page[ClaimSnapshotResponse])
async def list_claim_snapshots(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List snapshots recorded for a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_snapshots(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{claim_id}/cost-records", response_model=Page[CostRecordResponse])
async def list_claim_cost_records(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List agent cost records for a claim."""
    limit, offset = pagination
    items, total = await claim_service.list_claim_cost_records(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}
