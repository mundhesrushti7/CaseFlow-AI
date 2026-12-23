"""Document processing orchestration.

Runs the Level 3 pipeline for a single document:

    extract text -> OCR fallback if needed -> classify -> extract fields -> save

All CPU-bound work (PDF parsing, OCR) is delegated to a worker thread so the
event loop is never blocked. Every expected failure is captured on the document
record (``processing_error``) and leaves the status as ``failed`` rather than
being reported as a success.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models import Document, DocumentProcessingStatus
from app.services.documents.classification import classify
from app.services.documents.exceptions import DocumentProcessingError, TextExtractionError
from app.services.documents.field_extraction import (
    TEST_RESULTS_KEY,
    extract_fields,
    extract_medicines,
    extract_test_results,
)
from app.services.documents.image_ocr import ocr_image
from app.services.documents.pdf_extractor import PageText, extract_pdf_text
from app.services.documents.pdf_ocr import ocr_pdf_pages
from app.services.documents.storage import resolve_path

_PDF_EXTENSION = ".pdf"
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


@dataclass
class ExtractionOutcome:
    """Combined text-extraction result for a document."""

    pages: list[PageText]
    full_text: str
    page_count: int
    ocr_used: bool


def _extract_pdf(path: str) -> ExtractionOutcome:
    """Extract PDF text, falling back to OCR when the text layer is thin."""
    result = extract_pdf_text(path)
    pages = list(result.pages)
    ocr_used = False

    if result.needs_ocr:
        # Scanned PDF (or a PDF with almost no selectable text): rasterise the
        # pages and run OCR on them, keeping the original text where it exists.
        ocr_pages = ocr_pdf_pages(path, [page.page for page in pages])
        if ocr_pages:
            ocr_used = True
            pages = [
                PageText(
                    page=page.page,
                    text=page.text if page.text.strip() else ocr_pages.get(page.page, "").strip(),
                )
                for page in pages
            ]

    return _build_outcome(pages, result.page_count, ocr_used)


def _extract_image(path: str) -> ExtractionOutcome:
    """OCR a single-page image document."""
    text = ocr_image(path)
    return _build_outcome([PageText(page=1, text=text)], 1, ocr_used=True)


def _build_outcome(pages: list[PageText], page_count: int, ocr_used: bool) -> ExtractionOutcome:
    full_text = "\n\n".join(page.text for page in pages if page.text.strip()).strip()
    return ExtractionOutcome(
        pages=pages,
        full_text=full_text,
        page_count=page_count,
        ocr_used=ocr_used,
    )


def extract_document_text(absolute_path: str, extension: str) -> ExtractionOutcome:
    """Dispatch extraction based on the document's (validated) extension."""
    if extension == _PDF_EXTENSION:
        return _extract_pdf(absolute_path)
    if extension in _IMAGE_EXTENSIONS:
        return _extract_image(absolute_path)
    raise TextExtractionError(f"Unsupported document type '{extension}'.")


def _mark_failed(document: Document, message: str) -> None:
    document.processing_status = DocumentProcessingStatus.FAILED
    document.processing_error = message
    document.processed_at = utcnow()


async def process_document(session: AsyncSession, document: Document) -> None:
    """Run the full pipeline for ``document`` and persist the results.

    The status is moved to ``processing`` (and committed) before the heavy work
    starts so concurrent callers can detect an in-flight run. On any expected
    failure the status becomes ``failed`` with a human-readable error message.
    """
    document.processing_status = DocumentProcessingStatus.PROCESSING
    document.processing_error = None
    await session.commit()

    try:
        absolute = resolve_path(document.file_path)
        if not absolute.is_file():
            raise DocumentProcessingError("The stored file for this document is missing.")

        extension = Path(document.file_path).suffix.lower()
        outcome = await asyncio.to_thread(
            extract_document_text, str(absolute), extension
        )

        if not outcome.full_text:
            raise TextExtractionError(
                "No extractable text was found in the document."
            )

        classification = classify(outcome.full_text)
        located_fields = extract_fields(
            (page.page, page.text) for page in outcome.pages
        )
        medicines = extract_medicines(
            (page.page, page.text) for page in outcome.pages
        )
        test_results = extract_test_results(
            (page.page, page.text) for page in outcome.pages
        )

        document.extracted_text = outcome.full_text
        document.extracted_pages = [
            {"page": page.page, "text": page.text} for page in outcome.pages
        ]
        document.ocr_used = outcome.ocr_used
        document.document_type = classification.document_type
        document.classification_confidence = classification.confidence
        document.classification_details = {
            "matched_keywords": classification.matched_keywords,
            "explanation": classification.explanation,
        }
        # The flat field map plus the nested test-result collection, stored in
        # the one existing JSON column (no schema change is required).
        document.extracted_fields = {
            name: ({"value": found.value, "page": found.page} if found else None)
            for name, found in located_fields.items()
        }
        document.extracted_fields[TEST_RESULTS_KEY] = [
            item.as_dict() for item in test_results
        ]
        document.extracted_medicines = [item.as_dict() for item in medicines]
        document.processing_status = DocumentProcessingStatus.COMPLETED
        document.processed_at = utcnow()
    except DocumentProcessingError as exc:
        _mark_failed(document, str(exc))
    except Exception:  # noqa: BLE001 - never leak internals/stack traces
        _mark_failed(document, "Unexpected error while processing the document.")

    await session.commit()
