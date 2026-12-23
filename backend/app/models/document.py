"""Document model: metadata plus text-extraction/classification results.

A ``Document`` is a file (PDF or image) attached to a claim. Uploaded files are
stored on disk under a generated name; this table keeps the metadata plus the
output of the Level 3 processing pipeline (extracted text, structured fields,
classification and OCR usage).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utcnow
from app.models.enums import DocumentProcessingStatus, enum_values

if TYPE_CHECKING:
    from app.models.claim import Claim


class Document(UUIDPrimaryKeyMixin, Base):
    """A file attached to a claim."""

    __tablename__ = "documents"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # Original (client-supplied) filename, sanitised to its basename only.
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(100), nullable=False)
    # Storage path relative to the upload directory (never an absolute path).
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    processing_status: Mapped[DocumentProcessingStatus] = mapped_column(
        SAEnum(
            DocumentProcessingStatus,
            name="document_processing_status",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
        default=DocumentProcessingStatus.UPLOADED,
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    # --- Level 3 processing results ---------------------------------------
    # Full extracted text (all pages concatenated, page-separated).
    extracted_text: Mapped[str | None] = mapped_column(Text)
    # Page-wise extracted text: ``[{"page": 1, "text": "..."}]``.
    extracted_pages: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    # Structured field extraction result. Keyed by field name; the nested
    # diagnostic test-result collection is stored under the reserved
    # "test_results" key so no dedicated column is required.
    extracted_fields: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # Prescription medicine rows: ``[{"medicine_name": ..., "dosage": ...}]``.
    # Present only when the document is a prescription with a medicines table.
    extracted_medicines: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    # Classification confidence (0.0 - 1.0).
    classification_confidence: Mapped[float | None] = mapped_column(Float)
    # Classification details: matched keywords and explanation.
    classification_details: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # Whether Tesseract OCR was used for this document.
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Human-readable error retained when processing fails.
    processing_error: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # --- Soft deletion -----------------------------------------------------
    # Archived documents are hidden from normal access but their row and stored
    # file are kept intact for audit purposes and potential recovery.
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    claim: Mapped[Claim] = relationship(back_populates="documents")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Document id={self.id} file_name={self.file_name!r}>"
