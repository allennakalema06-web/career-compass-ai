"""LangGraph agent state schema.

Defines the shared state passed between graph nodes. All fields are
optional except where noted; nodes return partial updates that are merged
into the running state via the checkpointer.
"""

from typing import Any

from typing_extensions import TypedDict


class AgentState(TypedDict, total=False):
    user_id: str
    conversation_id: str
    workflow_id: str
    execution_id: str
    workflow: str | None
    workflow_args: dict[str, Any] | None
    user_message: str
    messages: list[dict[str, str]]
    route: str | None  # "job_analysis" | "skills_gap" | "roadmap" | "chat" | "clarify"
    tool_name: str | None
    tool_args: dict[str, Any] | None
    tool_result: dict[str, Any] | None
    tool_chain: list[str] | None
    tool_chain_index: int
    tool_chain_results: dict[str, dict[str, Any]] | None
    tool_chain_args: dict[str, dict[str, Any]] | None
    tool_executions: list[dict[str, Any]]
    draft_output: dict[str, Any] | None
    approval_status: str | None  # "pending" | "approved" | "rejected" | "revised"
    revision_count: int
    approval_payload: dict[str, Any] | None
    step_count: int
    error: str | None
    user_preferences: dict[str, Any] | None
    model: str | None  # LLM model for this request; falls back to settings.default_model
