"""Pydantic API contracts for the CareerCompass AI backend."""

import json
import math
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
    id: str
    tool_name: str
    status: str
    input: dict[str, Any]
    output: dict[str, Any]
    error: str | None = None
    message_id: str | None = None
    workflow_id: str | None = None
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


MIN_TEMPERATURE = 0.0
MAX_TEMPERATURE = 2.0
MIN_MAX_TOKENS = 1
MAX_MAX_TOKENS = 8192


class UserSettingsResponse(BaseModel):
    default_model: str
    temperature: float
    max_tokens: int


class UserSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_model: str | None = Field(default=None, max_length=64)
    temperature: float | None = None
    max_tokens: int | None = None

    @field_validator("default_model")
    @classmethod
    def validate_default_model(cls, value: str | None) -> str:
        if value is None or value not in ALLOWED_MODEL_IDS:
            raise ValueError("Unsupported model identifier.")
        return value

    @field_validator("temperature", mode="before")
    @classmethod
    def validate_temperature(cls, value: Any) -> float:
        if isinstance(value, bool) or value is None:
            raise ValueError("Temperature must be a number between 0.0 and 2.0.")
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Temperature must be a number between 0.0 and 2.0.") from exc
        if not math.isfinite(numeric) or numeric < MIN_TEMPERATURE or numeric > MAX_TEMPERATURE:
            raise ValueError("Temperature must be between 0.0 and 2.0.")
        return numeric

    @field_validator("max_tokens", mode="before")
    @classmethod
    def validate_max_tokens(cls, value: Any) -> int:
        if isinstance(value, bool) or value is None or isinstance(value, float):
            raise ValueError("Max tokens must be an integer between 1 and 8192.")
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped.isdigit():
                raise ValueError("Max tokens must be an integer between 1 and 8192.")
            numeric = int(stripped)
        elif isinstance(value, int):
            numeric = value
        else:
            raise TypeError("Max tokens must be an integer between 1 and 8192.")
        if numeric < MIN_MAX_TOKENS or numeric > MAX_MAX_TOKENS:
            raise ValueError("Max tokens must be between 1 and 8192.")
        return numeric

    @model_validator(mode="after")
    def require_at_least_one_field(self):
        if not self.model_fields_set:
            raise ValueError("At least one setting must be provided.")
        return self
