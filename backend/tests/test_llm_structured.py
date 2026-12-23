"""Tests for the structured-output parsing/validation layer (Part 3).

Uses two different Pydantic response schemas and never touches a provider.
"""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel, Field

from app.services.llm.exceptions import LLMStructuredOutputError
from app.services.llm.structured import parse_structured, schema_instruction


class PersonInfo(BaseModel):
    """Schema 1: simple scalar fields with a range constraint."""

    name: str
    age: int = Field(ge=0, le=120)


class InvoiceRecord(BaseModel):
    """Schema 2: multiple fields with defaults and nested-free types."""

    invoice_number: str
    total: float
    currency: str = "USD"


def test_parse_valid_person():
    parsed = parse_structured('{"name": "Ada", "age": 36}', PersonInfo)
    assert isinstance(parsed, PersonInfo)
    assert parsed.name == "Ada"
    assert parsed.age == 36


def test_parse_valid_invoice_with_default():
    parsed = parse_structured(
        '{"invoice_number": "INV-1", "total": 99.5}', InvoiceRecord
    )
    assert parsed.currency == "USD"
    assert parsed.total == 99.5


def test_parse_extracts_json_from_code_fence():
    text = '```json\n{"name": "Ada", "age": 36}\n```'
    parsed = parse_structured(text, PersonInfo)
    assert parsed.age == 36


def test_parse_extracts_json_from_surrounding_prose():
    text = 'Sure! Here is the result: {"name": "Ada", "age": 36} — done.'
    parsed = parse_structured(text, PersonInfo)
    assert parsed.name == "Ada"


def test_empty_response_is_rejected():
    with pytest.raises(LLMStructuredOutputError):
        parse_structured("   ", PersonInfo)


def test_malformed_json_is_rejected():
    with pytest.raises(LLMStructuredOutputError):
        parse_structured("{not valid json", PersonInfo)


def test_non_object_json_is_rejected():
    with pytest.raises(LLMStructuredOutputError):
        parse_structured("[1, 2, 3]", PersonInfo)


def test_missing_required_field_is_rejected():
    with pytest.raises(LLMStructuredOutputError):
        parse_structured('{"name": "Ada"}', PersonInfo)


def test_incorrect_field_type_is_rejected():
    with pytest.raises(LLMStructuredOutputError):
        parse_structured('{"name": "Ada", "age": "not-a-number"}', PersonInfo)


def test_out_of_range_value_is_rejected():
    with pytest.raises(LLMStructuredOutputError):
        parse_structured('{"name": "Ada", "age": 500}', PersonInfo)


def test_truncated_json_is_rejected():
    # A response cut off by the token limit is invalid JSON.
    truncated = '{"invoice_number": "INV-1", "total": 99'
    with pytest.raises(LLMStructuredOutputError):
        parse_structured(truncated, InvoiceRecord)


def test_schema_instruction_mentions_json_and_schema():
    instruction = schema_instruction(PersonInfo)
    assert "JSON" in instruction
    # The schema properties are described for the model.
    assert "name" in instruction and "age" in instruction


def test_error_message_does_not_echo_values():
    """Validation errors must not leak the (possibly sensitive) model values."""
    with pytest.raises(LLMStructuredOutputError) as info:
        parse_structured(
            json.dumps({"name": "SECRET_NAME", "age": "x"}), PersonInfo
        )
    assert "SECRET_NAME" not in info.value.detail
