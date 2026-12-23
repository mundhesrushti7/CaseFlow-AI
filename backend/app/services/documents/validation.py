"""Validation of untrusted uploads.

The client-supplied filename and MIME type are **not** trusted. A file is
accepted only when its extension is allowed *and* its leading bytes match the
expected magic signature for that extension.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import (
    BadRequestError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)

# Detected media type per extension (never taken from the client).
_MEDIA_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

# Leading magic bytes used to confirm the real file content.
_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
}


@dataclass(frozen=True)
class ValidatedFile:
    """A validated upload: safe extension, detected media type and size."""

    extension: str
    media_type: str
    size: int


def sanitise_filename(filename: str) -> str:
    """Return a safe display basename, discarding any directory components."""
    name = (filename or "").replace("\\", "/").split("/")[-1]
    name = Path(name).name.strip()
    # Drop control/non-printable characters, keep the result bounded.
    name = "".join(ch for ch in name if ch.isprintable())
    name = name.strip(". ")
    if not name:
        return "document"
    return name[:255]


def _content_matches_extension(extension: str, content: bytes) -> bool:
    return any(
        content.startswith(signature)
        for signature in _MAGIC_SIGNATURES.get(extension, ())
    )


def validate_upload(
    filename: str,
    content: bytes,
    declared_content_type: str | None = None,  # noqa: ARG001 - intentionally unused
) -> ValidatedFile:
    """Validate an upload by size, extension and actual content.

    Raises :class:`BadRequestError`, :class:`PayloadTooLargeError` or
    :class:`UnsupportedMediaTypeError` on rejection.
    """
    name = sanitise_filename(filename)

    if not content:
        raise BadRequestError("Uploaded file is empty.")

    max_bytes = settings.max_upload_size_bytes
    if len(content) > max_bytes:
        raise PayloadTooLargeError(
            f"File exceeds the {settings.MAX_UPLOAD_SIZE_MB} MB upload limit."
        )

    extension = Path(name).suffix.lower()
    if extension not in settings.allowed_extensions:
        allowed = ", ".join(sorted(settings.allowed_extensions))
        raise UnsupportedMediaTypeError(
            f"Unsupported file type '{extension or name}'. Allowed: {allowed}."
        )

    if not _content_matches_extension(extension, content):
        raise UnsupportedMediaTypeError(
            f"File content does not match its '{extension}' extension."
        )

    return ValidatedFile(
        extension=extension,
        media_type=_MEDIA_TYPES[extension],
        size=len(content),
    )
