"""Claim API endpoints (CRUD)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import LimitOffset
from app.db.session import get_session
from app.models import Claim
from app.schemas import ClaimCreate, ClaimResponse, ClaimUpdate, Page
from app.services import claim_service

router = APIRouter(prefix="/claims", tags=["claims"])


@router.post("", response_model=ClaimResponse, status_code=status.HTTP_201_CREATED)
async def create_claim(
    payload: ClaimCreate,
    session: AsyncSession = Depends(get_session),
) -> Claim:
    """Create a claim for an existing customer and policy."""
    return await claim_service.create_claim(session, payload)


@router.get("", response_model=Page[ClaimResponse])
async def list_claims(
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
    include_deleted: Annotated[
        bool, Query(description="Include soft-deleted (archived) claims")
    ] = False,
) -> dict:
    """List claims with pagination.

    Soft-deleted claims are excluded by default; set ``include_deleted=true`` to
    review archived claims.
    """
    limit, offset = pagination
    items, total = await claim_service.list_claims(
        session, limit=limit, offset=offset, include_deleted=include_deleted
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{claim_id}", response_model=ClaimResponse)
async def get_claim(
    claim_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Claim:
    """Fetch a single claim by id."""
    return await claim_service.get_claim(session, claim_id)


@router.put("/{claim_id}", response_model=ClaimResponse)
async def update_claim(
    claim_id: uuid.UUID,
    payload: ClaimUpdate,
    session: AsyncSession = Depends(get_session),
) -> Claim:
    """Update a claim."""
    return await claim_service.update_claim(session, claim_id, payload)


@router.delete("/{claim_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_claim(
    claim_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Soft-delete (archive) a claim.

    The claim is flagged as deleted instead of being removed, so its audit
    records (history, events, approvals, documents, ...) are preserved.
    """
    await claim_service.delete_claim(session, claim_id)
