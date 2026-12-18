"""External API tool: read-only labour-market info.

Fetches practical career info from a public API with graceful degradation.
Designed to work without an API key where possible, falling back to static
guidance when the network is unavailable.
"""

import json
from typing import Any

import httpx
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from career_compass.config import settings
from career_compass.tools.base import CareerTool, ToolResult


class ExternalAPIInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=1, max_length=512, description="Search query for career info")
    context: str | None = Field(None, max_length=128, description="Optional sector/role context")


class ExternalAPIItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    description: str | None = None
    url: str | None = None
    stars: int | None = Field(default=None, ge=0)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("External result URL must use HTTP or HTTPS with a real host.")
        return value

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("External item name cannot be blank.")
        return value.strip()


class ExternalAPIOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    query: str | None = None
    items: list[ExternalAPIItem] = Field(default_factory=list)
    summary: str = Field(min_length=1)
    note: str | None = None

    @field_validator("source", "summary")
    @classmethod
    def required_text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("External result required text cannot be blank.")
        return value.strip()

    @model_validator(mode="after")
    def validate_source_items(self):
        if self.source == "github_public":
            for item in self.items:
                if not item.url:
                    raise ValueError("GitHub public results require item URLs.")
        return self


class ExternalAPITool(CareerTool):
    name: str = "fetch_practical_info"
    description: str = (
        "Fetches practical career information (e.g. salary trends, demand, "
        "certifications) from public sources. Degrades gracefully offline."
    )
    args_schema: type[BaseModel] = ExternalAPIInput

    def run(self, arguments: dict[str, Any], conversation_id: str | None = None) -> ToolResult:
        try:
            parsed = ExternalAPIInput(**arguments)
        except Exception:  # noqa: BLE001
            return ToolResult(tool_name=self.name, success=False, error="Invalid external information request.")

        query = parsed.query
        context = parsed.context or ""

        # Try a public, key-free endpoint first; fall back if unavailable.
        result = self._fetch(query, context)
        if result is None:
            result = {
                "source": "offline-guidance",
                "note": "External source unavailable; showing general guidance.",
                "summary": (
                    f"For '{query}' in the {context or 'general'} sector: focus on "
                    "verified certifications, practical projects, and current job-market "
                    "demand. Cross-check with local professional bodies."
                ),
            }

        return ToolResult(tool_name=self.name, success=True, data=result)

    def _fetch(self, query: str, context: str) -> dict[str, Any] | None:
        try:
            url = "https://api.github.com/search/repositories"
            params = {"q": f"{query} {context} career", "per_page": 3}
            timeout = httpx.Timeout(
                settings.external_tool_timeout_seconds,
                connect=min(3.0, settings.external_tool_timeout_seconds),
            )
            with httpx.Client(
                timeout=timeout,
                limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            ) as client, client.stream("GET", url, params=params, follow_redirects=False) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > settings.max_external_tool_response_bytes:
                        return None
                data = json.loads(body)
            items = data.get("items", [])[:3]
            return {
                "source": "github_public",
                "query": query,
                "items": [
                    {
                        "name": it.get("name"),
                        "description": it.get("description"),
                        "url": it.get("html_url"),
                        "stars": it.get("stargazers_count"),
                    }
                    for it in items
                ],
                "summary": (
                    f"Found {len(items)} public resources related to '{query}'. "
                    "Review each for relevance to your career goal."
                ),
            }
        except Exception:  # noqa: BLE001
            return None
