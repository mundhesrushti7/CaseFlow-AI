"""Safe local storage for uploaded documents.

Files are written under ``<UPLOAD_DIR>/claims/<claim_id>/`` with a generated
UUID filename; the client-supplied name is never used for the path. All paths
are confined to the upload root to prevent traversal outside it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.services.documents.validation import sanitise_filename

_CLAIMS_SUBDIR = "claims"
_MAX_NAME_ATTEMPTS = 5


@dataclass(frozen=True)
class StoredFile:
    """Result of persisting an upload."""

    relative_path: str
    absolute_path: Path
    size: int


def get_upload_root() -> Path:
    """Return the upload root directory, creating it if necessary."""
    root = settings.upload_path
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_claim_file(claim_id: object, filename: str, content: bytes) -> StoredFile:
    """Persist ``content`` for a claim and return its storage location.

    The stored filename is a random UUID plus the validated extension, so an
    existing file can never be overwritten and the client name is ignored.
    """
    extension = Path(sanitise_filename(filename)).suffix.lower()
    root = get_upload_root()
    relative_dir = Path(_CLAIMS_SUBDIR) / str(claim_id)
    absolute_dir = root / relative_dir
    absolute_dir.mkdir(parents=True, exist_ok=True)

    absolute_path: Path | None = None
    for _ in range(_MAX_NAME_ATTEMPTS):
        candidate = absolute_dir / f"{uuid.uuid4().hex}{extension}"
        if not candidate.exists():
            absolute_path = candidate
            break
    if absolute_path is None:  # pragma: no cover - astronomically unlikely
        raise RuntimeError("Could not allocate a unique storage filename.")

    # Write to a temporary file first so a failed write leaves no partial file.
    temp_path = absolute_path.with_name(absolute_path.name + ".part")
    try:
        temp_path.write_bytes(content)
        temp_path.replace(absolute_path)
    except OSError:
        temp_path.unlink(missing_ok=True)
        raise

    relative_path = (relative_dir / absolute_path.name).as_posix()
    return StoredFile(
        relative_path=relative_path,
        absolute_path=absolute_path,
        size=len(content),
    )


def resolve_path(relative_path: str) -> Path:
    """Resolve a stored relative path, refusing escapes from the upload root.

    Raises :class:`NotFoundError` if the resolved path would fall outside the
    upload root (defence against path-traversal values in the database).
    """
    root = get_upload_root().resolve()
    candidate = (root / relative_path).resolve()
    if not candidate.is_relative_to(root):
        raise NotFoundError("Document file is not available.")
    return candidate


def delete_file(relative_path: str) -> None:
    """Best-effort removal of a stored file (used to clean up failures)."""
    try:
        resolve_path(relative_path).unlink(missing_ok=True)
    except NotFoundError:
        return
