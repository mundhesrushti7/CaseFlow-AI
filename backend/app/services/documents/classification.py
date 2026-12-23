"""Rule/keyword-based document classification.

This is an intentionally transparent, deterministic classifier. Each supported
document type declares three kinds of signals:

* **strong** - distinctive, category-defining phrases (for example
  ``room charges`` for a hospital bill, or ``cash memo`` for a pharmacy bill).
  A type can only be assigned when at least one strong signal is present.
* **weak** - generic, supporting phrases such as ``invoice`` or ``total amount``.
  They nudge the score of a type but can never establish a category on their own
  (that is what previously made a pharmacy bill look like a hospital bill).
* **negative** - phrases belonging to a competing category that argue *against*
  the type (for example ``pharmacy`` counts against a hospital bill).

No machine learning or LLM is involved (that arrives in Level 4). The output
explains *why* a decision was made so it can be audited.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.enums import DocumentType


@dataclass(frozen=True)
class _Profile:
    """Weighted signal sets describing one document type."""

    strong: dict[str, float]
    weak: dict[str, float] = field(default_factory=dict)
    negative: dict[str, float] = field(default_factory=dict)


# Weighted signals per document type. Phrase matching is a simple
# case-insensitive substring test, so multi-word entries are encouraged.
_CATEGORIES: dict[DocumentType, _Profile] = {
    DocumentType.INSURANCE_POLICY: _Profile(
        strong={
            "insurance policy": 3.0,
            "policy schedule": 2.5,
            "policyholder": 2.0,
            "policy holder": 2.0,
            "sum insured": 2.0,
            "name of insured": 2.0,
            "policy period": 2.0,
            "coverage": 2.0,
            "premium": 1.5,
            "exclusions": 1.5,
        },
        # A bare "policy number"/"policy" is only *contextual*: the diagnostic
        # report sample carries a policy number without being an insurance
        # policy, so these signals must never establish the category alone.
        weak={
            "policy number": 1.0,
            "insured": 1.0,
            "deductible": 1.0,
            "effective date": 1.0,
            "policy": 0.5,
        },
        # Laboratory/result wording argues against an insurance policy so a
        # diagnostic report that merely quotes a policy number is not pulled in.
        negative={
            "laboratory diagnostic report": 3.0,
            "diagnostic report": 3.0,
            "reference range": 2.0,
            "test results": 1.5,
            "haemoglobin": 1.5,
            "blood glucose": 1.5,
        },
    ),
    DocumentType.CLAIM_FORM: _Profile(
        strong={
            "claim form": 3.0,
            "claim number": 2.0,
            "claim submission": 2.0,
            "details of claim": 2.0,
            "date of incident": 1.5,
            "claimant": 2.0,
        },
        weak={
            "please provide the following": 1.5,
            "amount claimed": 1.5,
            "declaration": 1.0,
            "claim": 0.5,
        },
    ),
    DocumentType.HOSPITAL_BILL: _Profile(
        strong={
            "hospital tax invoice": 3.5,
            "hospital bill": 3.0,
            "hospital invoice": 3.0,
            "medical bill": 2.5,
            "room charges": 2.5,
            "bed charges": 2.0,
            "nursing charges": 2.0,
            "surgery": 2.0,
            "inpatient": 2.0,
            "attending doctor": 1.5,
            "ward": 1.5,
            "icu": 1.5,
        },
        weak={
            "bill number": 1.0,
            "amount payable": 1.0,
            "service charges": 1.0,
            "total amount": 0.5,
            "grand total": 0.5,
            "invoice": 0.5,
            "billing": 0.5,
            "receipt": 0.5,
            "gst": 0.5,
        },
        negative={
            "pharmacy": 2.5,
            "pharmacist": 2.5,
            "cash memo": 3.0,
            "chemist": 2.0,
            "dispensary": 2.0,
        },
    ),
    DocumentType.PHARMACY_BILL: _Profile(
        strong={
            "pharmacy": 3.0,
            "cash memo": 3.0,
            "pharmacist": 2.5,
            "prescription reference": 2.5,
            "chemist": 2.0,
            "dispensary": 2.0,
            "medical store": 2.0,
            "tablets": 1.5,
            "capsules": 1.5,
            "syrup": 1.5,
            "ointment": 1.5,
        },
        weak={
            "medicine": 1.0,
            "drug": 0.75,
            "invoice": 0.5,
            "bill number": 0.5,
            "total amount": 0.5,
            "gst": 0.5,
        },
        negative={
            "hospital": 3.0,
            "room charges": 2.0,
            "bed charges": 2.0,
            "admission date": 1.5,
            "discharge date": 1.5,
            "ward": 1.5,
            "icu": 1.5,
            "surgery": 1.5,
            "inpatient": 1.5,
        },
    ),
    DocumentType.MEDICAL_REPORT: _Profile(
        strong={
            "medical report": 3.0,
            "lab report": 2.5,
            "investigation report": 2.5,
            "pathology": 2.0,
            "blood test": 2.0,
            "diagnosis": 2.0,
            "test results": 2.0,
        },
        weak={
            "referring doctor": 1.5,
            "findings": 1.0,
            "clinical": 1.0,
            "patient": 0.75,
        },
        # Prescription wording argues against a report, so a document that is
        # really a prescription (which also mentions a diagnosis) is not
        # pulled back into this category.
        negative={
            "prescription": 2.5,
            "prescribed by": 2.0,
            "dosage": 1.5,
        },
    ),
    DocumentType.DIAGNOSTIC_REPORT: _Profile(
        # Distinctive signals of a laboratory diagnostic report: the header
        # wording, the "Reference Range" column and the analyte names it lists.
        strong={
            "laboratory diagnostic report": 3.5,
            "diagnostic report": 3.0,
            "reference range": 2.5,
            "test results": 2.5,
            "haemoglobin": 2.0,
            "hemoglobin": 2.0,
            "blood glucose": 2.0,
            "laboratory": 1.5,
        },
        weak={
            "report number": 1.0,
            "report date": 1.0,
            "test name": 1.0,
            "referring doctor": 1.0,
            "result": 0.75,
        },
        # Insurance and prescription wording competes with a diagnostic report.
        negative={
            "insurance policy": 2.5,
            "policy schedule": 2.0,
            "sum insured": 2.0,
            "premium": 1.5,
            "coverage": 1.5,
            "prescription": 2.0,
            "prescribed by": 2.0,
            "dosage": 1.5,
            "discharge summary": 2.0,
        },
    ),
    DocumentType.MEDICAL_PRESCRIPTION: _Profile(
        strong={
            "medical prescription": 3.5,
            "prescription date": 2.5,
            "prescribed by": 2.5,
            "prescription number": 2.5,
            "dosage": 2.0,
            "frequency": 1.5,
            "duration": 1.5,
            "rx": 1.5,
        },
        # "patient" and "medicine" are generic and can only support a
        # prescription - they must never qualify one on their own.
        weak={
            "medicine": 0.75,
            "patient": 0.5,
        },
        # Report/other wording competes with a prescription.
        negative={
            "medical report": 2.5,
            "lab report": 2.5,
            "investigation report": 2.5,
            "pathology": 2.0,
            "blood test": 2.0,
            "test results": 2.0,
            "discharge summary": 2.5,
        },
    ),
    DocumentType.IDENTITY_DOCUMENT: _Profile(
        strong={
            "national id": 2.5,
            "identity card": 2.5,
            "identity document": 2.5,
            "passport": 2.5,
            "aadhaar": 2.5,
            "date of birth": 2.0,
        },
        weak={
            "id number": 1.5,
            "driver": 1.0,
            "licence": 1.0,
            "license": 1.0,
            "photograph": 1.0,
            "gender": 0.75,
        },
    ),
    DocumentType.DISCHARGE_SUMMARY: _Profile(
        strong={
            "discharge summary": 3.5,
            "discharge date": 2.5,
            "admission date": 2.0,
            "course in hospital": 2.0,
            "diagnosis on admission": 1.5,
        },
        weak={
            "admitted": 1.5,
            "discharge": 1.5,
            "follow up": 1.0,
            "advised": 0.75,
        },
    ),
}

# Score at which a type's total is considered fully (100%) substantiated.
_FULL_SCORE = 8.0


@dataclass
class ClassificationOutcome:
    """Result of classifying a document's text."""

    document_type: str
    confidence: float
    matched_keywords: list[str] = field(default_factory=list)
    explanation: str = ""


