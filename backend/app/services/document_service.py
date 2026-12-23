"""Document CRUD and upload orchestration service.

This is the single place that coordinates the document pipeline for the API
layer: it validates a claim, validates and stores the uploaded bytes, records
the document metadata and then triggers processing. Route functions stay thin.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ConflictError, NotFoundError, PayloadTooLargeError
from app.db.base import utcnow
from app.models import Document, DocumentProcessingStatus
from app.models.enums import DocumentType
from app.services import claim_service
from app.services.documents import processor
from app.services.documents.storage import (
    delete_file,
    resolve_path,
    save_claim_file,
)
from app.services.documents.validation import sanitise_filename, validate_upload

_READ_CHUNK_BYTES = 1024 * 1024


async def _read_upload_bounded(upload: UploadFile) -> bytes:
    """Read an upload into memory, refusing to exceed the size limit.

    Reading is chunked and capped so a malicious client cannot exhaust memory
    by streaming an enormous body past the configured maximum.
    """
    max_bytes = settings.max_upload_size_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PayloadTooLargeError(
                f"File exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB upload limit."
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def get_document(
    session: AsyncSession, document_id: uuid.UUID, *, include_deleted: bool = False
) -> Document:
    """Return a document by id or raise :class:`NotFoundError`.

    Soft-deleted documents are hidden by default; pass ``include_deleted=True``
    to retrieve an archived document (e.g. for recovery).
    """
    document = await session.get(Document, document_id)
    if document is None or (document.is_deleted and not include_deleted):
        raise NotFoundError(f"Document {document_id} not found.")
    return document


async def get_claim_document(
    session: AsyncSession, claim_id: uuid.UUID, document_id: uuid.UUID
) -> Document:
    """Return a document only if it belongs to ``claim_id`` and is not deleted.

    Raises :class:`NotFoundError` when the document is missing, belongs to a
    different claim, or has been soft-deleted (so a document cannot be read
    through the wrong claim).
    """
    document = await session.get(Document, document_id)
    if document is None or document.claim_id != claim_id or document.is_deleted:
        raise NotFoundError(
            f"Document {document_id} not found for claim {claim_id}."
        )
    return document


async def list_documents(
    session: AsyncSession, claim_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[Document], int]:
    """Return a page of *active* documents for a claim (validating the claim).

    Soft-deleted documents are excluded from normal listing.
    """
    await claim_service.get_claim(session, claim_id, include_deleted=True)
    filters = [Document.claim_id == claim_id, Document.is_deleted.is_(False)]
    total = await session.scalar(
        select(func.count()).select_from(Document).where(*filters)
    )
    result = await session.scalars(
        select(Document)
        .where(*filters)
        .order_by(Document.uploaded_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.all()), int(total or 0)


async def create_document_from_upload(
    session: AsyncSession, claim_id: uuid.UUID, upload: UploadFile
) -> Document:
    """Validate, store and process an uploaded file for a claim.

    The uploaded file is treated as untrusted: its extension and *actual*
    content are validated, it is stored under a generated UUID name, and its
    metadata is persisted. Processing failures are recorded on the document
    rather than raised, so the upload itself still succeeds.
    """
    claim = await claim_service.get_claim(session, claim_id)

    content = await _read_upload_bounded(upload)
    original_name = sanitise_filename(upload.filename or "document")
    validated = validate_upload(original_name, content, upload.content_type)

    stored = save_claim_file(claim.id, original_name, content)

    document = Document(
        claim_id=claim.id,
        file_name=original_name,
        file_type=validated.media_type,
        file_path=stored.relative_path,
        file_size=stored.size,
        document_type=DocumentType.OTHER.value,
        processing_status=DocumentProcessingStatus.UPLOADED,
    )
    session.add(document)
    try:
        await session.commit()
    except Exception:
        # Never leave an orphaned file behind if the insert fails.
        await session.rollback()
        delete_file(stored.relative_path)
        raise
    await session.refresh(document)

    await processor.process_document(session, document)
    await session.refresh(document)
    return document


async def reprocess_document(
    session: AsyncSession, document_id: uuid.UUID
) -> Document:
    """Re-run the processing pipeline for an existing document.

    Refuses to start when a run is already in flight to avoid two concurrent
    runs writing inconsistent results.
    """
    document = await get_document(session, document_id)
    if document.processing_status == DocumentProcessingStatus.PROCESSING:
        raise ConflictError("Document is already being processed.")
    await processor.process_document(session, document)
    await session.refresh(document)
    return document


async def delete_document(session: AsyncSession, document_id: uuid.UUID) -> None:
    """Soft-delete (archive) a document.

    The row and its stored file are kept so the record remains available for
    audit and potential recovery - only the ``is_deleted``/``deleted_at`` flags
    change. Deleting an already-archived document is a safe no-op.
    """
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError(f"Document {document_id} not found.")
    if document.is_deleted:
        return
    document.is_deleted = True
    document.deleted_at = utcnow()
    await session.commit()


def get_download_path(document: Document) -> Path:
    """Return the on-disk path for a document's file, confined to the root.

    Raises :class:`NotFoundError` if the stored path escapes the upload
    directory or the file no longer exists.
    """
    path = resolve_path(document.file_path)
    if not path.is_file():
        raise NotFoundError("The document file is not available.")
    return path
