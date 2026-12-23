"""ClaimSnapshot response schema."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ClaimSnapshotResponse(BaseModel):
    """Claim snapshot returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    snapshot_data: dict[str, Any]
    created_at: datetime
