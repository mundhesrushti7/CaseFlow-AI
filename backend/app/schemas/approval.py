"""Approval request/response schemas.

``ApprovalCreate`` is provided for the human approval workflow implemented in
Level 8; the API currently exposes read-only access to approvals.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ApprovalDecision


class ApprovalCreate(BaseModel):
    """Payload for recording an approval decision."""

    reviewer_name: str = Field(min_length=1, max_length=150)
    decision: ApprovalDecision = ApprovalDecision.PENDING
    comments: str | None = None


class ApprovalResponse(BaseModel):
    """Approval record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    reviewer_name: str
    decision: ApprovalDecision
    comments: str | None
    created_at: datetime
