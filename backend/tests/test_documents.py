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
from app.services import document_service
from app.services.documents.classification import classify
from app.services.documents.field_extraction import (
    FIELD_NAMES,
    extract_fields,
    extract_medicines,
    extract_test_results,
)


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

# Verbatim text of the real sample documents used for regression coverage.
_PHARMACY_SAMPLE_TEXT = (
    "PHARMACY CASH MEMO\n"
    "HEALTHPLUS PHARMACY | Pune, Maharashtra\n"
    "DOCUMENT DETAILS\n"
    "Patient Name\nAarav Mehta\n"
    "Prescription Reference\nRX-260613-22\n"
    "Policy Number\nPOL-IND-482901\n"
    "Invoice Number\nPH-77821\n"
    "Bill Date\n13/06/2026\n"
    "Pharmacist\nR. Deshmukh\n"
    "ITEMS / RESULTS\n"
    "Medicine\nQuantity\nAmount (INR)\n"
    "Paracetamol 500 mg\n10 tablets\n45.00\n"
    "Amoxicillin 500 mg\n15 capsules\n180.00\n"
    "Pantoprazole 40 mg\n7 tablets\n63.00\n"
    "ORS sachet\n2\n40.00\n"
    "TOTAL AMOUNT\n328.00\n"
    "Payment status: Paid. Medicines and patient details are fictional."
)

_HOSPITAL_SAMPLE_TEXT = (
    "HOSPITAL TAX INVOICE\n"
    "SUNRISE MULTISPECIALITY HOSPITAL | Pune, Maharashtra\n"
    "DOCUMENT DETAILS\n"
    "Patient Name\nAarav Mehta\n"
    "Policy Number\nPOL-IND-482901\n"
    "Claim Number\nCLM-2026-00871\n"
    "Bill Number\nHSP-INV-260612\n"
    "Bill Date\n12/06/2026\n"
    "Admission Date\n10/06/2026\n"
    "Discharge Date\n12/06/2026\n"
    "Attending Doctor\nDr. Neha Kulkarni\n"
    "ITEMS / RESULTS\n"
    "Room charges\n12,000.00\n"
    "Laboratory investigations\n3,250.00\n"
    "Medicines and supplies\n4,750.00\n"
    "TOTAL AMOUNT\n25,500.00\n"
    "Payment status: Paid. This is a fictional sample document created for "
    "software testing."
)


def test_classify_pharmacy_bill_sample() -> None:
    # Regression: the real pharmacy sample must be a pharmacy_bill, not a
    # hospital_bill driven by generic words like "invoice"/"total amount".
    outcome = classify(_PHARMACY_SAMPLE_TEXT)
    assert outcome.document_type == "pharmacy_bill"
    assert outcome.confidence > 0.5
    assert "pharmacy" in outcome.matched_keywords


def test_classify_hospital_bill_sample() -> None:
    outcome = classify(_HOSPITAL_SAMPLE_TEXT)
    assert outcome.document_type == "hospital_bill"
    assert outcome.confidence > 0.5


def test_classify_pharmacy_invoice_without_hospital_name() -> None:
    text = (
        "PHARMACY INVOICE\n"
        "HEALTHPLUS PHARMACY\n"
        "Pharmacist: R. Deshmukh\n"
        "Medicine total 328.00\n"
        "TOTAL AMOUNT 328.00"
    )
    outcome = classify(text)
    assert outcome.document_type == "pharmacy_bill"
    fields = extract_fields([(1, text)])
    assert fields["hospital_name"] is None


def test_classify_ambiguous_invoice_is_other() -> None:
    # Generic billing words alone must never establish a category.
    text = (
        "TAX INVOICE\n"
        "Invoice Number INV-1001\n"
        "Amount 500.00\n"
        "Total Amount 500.00\n"
        "Payment due"
    )
    outcome = classify(text)
    assert outcome.document_type == "other"
    assert outcome.confidence == 0.0


def test_classify_generic_keywords_alone_are_other() -> None:
    outcome = classify("Invoice. Bill. Amount. Total. Receipt.")
    assert outcome.document_type == "other"
    assert outcome.confidence == 0.0


def test_classify_confidence_reflects_separation() -> None:
    # A well-separated pharmacy bill should score above the ambiguous one.
    strong = classify(_PHARMACY_SAMPLE_TEXT)
    ambiguous = classify("Invoice. Total Amount. Amount Payable.")
    assert strong.confidence > ambiguous.confidence
    assert ambiguous.confidence == 0.0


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


def test_extract_rejects_gpa_as_date() -> None:
    # Regression: "CGPA 8.49/10" must not be treated as a date.
    fields = extract_fields([(1, "CGPA 8.49/10 overall")])
    assert fields["document_date"] is None


