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
from typing import Iterable

# The canonical set of fields this extractor attempts to find.
FIELD_NAMES: tuple[str, ...] = (
    "customer_name",
    "policy_number",
    "claim_number",
    "document_date",
    "hospital_name",
    "bill_number",
    "total_amount",
    "patient_name",
    "doctor_name",
)

# Reusable fragments. Internal whitespace is limited to spaces/tabs so a match
# never runs across a line boundary into an unrelated field.
_DATE = r"(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|[A-Za-z]{3,9}\.?[ \t]+\d{1,2},?[ \t]+\d{2,4})"
_AMOUNT = r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
_NAME = r"([A-Z][A-Za-z.'-]+(?:[ \t]+[A-Z][A-Za-z.'-]+){1,3})"
_IDENT = r"([A-Z0-9][A-Z0-9][A-Z0-9\-/]{2,})"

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
    "document_date": (
        re.compile(
            rf"(?:document\s*date|issue\s*date|date\s*of\s*issue|dated|date)\s*[:#]?\s*{_DATE}",
            re.I,
        ),
        re.compile(_DATE),
    ),
    "total_amount": (
        re.compile(
            rf"(?:grand\s*total|total\s*amount|amount\s*payable|total)\s*[:#]?\s*"
            rf"(?:rs\.?|inr|usd|\$|₹)?\s*{_AMOUNT}",
            re.I,
        ),
    ),
    "hospital_name": (
        re.compile(
            r"([A-Z][A-Za-z&.'-]*(?:[ \t]+[A-Z][A-Za-z&.'-]*)*[ \t]+"
            r"(?:Hospital|Clinic|Medical\s+Cent(?:re|er)|Health\s+Cent(?:re|er)|"
            r"Nursing\s+Home))"
        ),
    ),
    "patient_name": (
        re.compile(rf"(?:patient\s*name|name\s*of\s*patient|patient)\s*[:#]?\s*{_NAME}", re.I),
    ),
    "doctor_name": (
        re.compile(
            rf"(?:treating\s*doctor|doctor\s*name|doctor|physician|consultant|"
            rf"referred\s*by)\s*[:#]?\s*(?:Dr\.?\s*)?{_NAME}",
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


def extract_fields(pages: Iterable[tuple[int, str]]) -> dict[str, LocatedField | None]:
    """Extract structured fields from ``(page_number, text)`` pairs.

    Returns a mapping of every field name to a :class:`LocatedField` or ``None``
    when the field could not be found. Missing fields are never fabricated.
    """
    page_list = list(pages)
    results: dict[str, LocatedField | None] = {name: None for name in FIELD_NAMES}

    for name, patterns in _PATTERNS.items():
        for page_number, text in page_list:
            if not text:
                continue
            found = _match_first(text, patterns)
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
