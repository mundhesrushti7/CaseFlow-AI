"""ClaimHistory response schema."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ClaimHistoryResponse(BaseModel):
    """Claim status-change record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    previous_status: str | None
    new_status: str
    remarks: str | None
    changed_by: str | None
    created_at: datetime
