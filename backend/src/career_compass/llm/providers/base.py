"""Abstract base provider for the provider-independent AI service.

Platform owners register concrete providers (OpenAI, Azure OpenAI, any
OpenAI-compatible endpoint, etc.) in :mod:`career_compass.llm.providers.registry`.
The service layer selects the active adapter by name; end users never choose or
configure a provider, and provider credentials are never returned to callers,
logged, or sent to the frontend.
"""

from __future__ import annotations


class AIProvider:
    """Interface for an AI provider adapter.

    Implementations must not log or return API keys, base URLs with embedded
    credentials, or any other secret material.  The ``generate`` method is
    responsible for translating the platform's model invocation into a
    provider-specific call and returning a plain text completion.
    """

    name: str = "base"

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> str:
        """Return a text completion for the given messages.

        Raises :class:`AIProviderError` on any provider failure so the service
        layer can report it without leaking provider internals.
        """
        raise NotImplementedError

    def model_id(self, requested: str | None) -> str:
        """Resolve the effective model id for this provider."""
        return requested or "default"

    def is_configured(self) -> bool:
        """Return True if this provider has the credentials it needs."""
        return True


class AIProviderError(Exception):
    """Raised by a provider adapter when generation fails.

    The message must not contain credentials or provider-internal details that
    could be useful to an attacker.
    """
