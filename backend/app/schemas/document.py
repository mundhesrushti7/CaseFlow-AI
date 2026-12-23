"""Document response schema."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import DocumentProcessingStatus


class DocumentResponse(BaseModel):
    """Document representation returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    file_name: str
    file_type: str
    file_path: str
    file_size: int
    document_type: str
    processing_status: DocumentProcessingStatus
    uploaded_at: datetime
