"""Gemini provider adapter for the provider-independent AI service.

Reads ``GEMINI_API_KEY`` from the platform configuration (never from end-user
input).  The official ``google-generativeai`` SDK is imported lazily so this
module can be imported in environments that do not have it installed;
instantiating the provider raises a clear :class:`AIProviderError` when the SDK
is missing.

API keys are never logged or returned to callers.
"""

from __future__ import annotations

from typing import Any

from career_compass.config import settings
from career_compass.llm.providers.base import AIProvider, AIProviderError


class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(self) -> None:
        self._api_key = settings.gemini_api_key or ""
        self._client: Any = None
        self._sdk_error: str | None = None
        try:  # pragma: no cover - exercised only when the SDK is installed
            import google.generativeai  # noqa: F401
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
        return "gemini-1.5-flash"

    def _require_client(self) -> Any:
        if self._sdk_error is not None:
            raise AIProviderError(
                "Gemini provider is not available: the 'google-generativeai' Python SDK "
                "is not installed. Install it (e.g. 'pip install google-generativeai') "
                "or configure a different provider."
            )
        if self._client is None:
            try:  # pragma: no cover - exercised only when the SDK is installed
                import google.generativeai as genai

                genai.configure(api_key=self._api_key or None)
                self._client = genai.GenerativeModel(self.model_id(None))
            except ImportError as exc:  # pragma: no cover - exercised offline
                raise AIProviderError(
                    "Gemini provider is not available: the 'google-generativeai' Python SDK "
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
                    "Gemini provider is not configured: the 'google-generativeai' Python SDK "
                    "is not installed. Install it (e.g. 'pip install google-generativeai') "
                    "or configure a different provider."
                )
            raise AIProviderError(
                "Gemini provider is not configured (GEMINI_API_KEY missing)."
            )
        try:
            client = self._require_client()
            # Flatten the conversation into a single prompt; Gemini's chat model
            # is stateless across calls, so we concatenate turns with role labels.
            parts: list[str] = []
            for item in messages:
                role = str(item.get("role", "user")).lower()
                content = str(item.get("content", ""))
                label = {"system": "System", "assistant": "Model"}.get(role, "User")
                parts.append(f"{label}: {content}")
            prompt = "\n\n".join(parts)
            generation_config: dict[str, Any] = {}
            if temperature is not None:
                generation_config["temperature"] = temperature
            if max_tokens is not None:
                generation_config["max_output_tokens"] = max_tokens
            # The SDK is sync; invoke directly (blocking).
            response = client.generate_content(prompt, generation_config=generation_config or None)
            content = getattr(response, "text", None) or ""
            if not content:
                raise AIProviderError("The AI provider returned an empty response.")
            return str(content)
        except AIProviderError:
            raise
        except Exception as exc:
            # Do not leak provider internals, keys, or base URLs.
            raise AIProviderError("The AI provider could not complete the request.") from exc