@dataclass
class _Score:
    """Intermediate scoring for one document type."""

    strong: float
    total: float
    matched: list[str]


def _score_category(text: str, profile: _Profile) -> _Score:
    """Score ``text`` against one type's strong/weak/negative signals."""
    strong_hits = [kw for kw in profile.strong if kw in text]
    weak_hits = [kw for kw in profile.weak if kw in text]
    strong_score = sum(profile.strong[kw] for kw in strong_hits)
    weak_score = sum(profile.weak[kw] for kw in weak_hits)
    negative_score = sum(w for kw, w in profile.negative.items() if kw in text)
    total = max(0.0, strong_score + weak_score - negative_score)
    return _Score(strong=strong_score, total=total, matched=strong_hits + weak_hits)


def classify(text: str | None) -> ClassificationOutcome:
    """Classify ``text`` into a :class:`DocumentType` with an explanation.

    A type is only eligible when it has at least one *strong* (distinctive)
    signal; generic words such as ``invoice`` or ``total amount`` can never
    establish a category on their own. When no type qualifies the document is
    labelled OTHER with zero confidence rather than guessed.
    """
    haystack = (text or "").lower()

    scored = {
        doc_type: _score_category(haystack, profile)
        for doc_type, profile in _CATEGORIES.items()
    }
    eligible = {doc_type: score for doc_type, score in scored.items() if score.strong > 0}

    if not eligible:
        return ClassificationOutcome(
            document_type=DocumentType.OTHER.value,
            confidence=0.0,
            matched_keywords=[],
            explanation=(
                "No distinctive keyword signals matched a known document type; "
                "generic words alone are not enough; classified as other/unknown."
            ),
        )

    ranked = sorted(eligible.items(), key=lambda item: item[1].total, reverse=True)
    best_type, best = ranked[0]
    second_total = ranked[1][1].total if len(ranked) > 1 else 0.0

    # Confidence blends absolute signal strength with how clearly the winning
    # type dominates the runner-up; a close call yields a lower confidence.
    strength = min(1.0, best.total / _FULL_SCORE)
    dominance = best.total / (best.total + second_total) if second_total else 1.0
    confidence = round(strength * (0.5 + 0.5 * dominance), 2)

    explanation = (
        f"Matched {len(best.matched)} keyword signal(s) for "
        f"'{best_type.value}'; strongest signals: {', '.join(best.matched)}."
    )
    return ClassificationOutcome(
        document_type=best_type.value,
        confidence=confidence,
        matched_keywords=best.matched,
        explanation=explanation,
    )
