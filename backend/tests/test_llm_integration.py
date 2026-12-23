"""Optional live integration tests for the LLM layer.

These are SKIPPED by default. They only run when the developer explicitly opts
in AND a provider API key is configured:

    # PowerShell
    $env:LLM_RUN_INTEGRATION = "1"
    $env:LLM_PROVIDER = "openai"          # or "gemini"
    $env:OPENAI_API_KEY = "sk-..."        # or GEMINI_API_KEY
    .\\.venv\\Scripts\\python.exe -m pytest tests/test_llm_integration.py -q

The normal test suite never makes real provider calls and never needs internet.
"""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel

from app.core.config import settings
from app.services.llm.factory import get_provider
from app.services.llm.service import LLMService

pytestmark = [
    pytest.mark.skipif(
        os.getenv("LLM_RUN_INTEGRATION") != "1",
        reason="Set LLM_RUN_INTEGRATION=1 to run live LLM integration tests.",
    ),
    pytest.mark.skipif(
        not settings.api_key_for(settings.llm_provider),
        reason="No API key configured for the selected LLM provider.",
    ),
]


class ShortAnswer(BaseModel):
    answer: str


async def test_live_text_generation():
    service = LLMService(provider=get_provider(settings.llm_provider))
    result = await service.generate_text(
        "Reply with exactly: pong", max_output_tokens=16
    )
    assert result.text.strip()
    assert result.provider == settings.llm_provider


async def test_live_structured_generation():
    service = LLMService(provider=get_provider(settings.llm_provider))
    result = await service.generate_structured(
        'Return a JSON object with a single field "answer" set to "ok".',
        ShortAnswer,
        max_output_tokens=64,
    )
    assert isinstance(result.structured, ShortAnswer)
    assert result.structured.answer