def test_extract_rejects_standalone_decimal_as_date() -> None:
    fields = extract_fields([(1, "Date: 8.49/10\nBalance: 8.49")])
    assert fields["document_date"] is None


def test_extract_iso_date() -> None:
    fields = extract_fields([(1, "Date: 2026-12-06")])
    assert fields["document_date"] is not None
    assert fields["document_date"].value == "2026-12-06"


def test_extract_bill_date_dd_mm_yyyy() -> None:
    fields = extract_fields([(1, "Bill Date: 06/12/2026")])
    assert fields["document_date"] is not None
    assert fields["document_date"].value == "06/12/2026"


def test_extract_report_date() -> None:
    fields = extract_fields([(1, "Report Date: 31/12/2026")])
    assert fields["document_date"] is not None
    assert fields["document_date"].value == "31/12/2026"


def test_extract_prefers_labelled_date() -> None:
    # An unlabelled, valid-looking date must not beat a labelled one.
    text = "Reviewed on 01/02/2024\nDate: 2026-12-06"
    fields = extract_fields([(1, text)])
    assert fields["document_date"].value == "2026-12-06"


def test_extract_rejects_invalid_dates() -> None:
    for text in ("Date: 2026-02-30", "Date: 13/13/2026", "Date: 32/01/2026"):
        fields = extract_fields([(1, text)])
        assert fields["document_date"] is None, text


def test_extract_no_date_returns_none() -> None:
    fields = extract_fields([(1, "A document with no date at all. Amount 100.")])
    assert fields["document_date"] is None


# ---------------------------------------------------------------------------
# Discharge summary dates: admission / discharge vs document date
# ---------------------------------------------------------------------------

# Verbatim text of the real sample discharge summary.
_DISCHARGE_SUMMARY_TEXT = (
    "DISCHARGE SUMMARY\n"
    "SUNRISE MULTISPECIALITY HOSPITAL | Pune, Maharashtra\n"
    "DOCUMENT DETAILS\n"
    "Patient Name\nAarav Mehta\n"
    "Patient ID\nPAT-2026-1048\n"
    "Policy Number\nPOL-IND-482901\n"
    "Admission Date\n10/06/2026\n"
    "Discharge Date\n12/06/2026\n"
    "Consultant\nDr. Neha Kulkarni\n"
    "Discharge Status\nStable\n"
    "CLINICAL SUMMARY\n"
    "Final Diagnosis: Acute gastroenteritis with mild dehydration.\n"
    "Treatment Summary: The patient received intravenous fluids, supportive "
    "care, and clinical monitoring. Symptoms\n"
    "improved during admission.\n"
    "Follow-up Advice: Review with the treating physician in 5 days. Continue "
    "prescribed medication as directed.\n"
    "Fictional clinical summary created solely for testing document extraction."
)

# The same summary with an explicit issue date added.
_DISCHARGE_SUMMARY_ISSUE_DATE_TEXT = _DISCHARGE_SUMMARY_TEXT.replace(
    "Discharge Status\nStable\n",
    "Discharge Status\nStable\nIssue Date\n15/06/2026\n",
)


def test_extract_discharge_summary_dates() -> None:
    # Regression: the admission date must never become document_date, and with
    # no explicit document/issue date the field stays None.
    fields = extract_fields([(1, _DISCHARGE_SUMMARY_TEXT)])
    assert fields["admission_date"] is not None
    assert fields["admission_date"].value == "10/06/2026"
    assert fields["discharge_date"] is not None
    assert fields["discharge_date"].value == "12/06/2026"
    assert fields["document_date"] is None


def test_extract_discharge_summary_with_issue_date() -> None:
    # An explicit issue date wins as document_date while admission/discharge are
    # still captured independently.
    fields = extract_fields([(1, _DISCHARGE_SUMMARY_ISSUE_DATE_TEXT)])
    assert fields["document_date"] is not None
    assert fields["document_date"].value == "15/06/2026"
    assert fields["admission_date"].value == "10/06/2026"
    assert fields["discharge_date"].value == "12/06/2026"


def test_extract_date_of_admission_phrase() -> None:
    text = "Date of Admission: 01/02/2026\nDate of Discharge: 03/02/2026"
    fields = extract_fields([(1, text)])
    assert fields["admission_date"].value == "01/02/2026"
    assert fields["discharge_date"].value == "03/02/2026"
    assert fields["document_date"] is None


def test_extract_hospital_bill_document_date_not_admission() -> None:
    # The hospital bill still reports the bill date as document_date, and the
    # admission/discharge dates are captured separately.
    fields = extract_fields([(1, _HOSPITAL_SAMPLE_TEXT)])
    assert fields["document_date"].value == "12/06/2026"
    assert fields["admission_date"].value == "10/06/2026"
    assert fields["discharge_date"].value == "12/06/2026"


