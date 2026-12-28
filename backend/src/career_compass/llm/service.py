"""Provider-independent AI service.

Platform-owned AI provider selection.  End users never choose a provider or
supply credentials.  The active provider is selected by
``settings.provider_name`` (default ``openai``) and resolved through the
provider registry.  Provider credentials are never logged, returned to
callers, or exposed to the frontend.
"""

from __future__ import annotations

import json
import logging
from typing import TypeVar

from pydantic import BaseModel

from career_compass.config import settings
from career_compass.llm.providers.base import AIProvider, AIProviderError
from career_compass.llm.providers.registry import get_provider_class

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger(__name__)


_JSON_SYSTEM_SUFFIX = (
    "\n\nReturn ONLY a valid JSON object matching the requested schema. "
    "Do not include markdown fences, explanations, or any text outside the JSON object."
)


class AIService:
    """Provider-independent AI service.

    Use :meth:`generate` for text completions and :meth:`generate_structured`
    for schema-validated completions (used for routing).  The provider and its
    credentials are resolved from platform configuration; callers only supply
    messages and optional sampling overrides.
    """

    def __init__(self) -> None:
        self._provider: AIProvider | None = None
        self._provider_name: str | None = None
        self._resolve_provider()

    def _resolve_provider(self) -> None:
        name = settings.provider_name or "openai"
        if name == self._provider_name and self._provider is not None:
            return
        provider_cls = get_provider_class(name)
        if provider_cls is None:
            raise AIProviderError(
                f"AI provider {name!r} is not configured. Register a provider adapter "
                "or set PROVIDER_NAME to a known provider (openai, anthropic, gemini)."
            )
        self._provider = provider_cls()
        self._provider_name = name

    @property
    def provider_name(self) -> str:
        """Return the active provider name (safe to log)."""
        return self._provider_name or settings.provider_name or "openai"

    def is_configured(self) -> bool:
        """Return True if the active provider has credentials configured."""
        return self._provider is not None and self._provider.is_configured()

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> str:
        """Generate a text completion through the active provider.

        Raises :class:`AIProviderError` on provider failure; the message is
        safe to surface to users and contains no credentials.
        """
        if not self.is_configured():
            raise AIProviderError(
                f"AI provider {self.provider_name} is not configured."
            )
        assert self._provider is not None
        resolved_model = model or settings.provider_model or settings.default_model
        return await self._provider.generate(
            messages,
            model=resolved_model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )

    async def generate_structured(
        self,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> T:
        """Generate a structured (Pydantic-model) completion through the provider.

        Appends a JSON-only instruction to the messages so any provider adapter
        can produce structured output from plain text generation.  Parses and
        validates the result against ``schema``.  Raises
        :class:`AIProviderError` on parse or validation failure.
        """
        json_messages = list(messages)
        json_messages.append(
            {
                "role": "system",
                "content": _JSON_SYSTEM_SUFFIX
                + "\nSchema fields: " + ", ".join(schema.model_fields.keys()),
            }
        )
        text = await self.generate(
            json_messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    data = json.loads(text[start : end + 1])
                except json.JSONDecodeError:
                    raise AIProviderError(
                        "The AI provider did not return valid structured output."
                    )
            else:
                raise AIProviderError(
                    "The AI provider did not return valid structured output."
                )
        try:
            return schema.model_validate(data)
        except Exception as exc:
            raise AIProviderError(
                "The AI provider returned output that did not match the expected schema."
            ) from exc


# Module-level singleton used by the agent graph.
ai_service = AIService()


def get_ai_service() -> AIService:
    """Return the module-level AI service (re-resolves provider if config changed)."""
    ai_service._resolve_provider()
    return ai_service
