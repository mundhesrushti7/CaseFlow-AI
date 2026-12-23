"""Level 3 tests: upload, validation, extraction, OCR, classification, security.

Synthetic PDFs and images are generated in-memory so the real development data
and any real customer documents are never touched. Tesseract-dependent tests
skip cleanly when the OCR engine is not installed.
"""

from __future__ import annotations

import io
import uuid
from collections.abc import Iterable

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Document, DocumentProcessingStatus
from app.services.documents.classification import classify
from app.services.documents.field_extraction import FIELD_NAMES, extract_fields


# ---------------------------------------------------------------------------
# Synthetic document builders
# ---------------------------------------------------------------------------

def _make_text_pdf(lines: Iterable[str], *, extra_pages: int = 0) -> bytes:
    """Build an in-memory PDF that contains a real, selectable text layer."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line)
        y += 18
    for _ in range(extra_pages):
        extra = doc.new_page()
        extra.insert_text((72, 72), "Additional page content.")
    data = _pdf_bytes(doc)
    doc.close()
    return data


def _make_scanned_pdf(lines: Iterable[str]) -> bytes:
    """Build a single-page PDF whose only content is a raster image (no text)."""
    import pymupdf

    image_bytes = _make_text_image(lines)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(0, 0, 1000, 300), stream=image_bytes)
    data = _pdf_bytes(doc)
    doc.close()
    return data


def _pdf_bytes(doc) -> bytes:
    try:
        return doc.tobytes()
    except AttributeError:  # pragma: no cover - older PyMuPDF
        return doc.write()


def _make_text_image(lines: Iterable[str]) -> bytes:
    """Render text onto a white PNG (used as OCR input)."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1000, 400), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:  # pragma: no cover - font not present
        font = ImageFont.load_default()
    y = 30
    for line in lines:
        draw.text((30, y), line, fill="black", font=font)
        y += 60
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _tesseract_available() -> bool:
    try:
        import pytesseract

        from app.services.documents.image_ocr import configure_tesseract

        configure_tesseract()
        pytesseract.get_tesseract_version()
        return True
    except Exception:  # noqa: BLE001
        return False


requires_tesseract = pytest.mark.skipif(
    not _tesseract_available(), reason="Tesseract OCR engine is not installed."
)

_POLICY_LINES = [
    "Insurance Policy Schedule",
    "Policy Number: POL-12345",
    "Policyholder: John Doe",
    "Coverage: Comprehensive",
    "Premium: 1200.00",
    "Effective Date: 2025-01-01",
    "Sum Insured: 25000.00",
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolated_upload_dir(tmp_path, monkeypatch):
    """Store uploads in a per-test temp directory, never the real one."""
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))


def _upload_files(filename: str, content: bytes, content_type: str) -> dict:
    return {"file": (filename, content, content_type)}


# ---------------------------------------------------------------------------
# Upload + validation
# ---------------------------------------------------------------------------

