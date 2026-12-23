"""AgentExecution response schema."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import AgentExecutionStatus


class AgentExecutionResponse(BaseModel):
    """Agent execution record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    agent_name: str
    execution_status: AgentExecutionStatus
    input_summary: str | None
    output_summary: str | None
    started_at: datetime | None
    completed_at: datetime | None
    execution_time: float | None
    error_message: str | None
