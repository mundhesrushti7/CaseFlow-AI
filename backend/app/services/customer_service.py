"""CRUD operations for customers."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models import Claim, Customer, Policy
from app.schemas.customer import CustomerCreate, CustomerUpdate


async def create_customer(session: AsyncSession, data: CustomerCreate) -> Customer:
    """Create a customer."""
    customer = Customer(**data.model_dump())
    session.add(customer)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Could not create customer: constraint violation.") from exc
    await session.refresh(customer)
    return customer


async def get_customer(session: AsyncSession, customer_id: uuid.UUID) -> Customer:
    """Return a customer by id or raise :class:`NotFoundError`."""
    customer = await session.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer {customer_id} not found.")
    return customer


async def list_customers(
    session: AsyncSession, *, limit: int, offset: int
) -> tuple[list[Customer], int]:
    """Return a page of customers and the total count."""
    total = await session.scalar(select(func.count()).select_from(Customer))
    result = await session.scalars(
        select(Customer).order_by(Customer.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result.all()), int(total or 0)


async def update_customer(
    session: AsyncSession, customer_id: uuid.UUID, data: CustomerUpdate
) -> Customer:
    """Apply a partial update to a customer."""
    customer = await get_customer(session, customer_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(customer, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Could not update customer: constraint violation.") from exc
    await session.refresh(customer)
    return customer


async def delete_customer(session: AsyncSession, customer_id: uuid.UUID) -> None:
    """Delete a customer.

    Refuses to delete a customer that still has policies or claims so that
    related claim records are never destroyed accidentally.
    """
    customer = await get_customer(session, customer_id)

    policy_count = await session.scalar(
        select(func.count()).select_from(Policy).where(Policy.customer_id == customer_id)
    )
    claim_count = await session.scalar(
        select(func.count()).select_from(Claim).where(Claim.customer_id == customer_id)
    )
    if policy_count or claim_count:
        raise ConflictError(
            "Cannot delete customer with existing policies or claims."
        )

    await session.delete(customer)
    await session.commit()
