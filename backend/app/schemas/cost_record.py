"""CostRecord response schema."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class CostRecordResponse(BaseModel):
    """Agent cost record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    agent_name: str
    model_name: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost: Decimal
    created_at: datetime
