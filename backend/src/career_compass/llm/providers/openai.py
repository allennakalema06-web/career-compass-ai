"""OpenAI provider adapter for the provider-independent AI service.

Reads ``OPENAI_API_KEY`` from the platform configuration (never from end-user
input).  Supports the official OpenAI API and any OpenAI-compatible endpoint
via an optional base URL.  API keys are never logged or returned to callers.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from career_compass.config import settings
from career_compass.llm.providers.base import AIProvider, AIProviderError


class OpenAIProvider(AIProvider):
    name = "openai"

    def __init__(self) -> None:
        self._api_key = settings.openai_api_key or ""
        self._base_url = settings.provider_base_url or None

    def is_configured(self) -> bool:
        key = self._api_key or ""
        return bool(key) and not key.startswith("your_") and len(key) > 10

    def model_id(self, requested: str | None) -> str:
        if requested:
            return requested
        if settings.provider_model:
            return settings.provider_model
        return settings.default_model

    def _build_client(self, model: str, temperature: float | None, max_tokens: int | None) -> Any:
        # Import langchain_openai lazily: it is a medium-sized dependency that is
        # only needed when the OpenAI provider is actually used for generation.
        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "api_key": self._api_key or None,
            "model": model,
            "temperature": settings.default_temperature if temperature is None else temperature,
            "max_tokens": settings.default_max_tokens if max_tokens is None else max_tokens,
            "timeout": settings.request_timeout_seconds,
            "max_retries": settings.max_retries,
        }
        if self._base_url:
            kwargs["base_url"] = self._base_url
        return ChatOpenAI(**kwargs)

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
            raise AIProviderError("OpenAI provider is not configured (OPENAI_API_KEY missing).")
        resolved_model = self.model_id(model)
        try:
            client = self._build_client(resolved_model, temperature, max_tokens)
            lc_messages = self._to_langchain_messages(messages)
            if timeout_seconds and timeout_seconds > 0:
                client = client.with_config(
                    {"timeout": timeout_seconds, "max_retries": settings.max_retries}
                )
            response = await client.ainvoke(lc_messages)
            content = getattr(response, "content", None)
            if not content:
                raise AIProviderError("The AI provider returned an empty response.")
            return str(content)
        except AIProviderError:
            raise
        except Exception as exc:
            # Do not leak provider internals, keys, or base URLs.
            raise AIProviderError("The AI provider could not complete the request.") from exc

    @staticmethod
    def _to_langchain_messages(messages: list[dict[str, str]]) -> list[Any]:
        result: list[Any] = []
        for item in messages:
            role = str(item.get("role", "user")).lower()
            content = str(item.get("content", ""))
            if role == "system":
                result.append(SystemMessage(content=content))
            elif role == "assistant":
                result.append(AIMessage(content=content))
            else:
                result.append(HumanMessage(content=content))
        return result
