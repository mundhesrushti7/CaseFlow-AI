"""Provider selection and configuration validation for the LLM layer.

The factory is the single place that maps configuration to a concrete
:class:`~app.services.llm.base.LLMProvider` adapter. Everything else in the
application talks to the ``LLMProvider`` interface, never to a provider SDK.

Configuration is validated lazily (when a provider is actually requested) so an
unconfigured, optional provider can never make the wider FastAPI app unusable.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import settings
from app.services.llm.base import LLMProvider
from app.services.llm.exceptions import LLMConfigurationError, LLMDisabledError
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.openai_provider import OpenAIProvider
from app.services.llm.schemas import ProviderStatus

logger = logging.getLogger(__name__)

SUPPORTED_PROVIDERS: tuple[str, ...] = ("openai", "gemini")


def create_provider(name: str, *, client: Any | None = None) -> LLMProvider:
    """Instantiate the adapter for ``name`` (without checking credentials)."""
    key = name.strip().lower()
    api_key = settings.api_key_for(key)
    model = settings.model_for(key)
    timeout = settings.LLM_REQUEST_TIMEOUT_SECONDS
    if key == "openai":
        return OpenAIProvider(api_key=api_key, model=model, timeout=timeout, client=client)
    if key == "gemini":
        return GeminiProvider(api_key=api_key, model=model, timeout=timeout, client=client)
    raise LLMConfigurationError(
        f"Unsupported LLM provider {name!r}. Supported providers: "
        f"{', '.join(SUPPORTED_PROVIDERS)}."
    )


def get_provider(name: str | None = None, *, client: Any | None = None) -> LLMProvider:
    """Return a configured provider adapter, or raise a clear config error."""
    resolved = (name or settings.llm_provider).strip().lower()
    provider = create_provider(resolved, client=client)
    if not provider.is_configured():
        raise LLMConfigurationError(
            f"LLM provider {resolved!r} is not configured (missing API key). "
            f"Set the corresponding API key environment variable."
        )
    return provider


def get_primary_provider(*, client: Any | None = None) -> LLMProvider:
    """Return the active provider, honouring the ``LLM_ENABLED`` master switch."""
    if not settings.LLM_ENABLED:
        raise LLMDisabledError(
            "LLM features are disabled. Set LLM_ENABLED=true to enable them."
        )
    return get_provider(settings.llm_provider, client=client)


def get_fallback_provider(*, client: Any | None = None) -> LLMProvider | None:
    """Return the fallback provider when an explicit fallback policy allows it.

    Returns ``None`` unless ``LLM_ALLOW_FALLBACK`` is set, a fallback provider is
    named, it differs from the primary, and it is actually configured.
    """
    if not settings.LLM_ENABLED or not settings.LLM_ALLOW_FALLBACK:
        return None
    name = settings.llm_fallback_provider
    if not name or name == settings.llm_provider:
        return None
    try:
        provider = create_provider(name, client=client)
    except LLMConfigurationError:
        logger.warning("Configured fallback provider %r is invalid.", name)
        return None
    return provider if provider.is_configured() else None


def provider_statuses() -> list[ProviderStatus]:
    """Return a non-sensitive status summary for every supported provider."""
    primary = settings.llm_provider
    fallback = settings.llm_fallback_provider if settings.LLM_ALLOW_FALLBACK else None
    statuses: list[ProviderStatus] = []
    for name in SUPPORTED_PROVIDERS:
        try:
            provider = create_provider(name)
            configured = provider.is_configured()
        except LLMConfigurationError:
            configured = False
        statuses.append(
            ProviderStatus(
                provider=name,
                model=settings.model_for(name),
                configured=configured,
                supports_structured_output=configured,
                is_active=name == primary,
                is_fallback=name == fallback,
            )
        )
    return statuses


def validate_configuration(*, raise_on_error: bool = False) -> list[str]:
    """Validate LLM configuration and return a list of human-readable problems.

    By default problems are logged as warnings and never raised, so an
    unconfigured optional provider cannot stop the application from starting.
    When ``raise_on_error`` is set (used by tests / explicit validation), the
    first problem is raised as an :class:`LLMConfigurationError`.
    """
    problems: list[str] = []
    if not settings.LLM_ENABLED:
        return problems

    provider = settings.llm_provider
    if provider not in SUPPORTED_PROVIDERS:
        problems.append(
            f"LLM_PROVIDER={provider!r} is not supported "
            f"(expected one of {', '.join(SUPPORTED_PROVIDERS)})."
        )
    elif not settings.api_key_for(provider):
        problems.append(
            f"LLM_PROVIDER={provider!r} is selected but its API key is not set."
        )

    fallback = settings.llm_fallback_provider
    if settings.LLM_ALLOW_FALLBACK and fallback:
        if fallback not in SUPPORTED_PROVIDERS:
            problems.append(f"LLM_FALLBACK_PROVIDER={fallback!r} is not supported.")
        elif not settings.api_key_for(fallback):
            problems.append(
                f"LLM_FALLBACK_PROVIDER={fallback!r} is enabled but its API key is not set."
            )

    for problem in problems:
        if raise_on_error:
            raise LLMConfigurationError(problem)
        logger.warning("LLM configuration: %s", problem)
    return problems


__all__ = [
    "SUPPORTED_PROVIDERS",
    "create_provider",
    "get_fallback_provider",
    "get_primary_provider",
    "get_provider",
    "provider_statuses",
    "validate_configuration",
]
