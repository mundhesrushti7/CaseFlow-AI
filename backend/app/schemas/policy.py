"""Policy request/response schemas."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import PolicyStatus


class PolicyBase(BaseModel):
    """Fields shared by policy create and response schemas."""

    policy_number: str = Field(min_length=1, max_length=50)
    policy_type: str = Field(min_length=1, max_length=100)
    coverage_amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    premium_amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    start_date: date
    end_date: date
    status: PolicyStatus = PolicyStatus.ACTIVE

    @model_validator(mode="after")
    def _check_date_range(self) -> "PolicyBase":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class PolicyCreate(PolicyBase):
    """Payload for creating a policy."""

    customer_id: UUID


class PolicyUpdate(BaseModel):
    """Payload for partially updating a policy."""

    policy_type: str | None = Field(default=None, min_length=1, max_length=100)
    coverage_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2
    )
    premium_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    start_date: date | None = None
    end_date: date | None = None
    status: PolicyStatus | None = None


class PolicyResponse(PolicyBase):
    """Policy representation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    created_at: datetime
    updated_at: datetime
