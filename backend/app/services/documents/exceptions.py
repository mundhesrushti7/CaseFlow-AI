"""Exceptions raised by the document processing pipeline.

These represent *expected* failure modes (corrupt PDF, missing OCR engine,
unreadable image). They are caught by the orchestrator and stored on the
document record as ``processing_error`` rather than leaking stack traces.
"""


class DocumentProcessingError(Exception):
    """Base class for expected, reportable document-processing failures."""


class TextExtractionError(DocumentProcessingError):
    """Text could not be extracted from a document (e.g. corrupt PDF)."""


class OcrError(DocumentProcessingError):
    """OCR was attempted but failed (e.g. unreadable image)."""


class OcrUnavailableError(DocumentProcessingError):
    """The Tesseract OCR engine is not installed or not reachable."""
