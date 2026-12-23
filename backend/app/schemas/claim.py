"""Claim request/response schemas."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ClaimStatus


class ClaimBase(BaseModel):
    """Fields shared by claim create and response schemas."""

    claim_number: str = Field(min_length=1, max_length=50)
    claim_type: str = Field(min_length=1, max_length=100)
    incident_date: date
    incident_description: str | None = None
    claimed_amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    approved_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    status: ClaimStatus = ClaimStatus.SUBMITTED


class ClaimCreate(ClaimBase):
    """Payload for creating a claim."""

    customer_id: UUID
    policy_id: UUID


class ClaimUpdate(BaseModel):
    """Payload for partially updating a claim."""

    claim_type: str | None = Field(default=None, min_length=1, max_length=100)
    incident_date: date | None = None
    incident_description: str | None = None
    claimed_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    approved_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    status: ClaimStatus | None = None


class ClaimResponse(ClaimBase):
    """Claim representation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    policy_id: UUID
    is_deleted: bool
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
