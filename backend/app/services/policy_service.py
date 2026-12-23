"""CRUD operations for policies."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models import Claim, Customer, Policy
from app.schemas.policy import PolicyCreate, PolicyUpdate


async def _ensure_customer_exists(session: AsyncSession, customer_id: uuid.UUID) -> None:
    """Raise :class:`NotFoundError` if the referenced customer is missing."""
    if await session.get(Customer, customer_id) is None:
        raise NotFoundError(f"Customer {customer_id} not found.")


async def create_policy(session: AsyncSession, data: PolicyCreate) -> Policy:
    """Create a policy for an existing customer."""
    await _ensure_customer_exists(session, data.customer_id)

    policy = Policy(**data.model_dump())
    session.add(policy)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            f"Could not create policy: '{data.policy_number}' may already exist."
        ) from exc
    await session.refresh(policy)
    return policy


async def get_policy(session: AsyncSession, policy_id: uuid.UUID) -> Policy:
    """Return a policy by id or raise :class:`NotFoundError`."""
    policy = await session.get(Policy, policy_id)
    if policy is None:
        raise NotFoundError(f"Policy {policy_id} not found.")
    return policy


async def list_policies(
    session: AsyncSession, *, limit: int, offset: int
) -> tuple[list[Policy], int]:
    """Return a page of policies and the total count."""
    total = await session.scalar(select(func.count()).select_from(Policy))
    result = await session.scalars(
        select(Policy).order_by(Policy.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result.all()), int(total or 0)


async def update_policy(
    session: AsyncSession, policy_id: uuid.UUID, data: PolicyUpdate
) -> Policy:
    """Apply a partial update to a policy."""
    policy = await get_policy(session, policy_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(policy, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Could not update policy: constraint violation.") from exc
    await session.refresh(policy)
    return policy


async def delete_policy(session: AsyncSession, policy_id: uuid.UUID) -> None:
    """Delete a policy that has no claims attached."""
    policy = await get_policy(session, policy_id)

    claim_count = await session.scalar(
        select(func.count()).select_from(Claim).where(Claim.policy_id == policy_id)
    )
    if claim_count:
        raise ConflictError("Cannot delete policy with existing claims.")

    await session.delete(policy)
    await session.commit()
