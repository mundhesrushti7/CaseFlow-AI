"""Image OCR using Tesseract via pytesseract, with Pillow preprocessing.

Tesseract is an external engine. When it is not installed, :class:`OcrUnavailableError`
is raised so the caller can record a clear failure instead of silently
returning an empty result.
"""

from __future__ import annotations

import pytesseract
from PIL import Image, ImageOps

from app.core.config import settings
from app.services.documents.exceptions import OcrError, OcrUnavailableError

# Guard against decompression-bomb images.
Image.MAX_IMAGE_PIXELS = 40_000_000

_MIN_OCR_DIMENSION = 1000


def configure_tesseract() -> None:
    """Point pytesseract at the configured Tesseract executable, if any."""
    command = settings.TESSERACT_CMD
    if command:
        pytesseract.pytesseract.tesseract_cmd = command


def _preprocess(image: Image.Image) -> Image.Image:
    """Convert an image into a clean greyscale form suited to OCR."""
    if image.mode not in ("L", "RGB"):
        image = image.convert("RGB")
    grey = image.convert("L")
    grey = ImageOps.autocontrast(grey)

    # Upscale very small images; Tesseract performs poorly below ~1000px.
    width, height = grey.size
    largest = max(width, height)
    if 0 < largest < _MIN_OCR_DIMENSION:
        scale = _MIN_OCR_DIMENSION / largest
        grey = grey.resize(
            (max(1, int(width * scale)), max(1, int(height * scale)))
        )
    return grey


def run_ocr(image: Image.Image) -> str:
    """Run Tesseract on a prepared image and return the extracted text."""
    configure_tesseract()
    try:
        text = pytesseract.image_to_string(
            image,
            lang=settings.OCR_LANGUAGE,
            timeout=settings.OCR_TIMEOUT_SECONDS,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrUnavailableError(
            "Tesseract OCR engine is not available. Install it and/or set the "
            "TESSERACT_CMD environment variable."
        ) from exc
    except RuntimeError as exc:  # pytesseract raises RuntimeError on timeout
        raise OcrError(f"OCR timed out: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - normalise engine errors
        raise OcrError(f"OCR failed: {exc}") from exc
    return (text or "").strip()


def ocr_image(path: str) -> str:
    """Open, preprocess and OCR an image file."""
    try:
        with Image.open(path) as image:
            image.load()
            processed = _preprocess(image)
    except Exception as exc:  # noqa: BLE001 - Pillow raises several types
        raise OcrError(f"Could not read the image file: {exc}") from exc
    return run_ocr(processed)
