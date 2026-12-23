"""ClaimEvent response schema."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ClaimEventResponse(BaseModel):
    """Claim event returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    event_type: str
    description: str | None
    event_data: dict[str, Any] | None
    created_at: datetime
