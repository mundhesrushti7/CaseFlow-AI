"""Policy API endpoints."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import LimitOffset
from app.db.session import get_session
from app.models import Policy
from app.schemas import Page, PolicyCreate, PolicyResponse, PolicyUpdate
from app.services import policy_service

router = APIRouter(prefix="/policies", tags=["policies"])


@router.post("", response_model=PolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_policy(
    payload: PolicyCreate,
    session: AsyncSession = Depends(get_session),
) -> Policy:
    """Create a policy for an existing customer."""
    return await policy_service.create_policy(session, payload)


@router.get("", response_model=Page[PolicyResponse])
async def list_policies(
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List policies with pagination."""
    limit, offset = pagination
    items, total = await policy_service.list_policies(
        session, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{policy_id}", response_model=PolicyResponse)
async def get_policy(
    policy_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Policy:
    """Fetch a single policy by id."""
    return await policy_service.get_policy(session, policy_id)


@router.put("/{policy_id}", response_model=PolicyResponse)
async def update_policy(
    policy_id: uuid.UUID,
    payload: PolicyUpdate,
    session: AsyncSession = Depends(get_session),
) -> Policy:
    """Update a policy."""
    return await policy_service.update_policy(session, policy_id, payload)


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(
    policy_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Delete a policy (fails if the policy still has claims)."""
    await policy_service.delete_policy(session, policy_id)
