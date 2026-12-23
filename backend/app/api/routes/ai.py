"""Guarded internal AI endpoints (Level 4).

Only a read-only status endpoint is exposed. It spends no tokens and reveals no
credentials - just whether the optional LLM layer is enabled and which
provider/model is active. There is deliberately **no** endpoint that lets a
caller consume arbitrary LLM tokens.
"""

from fastapi import APIRouter

from app.services.llm import LLMService, LLMStatusResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=LLMStatusResponse, summary="LLM layer status")
async def llm_status() -> LLMStatusResponse:
    """Report LLM availability. Never exposes API keys or prompts."""
    return LLMService.describe_status()
