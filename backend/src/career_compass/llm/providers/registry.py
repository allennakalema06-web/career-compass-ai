"""Provider registry for the provider-independent AI service.

Platform owners register concrete :class:`~career_compass.llm.providers.base.AIProvider`
subclasses here.  The service layer looks providers up by name; end users never
choose or configure a provider.
"""

from __future__ import annotations

from career_compass.llm.providers.base import AIProvider
from career_compass.llm.providers.openai import OpenAIProvider

_REGISTRY: dict[str, type[AIProvider]] = {
    OpenAIProvider.name: OpenAIProvider,
}


def register_provider(provider: type[AIProvider]) -> None:
    """Register a provider adapter class (platform configuration only)."""
    _REGISTRY[provider.name] = provider


def get_provider_class(name: str) -> type[AIProvider] | None:
    """Return the registered provider class for ``name``, or None."""
    return _REGISTRY.get(name)


def list_providers() -> list[str]:
    """Return the registered provider names."""
    return sorted(_REGISTRY.keys())
