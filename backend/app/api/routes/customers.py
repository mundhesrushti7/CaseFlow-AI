"""Customer API endpoints."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import LimitOffset
from app.db.session import get_session
from app.models import Customer
from app.schemas import CustomerCreate, CustomerResponse, CustomerUpdate, Page
from app.services import customer_service

router = APIRouter(prefix="/customers", tags=["customers"])


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def create_customer(
    payload: CustomerCreate,
    session: AsyncSession = Depends(get_session),
) -> Customer:
    """Create a customer."""
    return await customer_service.create_customer(session, payload)


@router.get("", response_model=Page[CustomerResponse])
async def list_customers(
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List customers with pagination."""
    limit, offset = pagination
    items, total = await customer_service.list_customers(
        session, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{customer_id}", response_model=CustomerResponse)
async def get_customer(
    customer_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Customer:
    """Fetch a single customer by id."""
    return await customer_service.get_customer(session, customer_id)


@router.put("/{customer_id}", response_model=CustomerResponse)
async def update_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
    session: AsyncSession = Depends(get_session),
) -> Customer:
    """Update a customer."""
    return await customer_service.update_customer(session, customer_id, payload)


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer(
    customer_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Delete a customer (fails if the customer still has policies or claims)."""
    await customer_service.delete_customer(session, customer_id)
