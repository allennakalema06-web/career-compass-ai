"""Provider registry for the provider-independent AI service.

Platform owners register concrete :class:`~career_compass.llm.providers.base.AIProvider`
subclasses here.  The service layer looks providers up by name; end users never
choose or configure a provider.

Registering a provider does *not* silently fall back to another provider when a
name is unknown: :func:`get_provider_class` returns ``None`` for unknown names
and the service layer raises an explicit configuration error instead.
"""

from __future__ import annotations

from career_compass.llm.providers.anthropic import AnthropicProvider
from career_compass.llm.providers.base import AIProvider
from career_compass.llm.providers.gemini import GeminiProvider
from career_compass.llm.providers.openai import OpenAIProvider

_REGISTRY: dict[str, type[AIProvider]] = {
    OpenAIProvider.name: OpenAIProvider,
    AnthropicProvider.name: AnthropicProvider,
    GeminiProvider.name: GeminiProvider,
}


def register_provider(provider: type[AIProvider]) -> None:
    """Register a provider adapter class (platform configuration only)."""
    _REGISTRY[provider.name] = provider


def get_provider_class(name: str) -> type[AIProvider] | None:
    """Return the registered provider class for ``name``, or None.

    Returns ``None`` for unknown names so callers can distinguish "not
    registered" from "registered but misconfigured".  The service layer is
    responsible for turning an unknown name into an explicit error rather than
    falling back to a default provider.
    """
    return _REGISTRY.get(name)


def list_providers() -> list[str]:
    """Return the registered provider names."""
    return sorted(_REGISTRY.keys())
