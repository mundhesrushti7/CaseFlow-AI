"""Tests for the provider adapters and the provider factory.

All provider calls are mocked: the suite never needs real API keys or internet.
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
)

from app.core.config import settings
from app.services.llm.base import LLMRequest
from app.services.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMDisabledError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.services.llm.factory import (
    create_provider,
    get_primary_provider,
    get_provider,
    validate_configuration,
)
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.openai_provider import OpenAIProvider
from app.services.llm.schemas import ChatMessage, MessageRole


def _request(**overrides) -> LLMRequest:
    defaults = dict(
        messages=[ChatMessage(role=MessageRole.USER, content="Hello")],
        system="You are helpful.",
        temperature=0.0,
        max_output_tokens=64,
        json_mode=False,
    )
    defaults.update(overrides)
    return LLMRequest(**defaults)


# ---------------------------------------------------------------------------
# OpenAI adapter
# ---------------------------------------------------------------------------


class _FakeOpenAI:
    """A minimal stand-in for ``openai.AsyncOpenAI``."""

    def __init__(self, *, result=None, error: Exception | None = None) -> None:
        self._result = result
        self._error = error
        self.calls: list[dict] = []

        outer = self

        class _Completions:
            async def create(self, **kwargs):
                outer.calls.append(kwargs)
                if outer._error is not None:
                    raise outer._error
                return outer._result

        self.chat = SimpleNamespace(completions=_Completions())


def _completion(content="Hi", finish_reason="stop", prompt=10, completion=5, total=15):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason=finish_reason,
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=prompt, completion_tokens=completion, total_tokens=total
        ),
    )


def _openai_error(cls, code: int, *, headers: dict | None = None):
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx.Response(code, request=request, headers=headers or {})
    return cls("boom", response=response, body=None)


def _openai_provider(**overrides) -> OpenAIProvider:
    params = dict(api_key="test-key", model="gpt-4o-mini", timeout=5.0)
    params.update(overrides)
    return OpenAIProvider(**params)


async def test_openai_is_configured():
    assert _openai_provider().is_configured() is True
    assert _openai_provider(api_key="").is_configured() is False
    assert _openai_provider(api_key=None).is_configured() is False


async def test_openai_generate_success_and_payload():
    client = _FakeOpenAI(result=_completion(content="Hello there"))
    provider = _openai_provider(client=client)

    result = await provider.generate(_request())

    assert result.text == "Hello there"
    assert result.provider == "openai"
    assert result.model == "gpt-4o-mini"
    assert result.usage.input_tokens == 10
    assert result.usage.output_tokens == 5
    assert result.usage.total_tokens == 15
    assert result.finish_reason == "stop"

    payload = client.calls[0]
    assert payload["model"] == "gpt-4o-mini"
    assert payload["temperature"] == 0.0
    assert payload["max_tokens"] == 64
    assert payload["messages"][0] == {"role": "system", "content": "You are helpful."}
    assert payload["messages"][1] == {"role": "user", "content": "Hello"}
    assert "response_format" not in payload


async def test_openai_json_mode_sets_response_format():
    client = _FakeOpenAI(result=_completion(content="{}"))
    provider = _openai_provider(client=client)

    await provider.generate(_request(json_mode=True))

    assert client.calls[0]["response_format"] == {"type": "json_object"}


async def test_openai_generate_without_key_raises_auth_error():
    provider = _openai_provider(api_key=None)
    with pytest.raises(LLMAuthenticationError):
        await provider.generate(_request())


async def test_openai_translates_rate_limit_with_retry_after():
    client = _FakeOpenAI(error=_openai_error(RateLimitError, 429, headers={"retry-after": "2.5"}))
    provider = _openai_provider(client=client)

    with pytest.raises(LLMRateLimitError) as info:
        await provider.generate(_request())
    assert info.value.retry_after == 2.5
    assert info.value.retryable is True


async def test_openai_translates_authentication_error():
    client = _FakeOpenAI(error=_openai_error(AuthenticationError, 401))
    provider = _openai_provider(client=client)

    with pytest.raises(LLMAuthenticationError) as info:
        await provider.generate(_request())
    assert info.value.retryable is False


async def test_openai_translates_timeout():
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    client = _FakeOpenAI(error=APITimeoutError(request=request))
    provider = _openai_provider(client=client)

    with pytest.raises(LLMTimeoutError):
        await provider.generate(_request())


async def test_openai_translates_connection_error():
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    client = _FakeOpenAI(error=APIConnectionError(request=request))
    provider = _openai_provider(client=client)

    with pytest.raises(LLMProviderError) as info:
        await provider.generate(_request())
    assert info.value.retryable is True


async def test_openai_translates_bad_request_as_non_retryable():
    client = _FakeOpenAI(error=_openai_error(BadRequestError, 400))
    provider = _openai_provider(client=client)

    with pytest.raises(LLMProviderError) as info:
        await provider.generate(_request())
    assert info.value.retryable is False


async def test_openai_translates_server_error_as_retryable():
    client = _FakeOpenAI(error=_openai_error(APIStatusError, 503))
    provider = _openai_provider(client=client)

    with pytest.raises(LLMProviderError) as info:
        await provider.generate(_request())
    assert info.value.retryable is True


# ---------------------------------------------------------------------------
# Gemini adapter
# ---------------------------------------------------------------------------


class _FakeGemini:
    """A minimal stand-in for the ``google-genai`` async client."""

    def __init__(self, *, result=None, error: Exception | None = None) -> None:
        self._result = result
        self._error = error
        self.calls: list[dict] = []

        outer = self

        class _Models:
            async def generate_content(self, **kwargs):
                outer.calls.append(kwargs)
                if outer._error is not None:
                    raise outer._error
                return outer._result

        self.aio = SimpleNamespace(models=_Models())


def _gemini_response(
    text="Hi", finish_reason="STOP", prompt=12, candidates=6, total=18
):
    reason = SimpleNamespace(name=finish_reason)
    return SimpleNamespace(
        text=text,
        candidates=[SimpleNamespace(finish_reason=reason)],
        usage_metadata=SimpleNamespace(
            prompt_token_count=prompt,
            candidates_token_count=candidates,
            total_token_count=total,
        ),
    )


def _gemini_provider(**overrides) -> GeminiProvider:
    params = dict(api_key="test-key", model="gemini-2.0-flash", timeout=5.0)
    params.update(overrides)
    return GeminiProvider(**params)


async def test_gemini_is_configured():
    assert _gemini_provider().is_configured() is True
    assert _gemini_provider(api_key=None).is_configured() is False


async def test_gemini_generate_success_and_config():
    client = _FakeGemini(result=_gemini_response(text="Hi there"))
    provider = _gemini_provider(client=client)

    result = await provider.generate(_request(json_mode=True))

    assert result.text == "Hi there"
    assert result.provider == "gemini"
    assert result.usage.input_tokens == 12
    assert result.usage.output_tokens == 6
    assert result.usage.total_tokens == 18
    assert result.finish_reason == "STOP"

    call = client.calls[0]
    assert call["model"] == "gemini-2.0-flash"
    assert call["contents"] == ["Hello"]
    # The config object carries the system instruction and JSON mime type.
    assert call["config"].system_instruction == "You are helpful."
    assert call["config"].response_mime_type == "application/json"


async def test_gemini_generate_without_key_raises_auth_error():
    provider = _gemini_provider(api_key=None)
    with pytest.raises(LLMAuthenticationError):
        await provider.generate(_request())


async def test_gemini_translates_auth_error():
    from google.genai import errors

    client = _FakeGemini(error=errors.ClientError(401, {"error": "unauthorized"}))
    provider = _gemini_provider(client=client)

    with pytest.raises(LLMAuthenticationError):
        await provider.generate(_request())


async def test_gemini_translates_rate_limit():
    from google.genai import errors

    client = _FakeGemini(error=errors.ClientError(429, {"error": "quota"}))
    provider = _gemini_provider(client=client)

    with pytest.raises(LLMRateLimitError):
        await provider.generate(_request())


async def test_gemini_translates_server_error():
    from google.genai import errors

    client = _FakeGemini(error=errors.ServerError(503, {"error": "unavailable"}))
    provider = _gemini_provider(client=client)

    with pytest.raises(LLMProviderError) as info:
        await provider.generate(_request())
    assert info.value.retryable is True


async def test_gemini_translates_timeout():
    client = _FakeGemini(error=httpx.TimeoutException("timed out"))
    provider = _gemini_provider(client=client)

    with pytest.raises(LLMTimeoutError):
        await provider.generate(_request())


# ---------------------------------------------------------------------------
# Factory / configuration
# ---------------------------------------------------------------------------


def test_create_provider_returns_adapters():
    assert isinstance(create_provider("openai"), OpenAIProvider)
    assert isinstance(create_provider("gemini"), GeminiProvider)


def test_create_provider_rejects_unknown_provider():
    with pytest.raises(LLMConfigurationError):
        create_provider("does-not-exist")


def test_get_provider_missing_key_raises(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    with pytest.raises(LLMConfigurationError):
        get_provider("openai")


def test_get_primary_provider_disabled_raises(monkeypatch):
    monkeypatch.setattr(settings, "LLM_ENABLED", False)
    with pytest.raises(LLMDisabledError):
        get_primary_provider()


def test_get_primary_provider_configured(monkeypatch):
    monkeypatch.setattr(settings, "LLM_ENABLED", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")
    provider = get_primary_provider()
    assert provider.name == "openai"
    assert provider.is_configured() is True


def test_validate_configuration_reports_problems(monkeypatch):
    monkeypatch.setattr(settings, "LLM_ENABLED", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    problems = validate_configuration()
    assert problems


def test_validate_configuration_disabled_is_clean(monkeypatch):
    monkeypatch.setattr(settings, "LLM_ENABLED", False)
    assert validate_configuration() == []
