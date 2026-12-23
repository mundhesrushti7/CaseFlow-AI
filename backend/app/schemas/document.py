"""Document request/response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import DocumentProcessingStatus


class DocumentResponse(BaseModel):
    """Document metadata returned by the API.

    The storage path is intentionally **not** exposed to avoid leaking server
    filesystem details; use the download endpoint instead.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    file_name: str
    file_type: str
    file_size: int
    document_type: str
    processing_status: DocumentProcessingStatus
    ocr_used: bool
    classification_confidence: float | None
    processing_error: str | None
    uploaded_at: datetime
    processed_at: datetime | None


class DocumentPage(BaseModel):
    """A single page of extracted text."""

    page: int
    text: str


class DocumentTextResponse(BaseModel):
    """Extracted text for a document, preserving page boundaries."""

    document_id: UUID
    processing_status: DocumentProcessingStatus
    ocr_used: bool
    page_count: int
    full_text: str | None
    pages: list[DocumentPage]


class ExtractedField(BaseModel):
    """A single structured field extracted from a document."""

    value: str
    page: int | None = None


class ClassificationResult(BaseModel):
    """Classification outcome for a document."""

    document_type: str
    confidence: float = Field(ge=0.0, le=1.0)
    matched_keywords: list[str]
    explanation: str


class DocumentExtractionResponse(BaseModel):
    """Structured extraction results for a document."""

    document_id: UUID
    processing_status: DocumentProcessingStatus
    ocr_used: bool
    document_type: str
    classification: ClassificationResult | None
    fields: dict[str, ExtractedField | None]
    found_fields: list[str]
    missing_fields: list[str]
    processed_at: datetime | None


__all__ = [
    "ClassificationResult",
    "DocumentExtractionResponse",
    "DocumentPage",
    "DocumentResponse",
    "DocumentTextResponse",
    "ExtractedField",
]
