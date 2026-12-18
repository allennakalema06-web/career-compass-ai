"""Pydantic API contracts for the CareerCompass AI backend."""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from career_compass.config import settings

WorkflowName = Literal["job_analysis", "skills_gap", "roadmap"]
ALLOWED_MODEL_IDS = ("gpt-4o-mini", "gpt-4o")


def validate_bounded_workflow_args(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return value
    try:
        serialized = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Workflow arguments must contain JSON values only.") from exc
    if len(serialized.encode("utf-8")) > settings.max_workflow_args_bytes:
        raise ValueError("Workflow arguments are too large.")

    total_items = 0

    def inspect(item: Any, depth: int) -> None:
        nonlocal total_items
        total_items += 1
        if total_items > settings.max_workflow_args_items:
            raise ValueError("Workflow arguments contain too many values.")
        if depth > settings.max_workflow_args_depth:
            raise ValueError("Workflow arguments are nested too deeply.")
        if isinstance(item, dict):
            for child in item.values():
                inspect(child, depth + 1)
        elif isinstance(item, list):
            for child in item:
                inspect(child, depth + 1)
        elif isinstance(item, str) and len(item) > settings.max_workflow_args_bytes:
            raise ValueError("A workflow argument value is too large.")

    inspect(value, 1)
    return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=64)
    workflow: WorkflowName | None = None
    workflow_args: dict[str, Any] | None = None

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str | None) -> str | None:
        if value is not None and value not in ALLOWED_MODEL_IDS:
            raise ValueError("Unsupported model identifier.")
        return value

    @field_validator("workflow_args")
    @classmethod
    def validate_workflow_args_bounds(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return validate_bounded_workflow_args(value)

    @model_validator(mode="after")
    def validate_workflow_args(self):
        if self.workflow and not self.workflow_args:
            raise ValueError("workflow_args are required for guided workflows")
        if self.workflow_args is not None and not self.workflow:
            raise ValueError("workflow_args require a guided workflow.")
        return self


class ChatResponse(BaseModel):
    response: str
    conversation_id: str
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    approval_required: bool = False
    approval_payload: dict[str, Any] | None = None


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(..., min_length=1, max_length=64)
    workflow_id: str = Field(..., min_length=1, max_length=64)
    decision: Literal["approve", "reject", "revise"]
    revision_notes: str | None = None

    @field_validator("revision_notes")
    @classmethod
    def validate_revision_notes(cls, value: str | None) -> str | None:
        if value is not None and len(value) > settings.max_revision_notes_chars:
            raise ValueError("Revision notes are too long.")
        return value


class ConversationSummary(BaseModel):
    id: str
    title: str
    updated_at: datetime | None = None
    conversation_type: str = "conversation"


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)


class ToolExecutionRecord(BaseModel):
    tool_name: str
    input: dict[str, Any]
    output: dict[str, Any]
    created_at: datetime


class TokenUsageRecord(BaseModel):
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    operation_tag: str


class DashboardStats(BaseModel):
    conversations: int
    job_analyses: int
    roadmaps: int