async def test_upload_text_pdf_processes_and_persists(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    content = _make_text_pdf(_POLICY_LINES)

    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("policy.pdf", content, "application/pdf"),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["processing_status"] == "completed"
    assert body["file_name"] == "policy.pdf"
    assert body["file_size"] == len(content)
    assert body["file_type"] == "application/pdf"
    assert body["document_type"] == "insurance_policy"
    assert body["ocr_used"] is False
    assert body["classification_confidence"] and body["classification_confidence"] > 0

    document_id = body["id"]

    # Metadata, text and extraction are all retrievable.
    meta = (await client.get(f"/api/v1/documents/{document_id}")).json()
    assert meta["id"] == document_id
    assert meta["claim_id"] == claim["id"]

    text = (await client.get(f"/api/v1/documents/{document_id}/text")).json()
    assert text["page_count"] >= 1
    assert "Policy Number: POL-12345" in text["full_text"]
    assert text["pages"][0]["page"] == 1

    extraction = (
        await client.get(f"/api/v1/documents/{document_id}/extraction")
    ).json()
    assert "policy_number" in extraction["found_fields"]
    assert extraction["fields"]["policy_number"]["value"] == "POL-12345"
    assert extraction["classification"]["document_type"] == "insurance_policy"

    # The claim now lists the document.
    listing = await client.get(f"/api/v1/claims/{claim['id']}/documents")
    assert listing.json()["total"] == 1


async def test_upload_unsupported_extension(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("notes.txt", b"hello", "text/plain"),
    )
    assert response.status_code == 415


async def test_upload_content_mismatch_rejected(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    # Extension says PDF but the content is not a PDF.
    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("fake.pdf", b"this is not really a pdf", "application/pdf"),
    )
    assert response.status_code == 415


async def test_upload_empty_file_rejected(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("empty.pdf", b"", "application/pdf"),
    )
    assert response.status_code == 400


async def test_upload_oversized_rejected(
    client: AsyncClient, make_claim, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    claim = await make_claim()
    content = b"%PDF-1.4\n" + b"0" * (2 * 1024 * 1024)

    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("big.pdf", content, "application/pdf"),
    )
    assert response.status_code == 413


async def test_upload_missing_claim(client: AsyncClient) -> None:
    response = await client.post(
        f"/api/v1/claims/{uuid.uuid4()}/documents/upload",
        files=_upload_files("policy.pdf", _make_text_pdf(_POLICY_LINES), "application/pdf"),
    )
    assert response.status_code == 404


async def test_upload_to_archived_claim_rejected(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    assert (await client.delete(f"/api/v1/claims/{claim['id']}")).status_code == 204

    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("policy.pdf", _make_text_pdf(_POLICY_LINES), "application/pdf"),
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Processing behaviour
# ---------------------------------------------------------------------------

async def test_corrupted_pdf_marks_failed(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    # Valid magic bytes but a broken body.
    response = await client.post(
        f"/api/v1/claims/{claim['id']}/documents/upload",
        files=_upload_files("broken.pdf", b"%PDF-1.4 broken", "application/pdf"),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["processing_status"] == "failed"
    assert body["processing_error"]


async def test_pdf_page_limit_enforced(
    client: AsyncClient, make_claim, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "PDF_MAX_PAGES", 1)
    claim = await make_claim()
    content = _make_text_pdf(_POLICY_LINES, extra_pages=1)

    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("multi.pdf", content, "application/pdf"),
        )
    ).json()
    assert body["processing_status"] == "failed"
    assert "limit" in body["processing_error"].lower()


async def test_image_upload_handles_ocr_availability(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    content = _make_text_image(["Hospital Bill", "Total Amount: 500.00"])

    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("bill.png", content, "image/png"),
        )
    ).json()

    if _tesseract_available():
        assert body["processing_status"] == "completed"
        assert body["ocr_used"] is True
    else:
        # Never reported as a silent success when OCR cannot run.
        assert body["processing_status"] == "failed"
        assert "tesseract" in body["processing_error"].lower()


@requires_tesseract
async def test_image_ocr_extracts_text(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    content = _make_text_image(["HOSPITAL BILL", "Total Amount 500.00"])

    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("bill.png", content, "image/png"),
        )
    ).json()
    assert body["processing_status"] == "completed"
    assert body["ocr_used"] is True

    text = (await client.get(f"/api/v1/documents/{body['id']}/text")).json()
    assert "HOSPITAL" in text["full_text"].upper()


@requires_tesseract
async def test_scanned_pdf_ocr_fallback(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    content = _make_scanned_pdf(["SCANNED MEDICAL REPORT", "Diagnosis: flu"])

    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("scan.pdf", content, "application/pdf"),
        )
    ).json()
    assert body["processing_status"] == "completed"
    assert body["ocr_used"] is True

    text = (await client.get(f"/api/v1/documents/{body['id']}/text")).json()
    assert text["page_count"] == 1
    assert "SCANNED" in text["full_text"].upper()


async def test_reprocess_endpoint(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("policy.pdf", _make_text_pdf(_POLICY_LINES), "application/pdf"),
        )
    ).json()

    again = await client.post(f"/api/v1/documents/{body['id']}/process")
    assert again.status_code == 200
    assert again.json()["processing_status"] == "completed"


async def test_process_blocked_while_already_processing(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("policy.pdf", _make_text_pdf(_POLICY_LINES), "application/pdf"),
        )
    ).json()

    document = await session.get(Document, uuid.UUID(body["id"]))
    document.processing_status = DocumentProcessingStatus.PROCESSING
    await session.commit()

    response = await client.post(f"/api/v1/documents/{body['id']}/process")
    assert response.status_code == 409


# ---------------------------------------------------------------------------
# Retrieval + security
# ---------------------------------------------------------------------------

async def test_get_missing_document_returns_404(client: AsyncClient) -> None:
    assert (await client.get(f"/api/v1/documents/{uuid.uuid4()}")).status_code == 404


