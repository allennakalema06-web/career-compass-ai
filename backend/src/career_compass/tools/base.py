"""Base protocol for career tools.

Each tool exposes a Pydantic input schema and a run method that returns a
dict result. Tools are side-effect bounded: they read data and call the LLM,
but never write to the database directly (writes happen via graph nodes after
validation).
"""

from typing import Any

from pydantic import BaseModel, Field


class ToolResult(BaseModel):
    tool_name: str
    success: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)


class CareerTool(BaseModel):
    name: str
    description: str
    args_schema: type[BaseModel]

    def run(self, arguments: dict[str, Any], conversation_id: str | None = None) -> ToolResult:
        raise NotImplementedError

    model_config = {"arbitrary_types_allowed": True}
