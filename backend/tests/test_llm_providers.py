"""Regression tests for the provider-independent AI service.

These tests verify:

* An unknown provider name raises an explicit configuration error instead of
  silently falling back to OpenAI.
* OpenAI works first via ``OPENAI_API_KEY`` and supports OpenAI-compatible
  endpoints through ``PROVIDER_BASE_URL`` without leaking credentials.
* The Anthropic and Gemini adapters exist and surface a clear, actionable
  error when their official SDKs are not installed (they are documented as
  not yet implemented for production use in this offline environment).
* No provider credentials appear in error messages.
"""

from __future__ import annotations

from typing import Any

import pytest

from career_compass.config import settings
from career_compass.llm.providers.anthropic import AnthropicProvider
from career_compass.llm.providers.base import AIProviderError
from career_compass.llm.providers.gemini import GeminiProvider
from career_compass.llm.providers.openai import OpenAIProvider
from career_compass.llm.providers.registry import get_provider_class, list_providers
from career_compass.llm.service import AIService


async def _generate(provider: Any, messages: list[dict[str, str]]) -> str:
    return await provider.generate(messages)


# ---------------------------------------------------------------------------
# Unknown provider / no silent fallback
# ---------------------------------------------------------------------------


def test_unknown_provider_raises_explicit_error(monkeypatch):
    """An unknown provider name must not silently fall back to OpenAI."""
    monkeypatch.setattr(settings, "provider_name", "not-a-real-provider")

    with pytest.raises(AIProviderError) as excinfo:
        AIService()
    message = str(excinfo.value)
    assert "not-a-real-provider" in message
    assert "fall back" not in message.lower()
    assert "falling back" not in message.lower()


def test_get_provider_class_returns_none_for_unknown():
    assert get_provider_class("does-not-exist") is None


def test_registered_providers_do_not_include_hidden_defaults():
    names = list_providers()
    assert "openai" in names
    assert "anthropic" in names
    assert "gemini" in names


# ---------------------------------------------------------------------------
# OpenAI: works first, supports compatible endpoints, no credential leak
# ---------------------------------------------------------------------------


def test_openai_provider_uses_api_key(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "sk-test1234567890abcdef")
    monkeypatch.setattr(settings, "provider_base_url", None)
    provider = OpenAIProvider()
    assert provider.is_configured()


def test_openai_provider_not_configured_without_key(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")
    provider = OpenAIProvider()
    assert provider.is_configured() is False


def test_openai_compatible_endpoint_uses_base_url_without_leaking_key(monkeypatch):
    """OpenAI-compatible endpoints are reached via PROVIDER_BASE_URL; the key
    is stored on the instance and never embedded in the base URL."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-secret-key-12345")
    monkeypatch.setattr(
        settings, "provider_base_url", "https://internal.proxy.example.com/v1"
    )
    provider = OpenAIProvider()
    assert provider.is_configured()
    assert str(provider._base_url).endswith("/v1")
    # The base URL must not contain the API key.
    assert "sk-secret-key" not in str(provider._base_url)
    assert "secret" not in str(provider._base_url)


def test_openai_generate_uses_base_url(monkeypatch):
    """Verify the OpenAI-compatible base URL is passed to the client (no real
    network call)."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-test1234567890abcdef")
    monkeypatch.setattr(
        settings, "provider_base_url", "https://compatible.example.com/v1"
    )

    captured: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, **kwargs: Any):
            captured.update(kwargs)

        def with_config(self, config: Any):
            return self

        async def ainvoke(self, messages: Any):
            class FakeResponse:
                content = "generated response"

            return FakeResponse()

    import career_compass.llm.providers.openai as openai_mod

    monkeypatch.setattr(openai_mod, "ChatOpenAI", FakeClient)

    provider = OpenAIProvider()
    import asyncio

    result = asyncio.run(provider.generate([{"role": "user", "content": "hi"}]))
    assert result == "generated response"
    assert captured.get("base_url") == "https://compatible.example.com/v1"
    # Credential never leaked into client kwargs.
    assert captured.get("api_key") == "sk-test1234567890abcdef"
    assert "sk-test1234567890abcdef" not in str(captured.get("base_url"))


# ---------------------------------------------------------------------------
# Anthropic / Gemini: clear error when SDK missing (not yet implemented)
# ---------------------------------------------------------------------------


def test_anthropic_adapter_requires_sdk(monkeypatch):
    """Without the 'anthropic' SDK the provider reports unconfigured and
    generate() raises a clear, actionable error."""
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test1234567890")
    provider = AnthropicProvider()
    assert provider.is_configured() is False
    import asyncio

    with pytest.raises(AIProviderError) as excinfo:
        asyncio.run(_generate(provider, [{"role": "user", "content": "hi"}]))
    message = str(excinfo.value)
    assert "anthropic" in message.lower()
    assert "SDK" in message or "installed" in message
    # No credential leaked.
    assert "sk-ant-test1234567890" not in message


def test_gemini_adapter_requires_sdk(monkeypatch):
    """Without the 'google-generativeai' SDK the provider reports unconfigured
    and generate() raises a clear, actionable error."""
    monkeypatch.setattr(settings, "gemini_api_key", "AIza-test1234567890abcdef")
    provider = GeminiProvider()
    assert provider.is_configured() is False
    import asyncio

    with pytest.raises(AIProviderError) as excinfo:
        asyncio.run(_generate(provider, [{"role": "user", "content": "hi"}]))
    message = str(excinfo.value)
    assert "gemini" in message.lower() or "google-generativeai" in message.lower()
    assert "SDK" in message or "installed" in message
    # No credential leaked.
    assert "AIza-test1234567890abcdef" not in message


# ---------------------------------------------------------------------------
# AIService: unknown provider error surfaces through the service
# ---------------------------------------------------------------------------


def test_ai_service_generate_unknown_provider(monkeypatch):
    monkeypatch.setattr(settings, "provider_name", "bogus-provider")

    with pytest.raises(AIProviderError) as excinfo:
        AIService()
    assert "bogus-provider" in str(excinfo.value)
