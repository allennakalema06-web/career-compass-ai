"""Anthropic provider adapter for the provider-independent AI service.

Reads ``ANTHROPIC_API_KEY`` from the platform configuration (never from end-user
input).  The official ``anthropic`` SDK is imported lazily so this module can be
imported in environments that do not have it installed; instantiating the
provider raises a clear :class:`AIProviderError` when the SDK is missing.

API keys are never logged or returned to callers.
"""

from __future__ import annotations

from typing import Any

from career_compass.config import settings
from career_compass.llm.providers.base import AIProvider, AIProviderError


class AnthropicProvider(AIProvider):
    name = "anthropic"

    def __init__(self) -> None:
        self._api_key = settings.anthropic_api_key or ""
        self._client: Any = None
        self._sdk_error: str | None = None
        try:  # pragma: no cover - exercised only when the SDK is installed
            import anthropic  # noqa: F401
        except ImportError as exc:  # pragma: no cover - exercised offline
            self._sdk_error = str(exc)

    def is_configured(self) -> bool:
        key = self._api_key or ""
        return bool(key) and not key.startswith("your_") and len(key) > 10 and self._sdk_error is None

    def model_id(self, requested: str | None) -> str:
        if requested:
            return requested
        if settings.provider_model:
            return settings.provider_model
        return "claude-3-haiku-20240307"

    def _require_client(self) -> Any:
        if self._sdk_error is not None:
            raise AIProviderError(
                "Anthropic provider is not available: the 'anthropic' Python SDK "
                "is not installed. Install it (e.g. 'pip install anthropic') or "
                "configure a different provider."
            )
        if self._client is None:
            try:  # pragma: no cover - exercised only when the SDK is installed
                import anthropic

                self._client = anthropic.Anthropic(api_key=self._api_key or None)
            except ImportError as exc:  # pragma: no cover - exercised offline
                raise AIProviderError(
                    "Anthropic provider is not available: the 'anthropic' Python SDK "
                    "could not be imported."
                ) from exc
        return self._client

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> str:
        if not self.is_configured():
            if self._sdk_error is not None:
                raise AIProviderError(
                    "Anthropic provider is not configured: the 'anthropic' Python SDK "
                    "is not installed. Install it (e.g. 'pip install anthropic') or "
                    "configure a different provider."
                )
            raise AIProviderError(
                "Anthropic provider is not configured (ANTHROPIC_API_KEY missing)."
            )
        resolved_model = self.model_id(model)
        try:
            client = self._require_client()
            # Map role names to Anthropic's expected values.
            system = ""
            user_messages: list[dict[str, Any]] = []
            for item in messages:
                role = str(item.get("role", "user")).lower()
                content = str(item.get("content", ""))
                if role == "system":
                    system = content
                elif role == "assistant":
                    user_messages.append({"role": "assistant", "content": content})
                else:
                    user_messages.append({"role": "user", "content": content})
            kwargs: dict[str, Any] = {
                "model": resolved_model,
                "max_tokens": max_tokens or settings.default_max_tokens,
                "messages": user_messages,
            }
            if system:
                kwargs["system"] = system
            if temperature is not None:
                kwargs["temperature"] = temperature
            # Anthropic's SDK is sync; run the blocking call without blocking the
            # event loop for long.  For simplicity we invoke it directly here.
            response = client.messages.create(**kwargs)
            content = "".join(
                block.text for block in getattr(response, "content", []) if getattr(block, "text", None)
            )
            if not content:
                raise AIProviderError("The AI provider returned an empty response.")
            return str(content)
        except AIProviderError:
            raise
        except Exception as exc:
            # Do not leak provider internals, keys, or base URLs.
            raise AIProviderError("The AI provider could not complete the request.") from exc