async def test_claim_document_listing_is_scoped(
    client: AsyncClient, make_claim
) -> None:
    first = await make_claim()
    second = await make_claim()
    await client.post(
        f"/api/v1/claims/{first['id']}/documents/upload",
        files=_upload_files("a.pdf", _make_text_pdf(_POLICY_LINES), "application/pdf"),
    )

    other = await client.get(f"/api/v1/claims/{second['id']}/documents")
    assert other.json()["total"] == 0


async def test_response_never_exposes_storage_path(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("policy.pdf", _make_text_pdf(_POLICY_LINES), "application/pdf"),
        )
    ).json()

    meta = (await client.get(f"/api/v1/documents/{body['id']}")).json()
    assert "file_path" not in meta
    assert not any("path" in key for key in meta)


async def test_download_returns_original_file(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    content = _make_text_pdf(_POLICY_LINES)
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files("policy.pdf", content, "application/pdf"),
        )
    ).json()

    response = await client.get(f"/api/v1/documents/{body['id']}/download")
    assert response.status_code == 200
    assert response.content == content
    assert "policy.pdf" in response.headers.get("content-disposition", "")


async def test_unsafe_filename_is_sanitised(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files(
                "../../../etc/evil.pdf",
                _make_text_pdf(_POLICY_LINES),
                "application/pdf",
            ),
        )
    ).json()

    # Only the basename is retained; the client name is never used for storage.
    assert body["file_name"] == "evil.pdf"

    download = await client.get(f"/api/v1/documents/{body['id']}/download")
    assert download.status_code == 200

    # Everything stayed inside the upload root.
    root = settings.upload_path.resolve()
    for path in root.rglob("*"):
        assert path.resolve().is_relative_to(root)


async def test_path_traversal_in_stored_path_blocked(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    document = Document(
        claim_id=uuid.UUID(claim["id"]),
        file_name="evil.pdf",
        file_type="application/pdf",
        file_path="../../../../etc/passwd",
        file_size=10,
        document_type="other",
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)

    response = await client.get(f"/api/v1/documents/{document.id}/download")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Unit tests: classification and field extraction
# ---------------------------------------------------------------------------

def test_classify_policy_document() -> None:
    outcome = classify(
        "Insurance Policy Schedule. Policy Number POL-1. Coverage and premium apply."
    )
    assert outcome.document_type == "insurance_policy"
    assert outcome.confidence > 0
    assert "insurance policy" in outcome.matched_keywords
    assert outcome.explanation


def test_classify_hospital_bill_document() -> None:
    outcome = classify(
        "Hospital Bill. Bill Number INV-1. Amount Payable. Room Charges. Total Amount."
    )
    assert outcome.document_type == "hospital_bill"


def test_classify_unknown_document() -> None:
    outcome = classify("Lorem ipsum dolor sit amet, consectetur adipiscing elit.")
    assert outcome.document_type == "other"
    assert outcome.confidence == 0.0


def test_classify_empty_document() -> None:
    outcome = classify("")
    assert outcome.document_type == "other"


def test_extract_fields_with_pages() -> None:
    page_one = "\n".join(
        [
            "Policy Number: POL-9999",
            "Claim Number: CLM-5555",
            "Bill Number: INV-777",
            "Date: 2025-01-01",
            "Total Amount: 1234.56",
            "Patient Name: Jane Roe",
            "Doctor: Dr. John Smith",
        ]
    )
    page_two = "Policyholder: John Doe\nCity Care Hospital treated the patient."

    fields = extract_fields([(1, page_one), (2, page_two)])

    assert fields["policy_number"].value == "POL-9999"
    assert fields["policy_number"].page == 1
    assert fields["claim_number"].value == "CLM-5555"
    assert fields["bill_number"].value == "INV-777"
    assert fields["document_date"].value == "2025-01-01"
    assert fields["total_amount"].value == "1234.56"
    assert fields["patient_name"].value == "Jane Roe"
    assert fields["doctor_name"].value == "John Smith"
    assert fields["customer_name"].value == "John Doe"
    assert fields["customer_name"].page == 2
    assert fields["hospital_name"].value == "City Care Hospital"


def test_extract_fields_missing_returns_none() -> None:
    fields = extract_fields([(1, "Just some unrelated words with no labels.")])
    assert set(fields) == set(FIELD_NAMES)
    assert all(value is None for value in fields.values())


def test_extract_ignores_bare_numbers() -> None:
    # A number without a label must not be mistaken for an identifier.
    fields = extract_fields([(1, "Reference 1234567890 appears here.")])
    assert fields["policy_number"] is None
    assert fields["claim_number"] is None
    assert fields["bill_number"] is None
