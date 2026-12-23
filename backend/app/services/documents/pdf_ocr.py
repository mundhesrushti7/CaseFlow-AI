"""OCR fallback for scanned PDF pages.

Pages are rasterised with PyMuPDF and OCR'd with Tesseract. Page images are
written to a temporary directory that is always cleaned up afterwards.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from pathlib import Path

from app.core.config import settings
from app.services.documents.image_ocr import ocr_image
from app.services.documents.pdf_extractor import open_pdf


def ocr_pdf_pages(
    path: str, page_numbers: Iterable[int], *, dpi: int | None = None
) -> dict[int, str]:
    """OCR the requested 1-based PDF pages.

    Returns a mapping of page number to extracted text. Only the requested
    pages are rendered so that OCR is not run on pages that already contain a
    readable text layer.
    """
    resolution = dpi or settings.PDF_RENDER_DPI
    requested = sorted({number for number in page_numbers if number >= 1})
    results: dict[int, str] = {}
    if not requested:
        return results

    document = open_pdf(path)
    try:
        with tempfile.TemporaryDirectory(prefix="caseflow_pdf_ocr_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            for number in requested:
                if number > document.page_count:
                    continue
                page = document.load_page(number - 1)
                pixmap = page.get_pixmap(dpi=resolution)
                image_path = tmp_path / f"page_{number}.png"
                pixmap.save(image_path)
                try:
                    results[number] = ocr_image(str(image_path))
                finally:
                    image_path.unlink(missing_ok=True)
    finally:
        document.close()

    return results