def test_extract_prescription_date_still_document_date() -> None:
    # A "Prescription Date" label is still treated as the document date.
    fields = extract_fields([(1, "Prescription Date: 13/06/2026")])
    assert fields["document_date"].value == "13/06/2026"


# ---------------------------------------------------------------------------
# Hospital name extraction
# ---------------------------------------------------------------------------

_HOSPITAL_BILL_HEADER = (
    "HOSPITAL TAX INVOICE SUNRISE MULTISPECIALITY HOSPITAL\n"
    "Patient Name: Jane Roe\n"
    "Bill Number: INV-1001\n"
    "Total Amount: 12500.00"
)


def test_extract_hospital_from_invoice_header() -> None:
    # Regression: the real sample header must yield the proper name, not null.
    fields = extract_fields([(1, _HOSPITAL_BILL_HEADER)])
    assert fields["hospital_name"] is not None
    assert fields["hospital_name"].value == "SUNRISE MULTISPECIALITY HOSPITAL"


def test_extract_hospital_header_name_below() -> None:
    # Name appears on the line directly below the invoice phrase.
    text = "HOSPITAL TAX INVOICE\nSunrise Multispeciality Hospital"
    fields = extract_fields([(1, text)])
    assert fields["hospital_name"] is not None
    assert fields["hospital_name"].value == "Sunrise Multispeciality Hospital"


def test_extract_hospital_labelled() -> None:
    for label in ("Hospital Name", "Hospital", "Healthcare Provider"):
        text = f"{label}: Sunrise Multispeciality Hospital"
        fields = extract_fields([(1, text)])
        assert fields["hospital_name"] is not None, label
        assert fields["hospital_name"].value == "Sunrise Multispeciality Hospital", label


def test_extract_hospital_ignores_generic_header_words() -> None:
    # "HOSPITAL TAX INVOICE" alone must not be returned as the hospital name.
    fields = extract_fields([(1, "HOSPITAL TAX INVOICE")])
    assert fields["hospital_name"] is None
    assert extract_fields([(1, "INVOICE TAX")])["hospital_name"] is None
    assert extract_fields([(1, "HOSPITAL")])["hospital_name"] is None


def test_extract_hospital_absent_returns_none() -> None:
    fields = extract_fields([(1, "Receipt for consultation. Amount 100. Date: 2026-01-01")])
    assert fields["hospital_name"] is None


def test_customer_name_not_inferred_from_patient_name() -> None:
    # patient_name must never be promoted to customer_name.
    fields = extract_fields([(1, "Patient Name: Jane Roe\nHospital Name: City Care Hospital")])
    assert fields["patient_name"].value == "Jane Roe"
    assert fields["customer_name"] is None


def test_extract_pharmacy_name_from_cash_memo() -> None:
    fields = extract_fields([(1, _PHARMACY_SAMPLE_TEXT)])
    assert fields["pharmacy_name"] is not None
    assert fields["pharmacy_name"].value == "HEALTHPLUS PHARMACY"


def test_extract_pharmacy_name_labelled() -> None:
    fields = extract_fields([(1, "Pharmacy Name: Wellness Chemist")])
    assert fields["pharmacy_name"] is not None
    assert fields["pharmacy_name"].value == "Wellness Chemist"


def test_hospital_name_not_extracted_from_pharmacy_bill() -> None:
    # "HEALTHPLUS PHARMACY" must never be read as a hospital_name.
    fields = extract_fields([(1, _PHARMACY_SAMPLE_TEXT)])
    assert fields["hospital_name"] is None


def test_pharmacy_name_not_extracted_from_hospital_bill() -> None:
    fields = extract_fields([(1, _HOSPITAL_SAMPLE_TEXT)])
    assert fields["pharmacy_name"] is None
    assert fields["hospital_name"].value == "SUNRISE MULTISPECIALITY HOSPITAL"


# ---------------------------------------------------------------------------
# Soft deletion
# ---------------------------------------------------------------------------

