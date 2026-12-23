"""PDF text extraction using PyMuPDF.

Only the readable text layer is extracted here. Deciding whether a PDF is
"scanned" (and therefore needs OCR) is left to the orchestrator via
:attr:`PdfTextResult.needs_ocr`.
"""

from __future__ import annotations

from dataclasses import dataclass

try:  # PyMuPDF >= 1.24 exposes the modern ``pymupdf`` name.
    import pymupdf as fitz  # type: ignore
except ImportError:  # pragma: no cover - older PyMuPDF releases
    import fitz  # type: ignore

from app.core.config import settings
from app.services.documents.exceptions import TextExtractionError


@dataclass
class PageText:
    """Extracted text for a single page (1-based page number)."""

    page: int
    text: str


@dataclass
class PdfTextResult:
    """Result of extracting the text layer of a PDF."""

    pages: list[PageText]
    page_count: int
    total_chars: int
    needs_ocr: bool


def open_pdf(path: str) -> "fitz.Document":
    """Open a PDF, translating corruption/encryption into clear errors.

    The caller is responsible for closing the returned document.
    """
    try:
        document = fitz.open(path)
    except Exception as exc:  # noqa: BLE001 - PyMuPDF raises several types
        raise TextExtractionError(
            "The PDF file could not be opened; it may be corrupted."
        ) from exc

    if document.needs_pass:
        document.close()
        raise TextExtractionError("The PDF is password-protected and cannot be read.")

    page_count = document.page_count
    if page_count == 0:
        document.close()
        raise TextExtractionError("The PDF contains no pages.")

    if page_count > settings.PDF_MAX_PAGES:
        document.close()
        raise TextExtractionError(
            f"The PDF has {page_count} pages which exceeds the configured "
            f"limit of {settings.PDF_MAX_PAGES}."
        )

    return document


def extract_pdf_text(path: str) -> PdfTextResult:
    """Extract the text layer of every page, preserving page boundaries."""
    document = open_pdf(path)
    page_count = document.page_count
    try:
        pages: list[PageText] = []
        total_chars = 0
        for index in range(page_count):
            try:
                text = (document.load_page(index).get_text("text") or "").strip()
            except Exception:  # noqa: BLE001 - skip a single unreadable page
                text = ""
            total_chars += len(text)
            pages.append(PageText(page=index + 1, text=text))
    finally:
        document.close()

    return PdfTextResult(
        pages=pages,
        page_count=page_count,
        total_chars=total_chars,
        needs_ocr=total_chars < settings.PDF_MIN_TEXT_CHARS,
    )
