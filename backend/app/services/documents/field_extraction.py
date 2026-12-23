"""Rule-based extraction of structured fields from document text.

Every field is extracted with an explicit, explainable regular expression that
is anchored to a *label* (for example ``Policy Number:``). This deliberately
avoids treating any bare number as an identifier: without the matching label a
value is reported as unavailable rather than guessed.

Extraction never invents values - a field that is not found is returned as
``None`` - and it makes no coverage or approval decisions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

# The canonical set of fields this extractor attempts to find.
FIELD_NAMES: tuple[str, ...] = (
    "customer_name",
    "policy_number",
    "claim_number",
    "document_date",
    "admission_date",
    "discharge_date",
    "hospital_name",
    "pharmacy_name",
    "laboratory_name",
    "bill_number",
    "report_number",
    "report_date",
    "total_amount",
    "patient_name",
    "doctor_name",
    "referring_doctor",
)

# Date fields whose candidate value must additionally validate as a real
# calendar date (so a "document date" that is really a GPA is rejected).
_DATE_FIELD_NAMES: frozenset[str] = frozenset(
    {"document_date", "admission_date", "discharge_date", "report_date"}
)

# Reserved key under which the nested diagnostic ``test_results`` collection is
# stored inside the document's ``extracted_fields`` JSON. It is intentionally
# *not* a flat field, so it never appears in ``FIELD_NAMES``.
TEST_RESULTS_KEY = "test_results"

# Reusable fragments. Internal whitespace is limited to spaces/tabs so a match
# never runs across a line boundary into an unrelated field.
# A *candidate* date token. It captures date-like strings; the value is only
# accepted after it has been validated as a real calendar date (see
# ``_parse_date``), so decimal values such as "8.49/10" are rejected.
_DATE_TOKEN = (
    r"(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}"
    r"|\d{1,2}[ \t]+[A-Za-z]{3,9}\.?,?[ \t]+\d{2,4}"
    r"|[A-Za-z]{3,9}\.?[ \t]+\d{1,2},?[ \t]+\d{2,4})"
)
_AMOUNT = r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
_NAME = r"([A-Z][A-Za-z.'-]+(?:[ \t]+[A-Z][A-Za-z.'-]+){1,3})"
_IDENT = r"([A-Z0-9][A-Z0-9][A-Z0-9\-/]{2,})"

# Hospital-name fragments. Facility keywords are matched case-insensitively so
# all-caps OCR headers (for example "... MULTISPECIALITY HOSPITAL") are found,
# and generic header words (HOSPITAL/INVOICE/TAX) are excluded from the captured
# name via a lookahead so the invoice wording is never returned as the name.
_FACILITY = (
    r"(?:Hospital|Clinic|Medical\s+Cent(?:re|er)|Health\s+Cent(?:re|er)|"
    r"Nursing\s+Home|Polyclinic|Institute)"
)
_HOSP_WORD = r"(?!(?:HOSPITAL|INVOICE|TAX)\b)[A-Z][A-Za-z0-9&.'-]*"
_HOSP_NAME = rf"({_HOSP_WORD}(?:[ \t]+{_HOSP_WORD}){{0,4}}[ \t]+{_FACILITY})"

# Pharmacy-name fragments mirror the hospital ones: the facility keyword is
# matched case-insensitively for all-caps headers, and generic words such as
# PHARMACY/CASH/MEMO/INVOICE are excluded from the captured name. Note the
# pharmacy facility keywords are deliberately disjoint from `_FACILITY`, so a
# `pharmacy_name` is never mistaken for a `hospital_name` (requirement: do not
# infer one from the other).
_PHARMACY_FACILITY = (
    r"(?:Pharmacy|Chemist|Dispensary|Medical\s+Store|Drug\s+Store)"
)
_PHARM_WORD = r"(?!(?:PHARMACY|CHEMIST|CASH|MEMO|INVOICE|TAX|BILL)\b)[A-Z][A-Za-z0-9&.'-]*"
_PHARM_NAME = rf"({_PHARM_WORD}(?:[ \t]+{_PHARM_WORD}){{0,4}}[ \t]+{_PHARMACY_FACILITY})"

# Laboratory-name fragments. The facility keywords (Diagnostics/Laboratory/
# Pathology) are deliberately disjoint from both the hospital and pharmacy
# keyword sets, so a laboratory name is never captured as a hospital or
# pharmacy name (and vice versa). Generic header words such as LABORATORY,
# DIAGNOSTIC and REPORT are excluded from the captured name.
_LAB_FACILITY = (
    r"(?:Diagnostics|Diagnostic\s+Cent(?:re|er)|Laboratories|Laboratory|"
    r"Pathology|Path\s*Lab|Labs?)\b"
)
_LAB_WORD = r"(?!(?:LABORATORY|DIAGNOSTIC|REPORT|LAB)\b)[A-Z][A-Za-z0-9&.'-]*"
_LAB_NAME = rf"({_LAB_WORD}(?:[ \t]+{_LAB_WORD}){{0,4}}[ \t]+{_LAB_FACILITY})"

# Doctor-name fragments. A doctor's name may follow a label ("Doctor Name:",
# "Prescribed By:") or a bare "Dr." in a prescription header. Medical specialty
# terms are skipped as name tokens so a "| General Medicine" suffix (or an
# unpiped "General Medicine") is never captured as part of the name.
_SPECIALTY = (
    r"(?:General|Internal|Family|Emergency|Medicine|Surgery|Surgeon|Physician|"
    r"Consultant|Cardio(?:logy|logist)?|Derma(?:tology|tologist)?|"
    r"Neuro(?:logy|logist|surgeon)?|Ortho(?:pedics|pedic)?|Pediatric(?:s|ian)?|"
    r"Gynecology|Gynaecology|Obstetrics|Radiology|Pathology|Psychiatry|"
    r"Dentistry|Dentist|Ophthalmology)"
)
_DOCTOR_WORD = rf"(?!(?:{_SPECIALTY})\b)[A-Z][A-Za-z.'-]+"
_DOCTOR_NAME = rf"({_DOCTOR_WORD}(?:[ \t]+{_DOCTOR_WORD}){{1,3}})"

# Prescription medicines table. Column labels normally appear one per line (as
# produced by the PDF/OCR text layer); the mapping normalises them to the
# canonical medicine fields. A table is only parsed when it has a medicine
# column plus at least one dosage/frequency/duration column, which keeps the
# unrelated "Medicine / Quantity / Amount" table of a pharmacy bill out.
_MEDICINE_COLUMNS: dict[str, str] = {
    "medicine": "medicine_name",
    "medicine name": "medicine_name",
    "drug": "medicine_name",
    "drug name": "medicine_name",
    "dosage": "dosage",
    "dose": "dosage",
    "frequency": "frequency",
    "duration": "duration",
    "duration (days)": "duration",
}

# Diagnostic test-result table. Column labels are normalised to the canonical
# test-result fields; a table is only parsed when it has a test-name column
# plus at least one of result/reference-range, which keeps the unrelated
# medicine and billing tables out.
_TEST_COLUMNS: dict[str, str] = {
    "test name": "test_name",
    "test": "test_name",
    "investigation": "test_name",
    "investigation name": "test_name",
    "parameter": "test_name",
    "result": "result",
    "result value": "result",
    "observed value": "result",
    "unit": "unit",
    "units": "unit",
    "reference range": "reference_range",
    "reference interval": "reference_range",
    "normal range": "reference_range",
    "bio. ref. interval": "reference_range",
    "biological reference interval": "reference_range",
}

# Calendar date formats accepted by the extractor. Numeric day-first variants
# are tried before interpreting ambiguous values; every candidate must parse to
# a real date, which rejects GPAs, standalone decimals and impossible dates.
_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d-%m-%y",
    "%d/%m/%y",
    "%d %b %Y",
    "%d %B %Y",
    "%d %b, %Y",
    "%d %B, %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d-%b-%Y",
)

# Ordered, labelled patterns per field. The first pattern that matches (scanning
# pages in order, then patterns in order) wins.
_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "policy_number": (
        re.compile(rf"(?:policy\s*(?:no\.?|number)|policy\s*#)\s*[:#]?\s*{_IDENT}", re.I),
    ),
    "claim_number": (
        re.compile(rf"(?:claim\s*(?:no\.?|number)|claim\s*#)\s*[:#]?\s*{_IDENT}", re.I),
    ),
    "bill_number": (
        re.compile(
            rf"(?:bill\s*(?:no\.?|number)|invoice\s*(?:no\.?|number)|bill\s*#)\s*[:#]?\s*{_IDENT}",
            re.I,
        ),
    ),
    "report_number": (
        re.compile(
            rf"(?:report\s*(?:no\.?|number)|report\s*#)\s*[:#]?\s*{_IDENT}",
            re.I,
        ),
    ),
    "document_date": (
        # Only *explicit* document/issue/report date labels qualify. The generic
        # "date" fallback is guarded so it can never match the "Date" inside
        # "Admission Date" or "Discharge Date"; when no explicit label is
        # present the field stays ``None`` rather than borrowing another date.
        re.compile(
            rf"(?:document\s*date|issue\s*date|date\s*of\s*issue|report\s*date|"
            rf"bill\s*date|prescription\s*date|dated|"
            rf"(?<!admission\s)(?<!discharge\s)date)\s*[:#]?\s*{_DATE_TOKEN}",
            re.I,
        ),
    ),
    "admission_date": (
        re.compile(
            rf"(?:admission\s*date|date\s*of\s*admission)\s*[:#]?\s*{_DATE_TOKEN}",
            re.I,
        ),
    ),
    "discharge_date": (
        re.compile(
            rf"(?:discharge\s*date|date\s*of\s*discharge)\s*[:#]?\s*{_DATE_TOKEN}",
            re.I,
        ),
    ),
    "report_date": (
        re.compile(
            rf"(?:report\s*date|date\s*of\s*report)\s*[:#]?\s*{_DATE_TOKEN}",
            re.I,
        ),
    ),
    "total_amount": (
        re.compile(
            rf"(?:grand\s*total|total\s*amount|amount\s*payable|total)\s*[:#]?\s*"
            rf"(?:rs\.?|inr|usd|\$|₹)?\s*{_AMOUNT}",
            re.I,
        ),
    ),
    "hospital_name": (
        # 1) Labelled forms: "Hospital Name:", "Hospital:", "Healthcare Provider:".
        re.compile(
            rf"(?:hospital\s*name|health\s*care\s*provider|healthcare\s*provider|"
            rf"hospital|clinic)\b\s*[:#]?\s*{_HOSP_NAME}",
            re.I,
        ),
        # 2) Invoice header: a name beside or directly below "HOSPITAL TAX INVOICE".
        re.compile(
            rf"(?:hospital\s+tax\s+invoice|tax\s+invoice|hospital\s+invoice)"
            rf"[ \t]*:?[ \t]*\n?[ \t]*{_HOSP_NAME}",
            re.I,
        ),
        # 3) Unlabelled fallback: a proper name ending in a facility keyword.
        re.compile(_HOSP_NAME, re.I),
    ),
    "pharmacy_name": (
        # 1) Labelled forms: "Pharmacy Name:", "Pharmacy:", "Chemist:".
        re.compile(
            rf"(?:pharmacy\s*name|medical\s*store|drug\s*store|pharmacy|chemist)"
            rf"\b\s*[:#]?\s*{_PHARM_NAME}",
            re.I,
        ),
        # 2) Cash-memo/invoice header: a name beside or directly below the phrase.
        re.compile(
            rf"(?:pharmacy\s+cash\s+memo|cash\s+memo|pharmacy\s+invoice|"
            rf"pharmacy\s+bill|medical\s+store\s+bill)"
            rf"[ \t]*:?[ \t]*\n?[ \t]*{_PHARM_NAME}",
            re.I,
        ),
        # 3) Unlabelled fallback: a proper name ending in a pharmacy keyword.
        re.compile(_PHARM_NAME, re.I),
    ),
    "laboratory_name": (
        # 1) Labelled forms that require an explicit separator so the header
        #    phrase "Laboratory Diagnostic Report" is not read as a label.
        re.compile(
            rf"(?:laboratory\s*name|lab\s*name|laboratory|lab)\s*[:#]\s*{_LAB_NAME}",
            re.I,
        ),
        # 2) Report header: the lab name beside or directly below the header.
        re.compile(
            rf"(?:laboratory\s+diagnostic\s+report|diagnostic\s+report|"
            rf"medical\s+diagnostic\s+report)"
            rf"[ \t]*:?[ \t]*\n?[ \t]*{_LAB_NAME}",
            re.I,
        ),
        # 3) Unlabelled fallback: a proper name ending in a laboratory keyword.
        re.compile(_LAB_NAME, re.I),
    ),
    "patient_name": (
        re.compile(rf"(?:patient\s*name|name\s*of\s*patient|patient)\s*[:#]?\s*{_NAME}", re.I),
    ),
    "doctor_name": (
        # 1) Labelled forms: "Doctor Name:", "Doctor:", "Prescribed By:", etc.
        re.compile(
            rf"(?:treating\s*doctor|attending\s*doctor|doctor\s*name|doctor|"
            rf"physician|consultant|prescribed\s*by|referred\s*by)"
            rf"\s*[:#]?\s*(?:Dr\.?\s*)?{_DOCTOR_NAME}",
            re.I,
        ),
        # 2) Prescription header: a bare "Dr. Neha Kulkarni | General Medicine"
        #    at the start of a line; the specialty after "|" is not captured.
        re.compile(rf"(?:^|\n)[ \t]*(?:Dr\.?)[ \t]*{_DOCTOR_NAME}", re.I),
    ),
    "referring_doctor": (
        re.compile(
            rf"(?:referring\s*doctor|referring\s*physician|referral\s*doctor|"
            rf"referred\s*by)\s*[:#]?\s*(?:Dr\.?\s*)?{_DOCTOR_NAME}",
            re.I,
        ),
    ),
    "customer_name": (
        re.compile(
            rf"(?:customer\s*name|policy\s*holder|policyholder|name\s*of\s*insured|"
            rf"insured\s*name)\s*[:#]?\s*{_NAME}",
            re.I,
        ),
    ),
}


@dataclass
class LocatedField:
    """A field value together with the page it was found on."""

    value: str
    page: int | None


def _clean(value: str) -> str:
    """Trim surrounding whitespace and stray separators from a match."""
    return value.strip().strip(".,;:").strip()


def _parse_date(value: str) -> date | None:
    """Return ``value`` parsed as a real calendar date, or ``None``.

    A candidate is accepted only when it matches one of the supported formats
    *and* represents an actual date, so values like ``8.49/10``, standalone
    decimals or impossible dates (``2026-02-30``) are rejected.
    """
    candidate = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def extract_fields(pages: Iterable[tuple[int, str]]) -> dict[str, LocatedField | None]:
    """Extract structured fields from ``(page_number, text)`` pairs.

    Returns a mapping of every field name to a :class:`LocatedField` or ``None``
    when the field could not be found. Missing fields are never fabricated.
    """
    page_list = list(pages)
    results: dict[str, LocatedField | None] = {name: None for name in FIELD_NAMES}

    for name, patterns in _PATTERNS.items():
        matcher = _find_valid_date if name in _DATE_FIELD_NAMES else _match_first
        for page_number, text in page_list:
            if not text:
                continue
            found = matcher(text, patterns)
            if found is not None:
                results[name] = LocatedField(value=found, page=page_number)
                break

    return results


def _match_first(text: str, patterns: tuple[re.Pattern[str], ...]) -> str | None:
    """Return the first non-empty captured group across ``patterns``."""
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            value = _clean(match.group(1))
            if value:
                return value
    return None


def _find_valid_date(text: str, patterns: tuple[re.Pattern[str], ...]) -> str | None:
    """Return the first pattern match that is a real calendar date.

    Scans labelled patterns first (so a ``Date:`` / ``Bill Date:`` value wins)
    and only falls back to an unlabelled scan when no labelled value validates.
    """
    for pattern in patterns:
        for match in pattern.finditer(text):
            value = _clean(match.group(1))
            if value and _parse_date(value) is not None:
                return value
    return None


@dataclass
class MedicineItem:
    """One prescribed medicine row with only the cells that were present."""

    medicine_name: str
    dosage: str | None = None
    frequency: str | None = None
    duration: str | None = None
    page: int | None = None

    def as_dict(self) -> dict[str, str | int | None]:
        """Plain mapping suitable for JSON storage."""
        return {
            "medicine_name": self.medicine_name,
            "dosage": self.dosage,
            "frequency": self.frequency,
            "duration": self.duration,
            "page": self.page,
        }


def _clean_optional(value: str | None) -> str | None:
    """Clean a table cell, returning ``None`` for an empty/missing value."""
    if value is None:
        return None
    cleaned = _clean(value)
    return cleaned or None


def _split_pipe_row(line: str) -> list[str] | None:
    """Split a pipe-delimited row (``a | b | c``) into stripped cells."""
    if "|" not in line:
        return None
    return [cell.strip() for cell in line.split("|")]


def _parse_pipe_table(lines: list[str], page_number: int) -> list[MedicineItem] | None:
    """Parse a pipe-delimited medicines table (header and rows on one line).

    Returns ``None`` when no pipe-delimited header is present so the caller can
    fall back to the line-oriented layout.
    """
    for index, line in enumerate(lines):
        header_cells = _split_pipe_row(line)
        if not header_cells:
            continue
        columns = [_MEDICINE_COLUMNS.get(cell.lower()) for cell in header_cells]
        if None in columns or "medicine_name" not in columns:
            continue
        if not any(col in ("dosage", "frequency", "duration") for col in columns):
            continue

        items: list[MedicineItem] = []
        for row in lines[index + 1 :]:
            if not row:
                continue
            cells = _split_pipe_row(row)
            if cells is None:
                break  # a non-tabular line ends the medicines table
            values = dict(zip(columns, cells))
            name = values.get("medicine_name", "").strip()
            if not name:
                continue
            items.append(
                MedicineItem(
                    medicine_name=name,
                    dosage=_clean_optional(values.get("dosage")),
                    frequency=_clean_optional(values.get("frequency")),
                    duration=_clean_optional(values.get("duration")),
                    page=page_number,
                )
            )
        return items
    return None


def _parse_column_table(lines: list[str], page_number: int) -> list[MedicineItem]:
    """Parse the line-oriented layout (one column label / cell per line).

    The table is recognised by a run of consecutive column-label lines (for
    example ``Medicine`` / ``Dosage`` / ``Frequency`` / ``Duration``); the rows
    that follow are read as fixed-width groups of cells.
    """
    header_start: int | None = None
    columns: list[str] = []
    index = 0
    while index < len(lines):
        if _MEDICINE_COLUMNS.get(lines[index].lower()) is None:
            index += 1
            continue
        run: list[str] = []
        cursor = index
        while cursor < len(lines):
            column = _MEDICINE_COLUMNS.get(lines[cursor].lower())
            if column is None or column in run:
                break
            run.append(column)
            cursor += 1
        if (
            "medicine_name" in run
            and len(run) >= 2
            and any(col in run for col in ("dosage", "frequency", "duration"))
        ):
            header_start, columns = index, run
            break
        index += 1

    if header_start is None:
        return []

    width = len(columns)
    items: list[MedicineItem] = []
    row_start = header_start + width
    while row_start + width <= len(lines):
        cells = lines[row_start : row_start + width]
        row_start += width
        # A further section header means the medicines table has ended.
        if any(_MEDICINE_COLUMNS.get(cell.lower()) for cell in cells):
            break
        values = dict(zip(columns, cells))
        name = values.get("medicine_name", "").strip()
        if not name:
            continue
        items.append(
            MedicineItem(
                medicine_name=name,
                dosage=_clean_optional(values.get("dosage")),
                frequency=_clean_optional(values.get("frequency")),
                duration=_clean_optional(values.get("duration")),
                page=page_number,
            )
        )
    return items


def _extract_medicines_from_text(text: str, page_number: int) -> list[MedicineItem]:
    """Parse a medicines table from a single page of text.

    Two layouts are supported: pipe-delimited rows (``Medicine | Dosage | ...``
    with one row per line) and the line-oriented layout where each column label
    and each cell occupies its own line. Values are taken verbatim - a missing
    dosage or duration stays ``None`` and is never fabricated.
    """
    lines = [line.strip() for line in text.splitlines()]

    pipe_items = _parse_pipe_table(lines, page_number)
    if pipe_items is not None:
        return pipe_items

    return _parse_column_table(lines, page_number)


def extract_medicines(pages: Iterable[tuple[int, str]]) -> list[MedicineItem]:
    """Extract prescribed-medicine rows from ``(page_number, text)`` pairs.

    This is deliberately separate from :func:`extract_fields`: medicines are a
    nested collection, not a flat labelled field, so they are kept out of the
    generic field result. Only explicitly present cells are returned.
    """
    items: list[MedicineItem] = []
    for page_number, text in pages:
        if text:
            items.extend(_extract_medicines_from_text(text, page_number))
    return items


@dataclass
class TestResultItem:
    """One diagnostic test-result row with only the cells that were present.

    ``result`` holds the value text and ``unit`` the measurement unit; when a
    layout supplies them combined (``14.2 g/dL``) they are split apart. A
    missing result, unit or reference range stays ``None`` and is never
    guessed. No normality/abnormality judgement is made.
    """

    test_name: str
    result: str | None = None
    unit: str | None = None
    reference_range: str | None = None
    page: int | None = None

    def as_dict(self) -> dict[str, str | int | None]:
        """Plain mapping suitable for JSON storage."""
        return {
            "test_name": self.test_name,
            "result": self.result,
            "unit": self.unit,
            "reference_range": self.reference_range,
            "page": self.page,
        }


# A numeric result optionally followed by its unit, e.g. "14.2 g/dL",
# "7,200 /µL" or "92 mg/dL". The trailing text (if any) is the unit.
_RESULT_VALUE_RE = re.compile(r"^([+-]?\d[\d,]*(?:\.\d+)?)[ \t]*(.*)$")


def _split_result_unit(value: str) -> tuple[str | None, str | None]:
    """Split a combined result cell into ``(result, unit)``.

    ``"14.2 g/dL"`` becomes ``("14.2", "g/dL")``. When the cell is not a
    value+unit pair (for example a qualitative result such as ``"Negative"``)
    the whole text is returned as the result with no unit.
    """
    match = _RESULT_VALUE_RE.match(value)
    if match and match.group(2).strip():
        return match.group(1), match.group(2).strip()
    return value, None


def _build_test_item(
    test_name: str, values: dict[str, str], page_number: int
) -> TestResultItem:
    """Build one :class:`TestResultItem` from a row's column values.

    The unit is taken from a dedicated unit column when present; otherwise it
    is split out of the result cell. Missing cells remain ``None``.
    """
    result = _clean_optional(values.get("result"))
    unit = _clean_optional(values.get("unit"))
    if result is not None and unit is None:
        result, unit = _split_result_unit(result)
    return TestResultItem(
        test_name=test_name,
        result=result,
        unit=unit,
        reference_range=_clean_optional(values.get("reference_range")),
        page=page_number,
    )


def _parse_test_pipe_table(
    lines: list[str], page_number: int
) -> list[TestResultItem] | None:
    """Parse a pipe-delimited test-results table (header and rows on one line).

    Returns ``None`` when no pipe-delimited header is present so the caller can
    fall back to the line-oriented layout.
    """
    for index, line in enumerate(lines):
        header_cells = _split_pipe_row(line)
        if not header_cells:
            continue
        columns = [_TEST_COLUMNS.get(cell.lower()) for cell in header_cells]
        if None in columns or "test_name" not in columns:
            continue
        if not any(col in ("result", "reference_range") for col in columns):
            continue

        items: list[TestResultItem] = []
        for row in lines[index + 1 :]:
            if not row:
                continue
            cells = _split_pipe_row(row)
            if cells is None:
                break  # a non-tabular line ends the test-results table
            values = dict(zip(columns, cells))
            name = values.get("test_name", "").strip()
            if not name:
                continue
            items.append(_build_test_item(name, values, page_number))
        return items
    return None


def _parse_test_column_table(lines: list[str], page_number: int) -> list[TestResultItem]:
    """Parse the line-oriented test-results layout (one cell per line).

    The table is recognised by a run of consecutive column-label lines (for
    example ``Test Name`` / ``Result`` / ``Reference Range``); the rows that
    follow are read as fixed-width groups of cells. Reference ranges are kept
    in their own column and are never mistaken for results.
    """
    header_start: int | None = None
    columns: list[str] = []
    index = 0
    while index < len(lines):
        if _TEST_COLUMNS.get(lines[index].lower()) is None:
            index += 1
            continue
        run: list[str] = []
        cursor = index
        while cursor < len(lines):
            column = _TEST_COLUMNS.get(lines[cursor].lower())
            if column is None or column in run:
                break
            run.append(column)
            cursor += 1
        if (
            "test_name" in run
            and len(run) >= 2
            and any(col in run for col in ("result", "reference_range"))
        ):
            header_start, columns = index, run
            break
        index += 1

    if header_start is None:
        return []

    width = len(columns)
    items: list[TestResultItem] = []
    row_start = header_start + width
    while row_start + width <= len(lines):
        cells = lines[row_start : row_start + width]
        row_start += width
        # A further section header means the test-results table has ended.
        if any(_TEST_COLUMNS.get(cell.lower()) for cell in cells):
            break
        values = dict(zip(columns, cells))
        name = values.get("test_name", "").strip()
        if not name:
            continue
        items.append(_build_test_item(name, values, page_number))
    return items


def _extract_test_results_from_text(
    text: str, page_number: int
) -> list[TestResultItem]:
    """Parse a test-results table from a single page of text.

    Two layouts are supported: pipe-delimited rows (``Test Name | Result | ...``)
    with one row per line, and the line-oriented layout where each column label
    and each cell occupies its own line. Values are taken verbatim - a missing
    result, unit or reference range stays ``None`` and is never fabricated.
    """
    lines = [line.strip() for line in text.splitlines()]

    pipe_items = _parse_test_pipe_table(lines, page_number)
    if pipe_items is not None:
        return pipe_items

    return _parse_test_column_table(lines, page_number)


def extract_test_results(
    pages: Iterable[tuple[int, str]],
) -> list[TestResultItem]:
    """Extract diagnostic test-result rows from ``(page_number, text)`` pairs.

    Like :func:`extract_medicines` this is a nested collection that is kept out
    of the flat field result. Only explicitly present cells are returned and the
    page they came from is preserved.
    """
    items: list[TestResultItem] = []
    for page_number, text in pages:
        if text:
            items.extend(_extract_test_results_from_text(text, page_number))
    return items