async def _upload_text_pdf(client: AsyncClient, claim_id: str, name: str = "policy.pdf") -> dict:
    response = await client.post(
        f"/api/v1/claims/{claim_id}/documents/upload",
        files=_upload_files(name, _make_text_pdf(_POLICY_LINES), "application/pdf"),
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_delete_document_marks_deleted_and_hides_it(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    document = await _upload_text_pdf(client, claim["id"])
    document_id = uuid.UUID(document["id"])

    # Present before deletion.
    assert (await client.get(f"/api/v1/claims/{claim['id']}/documents")).json()["total"] == 1

    response = await client.delete(f"/api/v1/documents/{document_id}")
    assert response.status_code == 204

    # Hidden from the normal list.
    listing = await client.get(f"/api/v1/claims/{claim['id']}/documents")
    assert listing.json()["total"] == 0

    # The database record survives and is flagged as deleted.
    session.expire_all()
    stored = await session.get(Document, document_id)
    assert stored is not None
    assert stored.is_deleted is True
    assert stored.deleted_at is not None

    # The stored file is retained on disk for potential recovery.
    assert document_service.get_download_path(stored).is_file()


async def test_deleted_document_hidden_from_all_normal_access(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()
    document = await _upload_text_pdf(client, claim["id"])
    document_id = document["id"]

    assert (await client.delete(f"/api/v1/documents/{document_id}")).status_code == 204

    for path, method in (
        (f"/api/v1/documents/{document_id}", "get"),
        (f"/api/v1/documents/{document_id}/text", "get"),
        (f"/api/v1/documents/{document_id}/extraction", "get"),
        (f"/api/v1/documents/{document_id}/download", "get"),
        (f"/api/v1/documents/{document_id}/process", "post"),
    ):
        response = await getattr(client, method)(path)
        assert response.status_code == 404, path


async def test_repeated_deletion_is_safe(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    document = await _upload_text_pdf(client, claim["id"])
    document_id = uuid.UUID(document["id"])

    assert (await client.delete(f"/api/v1/documents/{document_id}")).status_code == 204
    session.expire_all()
    first_deleted_at = (await session.get(Document, document_id)).deleted_at

    # Deleting again is a safe no-op, not an error.
    assert (await client.delete(f"/api/v1/documents/{document_id}")).status_code == 204
    session.expire_all()
    again = await session.get(Document, document_id)
    assert again.is_deleted is True
    assert again.deleted_at == first_deleted_at


async def test_delete_missing_document_returns_404(client: AsyncClient) -> None:
    response = await client.delete(f"/api/v1/documents/{uuid.uuid4()}")
    assert response.status_code == 404


async def test_delete_one_document_leaves_others_untouched(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    first = await _upload_text_pdf(client, claim["id"], "first.pdf")
    second = await _upload_text_pdf(client, claim["id"], "second.pdf")

    assert (await client.delete(f"/api/v1/documents/{first['id']}")).status_code == 204

    listing = await client.get(f"/api/v1/claims/{claim['id']}/documents")
    body = listing.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == second["id"]

    # The surviving document is still fully accessible and its record intact.
    keep_id = uuid.UUID(second["id"])
    session.expire_all()
    kept = await session.get(Document, keep_id)
    assert kept is not None and kept.is_deleted is False
    assert (await client.get(f"/api/v1/documents/{keep_id}")).status_code == 200
    assert (await client.get(f"/api/v1/documents/{keep_id}/download")).status_code == 200


async def test_other_claim_document_listing_unaffected(
    client: AsyncClient, make_claim
) -> None:
    claim_a = await make_claim()
    claim_b = await make_claim()
    doc_a = await _upload_text_pdf(client, claim_a["id"], "a.pdf")
    await _upload_text_pdf(client, claim_b["id"], "b.pdf")

    assert (await client.delete(f"/api/v1/documents/{doc_a['id']}")).status_code == 204

    assert (await client.get(f"/api/v1/claims/{claim_a['id']}/documents")).json()["total"] == 0
    assert (await client.get(f"/api/v1/claims/{claim_b['id']}/documents")).json()["total"] == 1


# ---------------------------------------------------------------------------
# Medical prescriptions: classification, doctor name and medicines
# ---------------------------------------------------------------------------

# Verbatim text of the real sample prescription document.
_PRESCRIPTION_SAMPLE_TEXT = (
    "MEDICAL PRESCRIPTION\n"
    "Dr. Neha Kulkarni | General Medicine\n"
    "DOCUMENT DETAILS\n"
    "Patient Name\nAarav Mehta\n"
    "Patient ID\nPAT-2026-1048\n"
    "Prescription Date\n13/06/2026\n"
    "Registration Number\nMMC-458721\n"
    "Diagnosis\nAcute upper respiratory tract infection\n"
    "ITEMS / RESULTS\n"
    "Medicine\nDosage\nFrequency\nDuration\n"
    "Paracetamol 500 mg\n1 tablet\nTwice daily\n3 days\n"
    "Cetirizine 10 mg\n1 tablet\nOnce at night\n5 days\n"
    "Warm saline gargle\nAs directed\nThree times daily\n5 days\n"
    "This sample is for document-extraction testing only, not medical advice."
)

_GENUINE_MEDICAL_REPORT_TEXT = (
    "MEDICAL REPORT\n"
    "Patient Name: Jane Roe\n"
    "Diagnosis: Acute bronchitis\n"
    "Test Results: within normal limits\n"
    "Pathology: mild inflammation"
)


def test_classify_prescription_sample() -> None:
    # Regression: the real prescription sample must be a medical_prescription,
    # not a medical_report pulled in by the generic "Diagnosis" line.
    outcome = classify(_PRESCRIPTION_SAMPLE_TEXT)
    assert outcome.document_type == "medical_prescription"
    assert outcome.confidence > 0.5
    assert "medical prescription" in outcome.matched_keywords


def test_classify_genuine_medical_report() -> None:
    outcome = classify(_GENUINE_MEDICAL_REPORT_TEXT)
    assert outcome.document_type == "medical_report"
    assert outcome.confidence > 0.5


def test_prescription_not_confused_with_medical_report() -> None:
    # Both documents mention "Diagnosis"; the strong/negative signals must keep
    # them apart in the right direction.
    assert classify(_PRESCRIPTION_SAMPLE_TEXT).document_type == "medical_prescription"
    assert classify(_GENUINE_MEDICAL_REPORT_TEXT).document_type == "medical_report"


def test_generic_medical_terms_do_not_qualify_prescription() -> None:
    # "patient" and "diagnosis" alone must never make a prescription.
    outcome = classify("Patient Name: Jane Roe. Diagnosis provided by the doctor.")
    assert outcome.document_type != "medical_prescription"


def test_ambiguous_medical_document_is_other() -> None:
    outcome = classify("Patient Name: Jane Roe\nDoctor: Dr. John Smith\nNotes: routine visit")
    assert outcome.document_type == "other"
    assert outcome.confidence == 0.0


# --- Doctor name extraction -------------------------------------------------

def test_extract_doctor_from_prescription_header() -> None:
    # Regression: the bare header yields the name (was None) and does not
    # absorb the "| General Medicine" specialty.
    fields = extract_fields([(1, _PRESCRIPTION_SAMPLE_TEXT)])
    assert fields["doctor_name"] is not None
    assert fields["doctor_name"].value == "Neha Kulkarni"


def test_extract_doctor_specialty_not_captured_without_pipe() -> None:
    fields = extract_fields([(1, "Dr. Neha Kulkarni General Medicine")])
    assert fields["doctor_name"] is not None
    assert fields["doctor_name"].value == "Neha Kulkarni"


def test_extract_doctor_labelled_formats() -> None:
    for label in ("Doctor Name", "Doctor", "Prescribed By"):
        text = f"{label}: Dr. Anita Rao"
        fields = extract_fields([(1, text)])
        assert fields["doctor_name"] is not None, label
        assert fields["doctor_name"].value == "Anita Rao", label


def test_extract_doctor_prescribed_by_specialty_excluded() -> None:
    fields = extract_fields([(1, "Prescribed By: Dr. Neha Kulkarni | General Medicine")])
    assert fields["doctor_name"].value == "Neha Kulkarni"


def test_extract_doctor_name_absent_returns_none() -> None:
    fields = extract_fields([(1, "Patient Name: Jane Roe\nDiagnosis: flu")])
    assert fields["doctor_name"] is None


# --- Prescription medicines -------------------------------------------------

def test_extract_medicines_from_prescription_sample() -> None:
    medicines = extract_medicines([(1, _PRESCRIPTION_SAMPLE_TEXT)])
    assert len(medicines) == 3
    first = medicines[0]
    assert first.medicine_name == "Paracetamol 500 mg"
    assert first.dosage == "1 tablet"
    assert first.frequency == "Twice daily"
    assert first.duration == "3 days"
    assert first.page == 1


def test_extract_multiple_medicines() -> None:
    medicines = extract_medicines([(1, _PRESCRIPTION_SAMPLE_TEXT)])
    assert [m.medicine_name for m in medicines] == [
        "Paracetamol 500 mg",
        "Cetirizine 10 mg",
        "Warm saline gargle",
    ]


def test_extract_medicines_missing_values_not_invented() -> None:
    text = (
        "Medicine\nDosage\nFrequency\nDuration\n"
        "Paracetamol 500 mg\n1 tablet\nTwice daily\n3 days\n"
        "Ibuprofen 400 mg\n\nOnce daily\n\n"
    )
    medicines = extract_medicines([(1, text)])
    assert len(medicines) == 2
    second = medicines[1]
    assert second.medicine_name == "Ibuprofen 400 mg"
    assert second.dosage is None
    assert second.frequency == "Once daily"
    assert second.duration is None


def test_medicines_not_extracted_from_pharmacy_bill() -> None:
    # The pharmacy "Medicine / Quantity / Amount" table must not produce
    # prescription medicines.
    assert extract_medicines([(1, _PHARMACY_SAMPLE_TEXT)]) == []


def test_medicines_empty_when_no_table() -> None:
    assert extract_medicines([(1, "Patient Name: Jane Roe\nDiagnosis: flu")]) == []


async def test_prescription_end_to_end(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files(
                "prescription.pdf",
                _make_text_pdf(_PRESCRIPTION_SAMPLE_TEXT.splitlines()),
                "application/pdf",
            ),
        )
    ).json()
    assert body["document_type"] == "medical_prescription"

    extraction = (
        await client.get(f"/api/v1/documents/{body['id']}/extraction")
    ).json()
    assert extraction["document_type"] == "medical_prescription"
    assert extraction["fields"]["doctor_name"]["value"] == "Neha Kulkarni"
    assert len(extraction["medicines"]) == 3
    assert extraction["medicines"][0]["medicine_name"] == "Paracetamol 500 mg"


# ---------------------------------------------------------------------------
# Prescription medicines: pipe-delimited (single-line row) layout
# ---------------------------------------------------------------------------

# Exact document text supplied for the pipe-delimited prescription regression.
_PRESCRIPTION_PIPE_TEXT = (
    "MEDICAL PRESCRIPTION\n"
    "Dr. Neha Kulkarni | General Medicine\n"
    "\n"
    "Patient Name: Aarav Mehta\n"
    "Patient ID: PAT-2026-1048\n"
    "Prescription Date: 13/06/2026\n"
    "Registration Number: MMC-458721\n"
    "Diagnosis: Acute upper respiratory tract infection\n"
    "\n"
    "ITEMS / RESULTS\n"
    "\n"
    "Medicine | Dosage | Frequency | Duration\n"
    "Paracetamol 500 mg | 1 tablet | Twice daily | 3 days\n"
    "Cetirizine 10 mg | 1 tablet | Once at night | 5 days\n"
    "Warm saline gargle | As directed | Three times daily | 5 days\n"
    "\n"
    "This sample is for document-extraction testing only, not medical advice."
)


def test_classify_prescription_pipe_text() -> None:
    outcome = classify(_PRESCRIPTION_PIPE_TEXT)
    assert outcome.document_type == "medical_prescription"
    assert outcome.confidence > 0.5


def test_extract_doctor_from_pipe_prescription_header() -> None:
    fields = extract_fields([(1, _PRESCRIPTION_PIPE_TEXT)])
    assert fields["doctor_name"] is not None
    assert fields["doctor_name"].value == "Neha Kulkarni"


def test_extract_medicines_pipe_format_exact_mapping() -> None:
    # All three entries, exact column mapping, strengths kept in the name, and
    # nothing merged/shifted between columns.
    medicines = extract_medicines([(1, _PRESCRIPTION_PIPE_TEXT)])
    assert [
        (m.medicine_name, m.dosage, m.frequency, m.duration) for m in medicines
    ] == [
        ("Paracetamol 500 mg", "1 tablet", "Twice daily", "3 days"),
        ("Cetirizine 10 mg", "1 tablet", "Once at night", "5 days"),
        ("Warm saline gargle", "As directed", "Three times daily", "5 days"),
    ]
    assert all(m.page == 1 for m in medicines)


def test_extract_medicines_pipe_format_missing_values_not_invented() -> None:
    text = (
        "Medicine | Dosage | Frequency | Duration\n"
        "Paracetamol 500 mg | 1 tablet | Twice daily | 3 days\n"
        "Ibuprofen 400 mg |  | Once daily | \n"
    )
    medicines = extract_medicines([(1, text)])
    assert len(medicines) == 2
    second = medicines[1]
    assert second.medicine_name == "Ibuprofen 400 mg"
    assert second.dosage is None
    assert second.frequency == "Once daily"
    assert second.duration is None


async def test_prescription_pipe_end_to_end(
    client: AsyncClient, make_claim
) -> None:
    # Exercises the PDF-extracted text path: the pipe rows survive PDF text
    # extraction and are parsed the same way.
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files(
                "prescription_pipe.pdf",
                _make_text_pdf(_PRESCRIPTION_PIPE_TEXT.splitlines()),
                "application/pdf",
            ),
        )
    ).json()
    assert body["document_type"] == "medical_prescription"

    extraction = (
        await client.get(f"/api/v1/documents/{body['id']}/extraction")
    ).json()
    assert extraction["fields"]["doctor_name"]["value"] == "Neha Kulkarni"
    records = [
        (m["medicine_name"], m["dosage"], m["frequency"], m["duration"])
        for m in extraction["medicines"]
    ]
    assert records == [
        ("Paracetamol 500 mg", "1 tablet", "Twice daily", "3 days"),
        ("Cetirizine 10 mg", "1 tablet", "Once at night", "5 days"),
        ("Warm saline gargle", "As directed", "Three times daily", "5 days"),
    ]


# ---------------------------------------------------------------------------
# Diagnostic report: classification, fields and structured test results
# ---------------------------------------------------------------------------

# Verbatim text of the real sample laboratory diagnostic report. Note the
# en-dash (U+2013) in the ranges and the micro sign (U+00B5) in "/µL".
_DIAGNOSTIC_SAMPLE_TEXT = (
    "LABORATORY DIAGNOSTIC REPORT\n"
    "CITYCARE DIAGNOSTICS | Pune, Maharashtra\n"
    "DOCUMENT DETAILS\n"
    "Patient Name\nAarav Mehta\n"
    "Patient ID\nPAT-2026-1048\n"
    "Policy Number\nPOL-IND-482901\n"
    "Report Number\nLAB-260614-309\n"
    "Report Date\n14/06/2026\n"
    "Referring Doctor\nDr. Neha Kulkarni\n"
    "ITEMS / RESULTS\n"
    "Test Name\nResult\nReference Range\n"
    "Haemoglobin\n14.2 g/dL\n13.0–17.0 g/dL\n"
    "Total WBC Count\n7,200 /µL\n4,000–11,000 /µL\n"
    "Platelet Count\n250,000 /µL\n150,000–450,000 /µL\n"
    "Fasting Blood Glucose\n92 mg/dL\n70–100 mg/dL\n"
    "Values are invented for software testing and are not real patient results."
)

# A genuine insurance policy: it carries a policy number *and* the stronger
# insurance-specific evidence (schedule, coverage, sum insured, premium,
# policy period, exclusions).
_INSURANCE_POLICY_SAMPLE_TEXT = (
    "INSURANCE POLICY SCHEDULE\n"
    "Policy Number: POL-HLTH-2026-7788\n"
    "Policyholder: Aarav Mehta\n"
    "Name of Insured: Aarav Mehta\n"
    "Sum Insured: 500000.00\n"
    "Premium: 12500.00\n"
    "Policy Period: 01/01/2026 to 31/12/2026\n"
    "Coverage: Hospitalisation and day-care procedures\n"
    "Exclusions: Pre-existing conditions during the waiting period"
)


def test_classify_diagnostic_report_sample() -> None:
    # Regression: the sample must be a diagnostic_report, not an
    # insurance_policy pulled in by its "Policy Number" line.
    outcome = classify(_DIAGNOSTIC_SAMPLE_TEXT)
    assert outcome.document_type == "diagnostic_report"
    assert outcome.confidence > 0.5
    assert "laboratory diagnostic report" in outcome.matched_keywords


def test_diagnostic_report_not_insurance_policy() -> None:
    assert classify(_DIAGNOSTIC_SAMPLE_TEXT).document_type != "insurance_policy"


def test_classify_actual_insurance_policy() -> None:
    outcome = classify(_INSURANCE_POLICY_SAMPLE_TEXT)
    assert outcome.document_type == "insurance_policy"
    assert outcome.confidence > 0.5


def test_policy_number_alone_is_not_insurance_policy() -> None:
    # A bare policy number is only a weak, contextual signal.
    outcome = classify("Policy Number: POL-12345")
    assert outcome.document_type != "insurance_policy"
    assert outcome.document_type == "other"


def test_weak_evidence_does_not_produce_confident_classification() -> None:
    outcome = classify("Policy Number POL-1\nReport of the visit")
    assert outcome.confidence < 0.5


def test_extract_diagnostic_report_fields() -> None:
    fields = extract_fields([(1, _DIAGNOSTIC_SAMPLE_TEXT)])
    assert fields["laboratory_name"] is not None
    assert fields["laboratory_name"].value == "CITYCARE DIAGNOSTICS"
    assert fields["report_number"] is not None
    assert fields["report_number"].value == "LAB-260614-309"
    assert fields["report_date"] is not None
    assert fields["report_date"].value == "14/06/2026"
    assert fields["referring_doctor"] is not None
    assert fields["referring_doctor"].value == "Neha Kulkarni"


def test_laboratory_name_not_confused_with_hospital_or_pharmacy() -> None:
    # The diagnostic sample has no hospital/pharmacy name; the hospital and
    # pharmacy samples have no laboratory name.
    diagnostic = extract_fields([(1, _DIAGNOSTIC_SAMPLE_TEXT)])
    assert diagnostic["hospital_name"] is None
    assert diagnostic["pharmacy_name"] is None

    hospital = extract_fields([(1, _HOSPITAL_SAMPLE_TEXT)])
    assert hospital["laboratory_name"] is None

    pharmacy = extract_fields([(1, _PHARMACY_SAMPLE_TEXT)])
    assert pharmacy["laboratory_name"] is None


def test_extract_laboratory_name_labelled() -> None:
    fields = extract_fields([(1, "Laboratory Name: Citycare Diagnostics")])
    assert fields["laboratory_name"] is not None
    assert fields["laboratory_name"].value == "Citycare Diagnostics"


def test_extract_report_number_absent_returns_none() -> None:
    fields = extract_fields([(1, "Patient Name: Jane Roe\nDiagnosis: flu")])
    assert fields["report_number"] is None
    assert fields["report_date"] is None
    assert fields["referring_doctor"] is None


def test_extract_test_results_exact_records() -> None:
    results = extract_test_results([(1, _DIAGNOSTIC_SAMPLE_TEXT)])
    assert [
        (r.test_name, r.result, r.unit, r.reference_range) for r in results
    ] == [
        ("Haemoglobin", "14.2", "g/dL", "13.0–17.0 g/dL"),
        ("Total WBC Count", "7,200", "/µL", "4,000–11,000 /µL"),
        ("Platelet Count", "250,000", "/µL", "150,000–450,000 /µL"),
        ("Fasting Blood Glucose", "92", "mg/dL", "70–100 mg/dL"),
    ]
    assert all(r.page == 1 for r in results)


def test_test_results_do_not_confuse_reference_range_with_result() -> None:
    results = extract_test_results([(1, _DIAGNOSTIC_SAMPLE_TEXT)])
    assert results
    for record in results:
        assert record.result is not None
        assert record.reference_range is not None
        # The result must be the value column, never the reference range.
        assert record.result != record.reference_range
        assert "–" not in record.result


def test_extract_test_results_missing_values_not_invented() -> None:
    text = (
        "Test Name\nResult\nUnit\nReference Range\n"
        "Haemoglobin\n14.2\ng/dL\n13.0-17.0 g/dL\n"
        "Vitamin D\n\n\n\n"
    )
    results = extract_test_results([(1, text)])
    assert len(results) == 2
    second = results[1]
    assert second.test_name == "Vitamin D"
    assert second.result is None
    assert second.unit is None
    assert second.reference_range is None


def test_extract_test_results_pipe_layout() -> None:
    text = (
        "Test Name | Result | Unit | Reference Range\n"
        "Haemoglobin | 14.2 | g/dL | 13.0-17.0 g/dL\n"
        "Fasting Blood Glucose | 92 | mg/dL | 70-100 mg/dL\n"
    )
    results = extract_test_results([(1, text)])
    assert [
        (r.test_name, r.result, r.unit, r.reference_range) for r in results
    ] == [
        ("Haemoglobin", "14.2", "g/dL", "13.0-17.0 g/dL"),
        ("Fasting Blood Glucose", "92", "mg/dL", "70-100 mg/dL"),
    ]


def test_test_results_empty_when_no_table() -> None:
    assert extract_test_results([(1, _PHARMACY_SAMPLE_TEXT)]) == []
    assert extract_test_results([(1, _PRESCRIPTION_SAMPLE_TEXT)]) == []
    assert extract_test_results([(1, _HOSPITAL_SAMPLE_TEXT)]) == []


def test_existing_document_types_still_classify() -> None:
    # Guard against regressions in the other categories.
    assert classify(_HOSPITAL_SAMPLE_TEXT).document_type == "hospital_bill"
    assert classify(_PHARMACY_SAMPLE_TEXT).document_type == "pharmacy_bill"
    assert (
        classify(_PRESCRIPTION_SAMPLE_TEXT).document_type
        == "medical_prescription"
    )
    assert (
        classify(_GENUINE_MEDICAL_REPORT_TEXT).document_type == "medical_report"
    )
    assert (
        classify(_DISCHARGE_SUMMARY_TEXT).document_type == "discharge_summary"
    )


async def test_diagnostic_report_end_to_end(
    client: AsyncClient, make_claim
) -> None:
    # Exercises the PDF text-extraction path for the exact sample.
    claim = await make_claim()
    body = (
        await client.post(
            f"/api/v1/claims/{claim['id']}/documents/upload",
            files=_upload_files(
                "diagnostic_report.pdf",
                _make_text_pdf(_DIAGNOSTIC_SAMPLE_TEXT.splitlines()),
                "application/pdf",
            ),
        )
    ).json()
    assert body["document_type"] == "diagnostic_report"

    extraction = (
        await client.get(f"/api/v1/documents/{body['id']}/extraction")
    ).json()
    assert extraction["document_type"] == "diagnostic_report"
    assert extraction["fields"]["laboratory_name"]["value"] == "CITYCARE DIAGNOSTICS"
    assert extraction["fields"]["report_number"]["value"] == "LAB-260614-309"
    assert [r["test_name"] for r in extraction["test_results"]] == [
        "Haemoglobin",
        "Total WBC Count",
        "Platelet Count",
        "Fasting Blood Glucose",
    ]
