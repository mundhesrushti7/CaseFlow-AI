"""Structured-output parsing and validation (Pydantic v2).

LLM output is never trusted as application data. This module extracts a JSON
object from a raw response and validates it against a requested Pydantic schema,
rejecting malformed JSON, missing required fields, wrong types and out-of-range
values. Invalid output raises :class:`LLMStructuredOutputError`; callers add a
bounded retry loop (see ``service.py``) rather than looping forever here.

No field is ever silently replaced with a guessed value.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, ValidationError

from app.services.llm.base import ResponseSchema
from app.services.llm.exceptions import LLMStructuredOutputError

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(?P<body>.*?)```", re.DOTALL)


def _extract_candidate(text: str) -> str:
    """Best-effort extraction of the JSON object from a raw model response."""
    stripped = (text or "").strip()
    if not stripped:
        raise LLMStructuredOutputError("The model returned an empty response.")

    fence = _JSON_FENCE_RE.search(stripped)
    if fence:
        stripped = fence.group("body").strip()

    # Trim any prose around the outermost JSON object.
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end != -1 and end > start:
        return stripped[start : end + 1]
    return stripped


def parse_structured(text: str, schema: ResponseSchema) -> BaseModel:
    """Parse and validate ``text`` against ``schema``.

    Raises :class:`LLMStructuredOutputError` for empty output, invalid JSON,
    non-object JSON, or schema validation failures.
    """
    candidate = _extract_candidate(text)
    try:
        data = json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LLMStructuredOutputError(
            "The model response was not valid JSON."
        ) from exc

    if not isinstance(data, dict):
        raise LLMStructuredOutputError(
            "The model response was not a JSON object."
        )

    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        # Summarise (never echo model values, which may be sensitive/large).
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
            for err in exc.errors()[:5]
        )
        raise LLMStructuredOutputError(
            f"The model response did not match the expected schema ({problems})."
        ) from exc


def schema_instruction(schema: ResponseSchema) -> str:
    """Return an instruction describing the required JSON schema.

    The literal word "JSON" is included so OpenAI's ``json_object`` mode accepts
    the request.
    """
    schema_json = json.dumps(schema.model_json_schema(), indent=2)
    return (
        "Respond with a SINGLE valid JSON object that conforms to the following "
        "JSON schema. Return only the JSON object - no markdown fences, no prose. "
        "If a value is not present in the provided content, use null or the "
        "schema's explicit \"unknown\"/\"missing\" representation instead of "
        "guessing.\n"
        f"{schema_json}"
    )


__all__ = ["parse_structured", "schema_instruction"]
