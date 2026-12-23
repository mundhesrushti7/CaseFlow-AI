"""Document upload, retrieval, processing and download endpoints."""

import uuid

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import LimitOffset
from app.db.session import get_session
from app.models import Document
from app.schemas import (
    ClassificationResult,
    DocumentExtractionResponse,
    DocumentPage,
    DocumentResponse,
    DocumentTextResponse,
    ExtractedField,
    MedicineItem,
    Page,
    TestResultItem,
)
from app.services import document_service
from app.services.documents.field_extraction import FIELD_NAMES, TEST_RESULTS_KEY

router = APIRouter(tags=["documents"])


def _to_text_response(document: Document) -> DocumentTextResponse:
    pages = [
        DocumentPage(page=int(item["page"]), text=str(item.get("text", "")))
        for item in (document.extracted_pages or [])
    ]
    return DocumentTextResponse(
        document_id=document.id,
        processing_status=document.processing_status,
        ocr_used=document.ocr_used,
        page_count=len(pages),
        full_text=document.extracted_text,
        pages=pages,
    )


def _to_extraction_response(document: Document) -> DocumentExtractionResponse:
    raw_fields = document.extracted_fields or {}
    fields: dict[str, ExtractedField | None] = {}
    for name in FIELD_NAMES:
        item = raw_fields.get(name)
        fields[name] = (
            None
            if item is None
            else ExtractedField(value=str(item["value"]), page=item.get("page"))
        )

    classification: ClassificationResult | None = None
    if document.classification_details is not None:
        classification = ClassificationResult(
            document_type=document.document_type,
            confidence=document.classification_confidence or 0.0,
            matched_keywords=document.classification_details.get(
                "matched_keywords", []
            ),
            explanation=document.classification_details.get("explanation", ""),
        )

    return DocumentExtractionResponse(
        document_id=document.id,
        processing_status=document.processing_status,
        ocr_used=document.ocr_used,
        document_type=document.document_type,
        classification=classification,
        fields=fields,
        medicines=[MedicineItem(**item) for item in (document.extracted_medicines or [])],
        test_results=[
            TestResultItem(**item)
            for item in (raw_fields.get(TEST_RESULTS_KEY) or [])
        ],
        found_fields=[name for name, value in fields.items() if value is not None],
        missing_fields=[name for name, value in fields.items() if value is None],
        processed_at=document.processed_at,
    )


@router.post(
    "/claims/{claim_id}/documents/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    claim_id: uuid.UUID,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> Document:
    """Upload a PDF or image against an existing claim and process it."""
    return await document_service.create_document_from_upload(session, claim_id, file)


@router.get("/claims/{claim_id}/documents", response_model=Page[DocumentResponse])
async def list_claim_documents(
    claim_id: uuid.UUID,
    pagination: LimitOffset,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """List the documents attached to a claim."""
    limit, offset = pagination
    items, total = await document_service.list_documents(
        session, claim_id, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Document:
    """Fetch a single document's metadata."""
    return await document_service.get_document(session, document_id)


@router.get("/documents/{document_id}/text", response_model=DocumentTextResponse)
async def get_document_text(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> DocumentTextResponse:
    """Return the extracted text of a document, preserving page boundaries."""
    document = await document_service.get_document(session, document_id)
    return _to_text_response(document)


@router.get(
    "/documents/{document_id}/extraction",
    response_model=DocumentExtractionResponse,
)
async def get_document_extraction(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> DocumentExtractionResponse:
    """Return the classification and structured fields of a document."""
    document = await document_service.get_document(session, document_id)
    return _to_extraction_response(document)


@router.post("/documents/{document_id}/process", response_model=DocumentResponse)
async def process_document(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> Document:
    """(Re)run the extraction/classification pipeline for a document."""
    return await document_service.reprocess_document(session, document_id)


@router.get("/documents/{document_id}/download")
async def download_document(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    """Download the stored file for a document.

    The server filesystem path is never returned; the file is streamed with the
    original (sanitised) filename only.
    """
    document = await document_service.get_document(session, document_id)
    path = document_service.get_download_path(document)
    return FileResponse(
        path=path,
        media_type=document.file_type,
        filename=document.file_name,
    )


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document(
    document_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Soft-delete (archive) a document.

    The database row and the stored file are retained; only the deleted flags
    are set, so nothing is physically removed. Deleting an already-archived
    document is a safe no-op.
    """
    await document_service.delete_document(session, document_id)
