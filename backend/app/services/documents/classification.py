"""Rule/keyword-based document classification.

This is an intentionally transparent, deterministic classifier: each supported
document type has a weighted set of keyword signals, and the type whose signals
fire most strongly wins. No machine learning or LLM is involved (that arrives in
Level 4). The output explains *why* a decision was made so it can be audited.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.enums import DocumentType

# Weighted keyword signals per document type. Phrase matching is a simple
# case-insensitive substring test, so multi-word entries are encouraged.
_KEYWORDS: dict[DocumentType, dict[str, float]] = {
    DocumentType.INSURANCE_POLICY: {
        "insurance policy": 3.0,
        "policy schedule": 2.5,
        "policy number": 2.0,
        "policyholder": 2.0,
        "policy holder": 2.0,
        "sum insured": 2.0,
        "coverage": 1.5,
        "premium": 1.5,
        "insured": 1.5,
        "deductible": 1.0,
        "effective date": 1.0,
        "policy": 0.75,
    },
    DocumentType.CLAIM_FORM: {
        "claim form": 3.0,
        "claim number": 2.0,
        "claim submission": 2.0,
        "details of claim": 2.0,
        "date of incident": 1.5,
        "claimant": 2.0,
        "declaration": 1.0,
        "please provide the following": 1.5,
        "claim": 0.75,
        "amount claimed": 1.5,
    },
    DocumentType.HOSPITAL_BILL: {
        "hospital bill": 3.0,
        "bill number": 2.0,
        "amount payable": 1.5,
        "total amount": 1.5,
        "grand total": 1.5,
        "room charges": 2.0,
        "service charges": 1.5,
        "invoice": 1.5,
        "billing": 1.5,
        "receipt": 1.0,
        "gst": 0.75,
    },
    DocumentType.MEDICAL_REPORT: {
        "medical report": 3.0,
        "lab report": 2.5,
        "investigation report": 2.5,
        "diagnosis": 2.0,
        "test results": 2.0,
        "pathology": 2.0,
        "blood test": 2.0,
        "findings": 1.5,
        "referring doctor": 1.5,
        "clinical": 1.0,
        "patient": 0.75,
    },
    DocumentType.IDENTITY_DOCUMENT: {
        "national id": 2.5,
        "identity card": 2.5,
        "identity document": 2.5,
        "passport": 2.5,
        "aadhaar": 2.5,
        "date of birth": 2.0,
        "id number": 2.0,
        "driver": 1.5,
        "licence": 1.5,
        "license": 1.5,
        "photograph": 1.0,
        "gender": 0.75,
    },
    DocumentType.DISCHARGE_SUMMARY: {
        "discharge summary": 3.5,
        "discharge date": 2.5,
        "admission date": 2.0,
        "course in hospital": 2.0,
        "admitted": 1.5,
        "diagnosis on admission": 1.5,
        "discharge": 1.5,
        "follow up": 1.0,
        "advised": 0.75,
    },
}

# Score at which a type is considered fully (100%) substantiated.
_FULL_SCORE = 6.0
# Minimum score required to assign a specific type; below this the document is
# labelled OTHER rather than guessing.
_MIN_SCORE = 2.0


@dataclass
class ClassificationOutcome:
    """Result of classifying a document's text."""

    document_type: str
    confidence: float
    matched_keywords: list[str] = field(default_factory=list)
    explanation: str = ""


def _score_type(text: str, keywords: dict[str, float]) -> tuple[float, list[str]]:
    """Return the weighted score and matched keywords for one type."""
    score = 0.0
    matched: list[str] = []
    for keyword, weight in keywords.items():
        if keyword in text:
            score += weight
            matched.append(keyword)
    return score, matched


def classify(text: str | None) -> ClassificationOutcome:
    """Classify ``text`` into a :class:`DocumentType` with an explanation.

    Returns :attr:`DocumentType.OTHER` with low confidence when no type has a
    strong enough signal (for example an empty or unrelated document).
    """
    haystack = (text or "").lower()

    scores: dict[DocumentType, tuple[float, list[str]]] = {
        doc_type: _score_type(haystack, keywords)
        for doc_type, keywords in _KEYWORDS.items()
    }
    ranked = sorted(scores.items(), key=lambda item: item[1][0], reverse=True)
    best_type, (best_score, best_keywords) = ranked[0]
    second_score = ranked[1][1][0] if len(ranked) > 1 else 0.0

    if best_score < _MIN_SCORE:
        return ClassificationOutcome(
            document_type=DocumentType.OTHER.value,
            confidence=0.0,
            matched_keywords=[],
            explanation=(
                "No strong keyword signals matched a known document type; "
                "classified as other/unknown."
            ),
        )

    # Confidence blends absolute signal strength with how clearly the winning
    # type dominates the runner-up (0.5 - 1.0 when a runner-up exists).
    strength = min(1.0, best_score / _FULL_SCORE)
    dominance = best_score / (best_score + second_score) if second_score else 1.0
    confidence = round(strength * (0.5 + 0.5 * dominance), 2)

    explanation = (
        f"Matched {len(best_keywords)} keyword signal(s) for "
        f"'{best_type.value}'; strongest signals: {', '.join(best_keywords)}."
    )
    return ClassificationOutcome(
        document_type=best_type.value,
        confidence=confidence,
        matched_keywords=best_keywords,
        explanation=explanation,
    )
