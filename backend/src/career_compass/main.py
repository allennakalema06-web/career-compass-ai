"""CareerCompass AI FastAPI backend.

Exposes a chat endpoint that drives the LangGraph agent, plus endpoints for
conversation history, approval/resume, token usage, and streaming chat.
"""

import json
import logging
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

# langgraph-checkpoint reads this setting when its serializer module is imported.
# Set it before importing the saver or graph modules below.
os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import StreamingResponse
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

import career_compass.agent.graph as agent_graph
from career_compass.agent.graph import AgentState, _validated_rag_citations, compile_graphs
from career_compass.auth import (
    _clear_session_cookies,
    _verify_password,
    get_current_user,
    require_authenticated_csrf,
)
from career_compass.auth import router as auth_router
from career_compass.config import settings
from career_compass.db.migrations import (
    SCHEMA_VERSION,
    get_schema_version,
    initialize_schema,
)
from career_compass.db.models import (
    Conversation,
    DailyUserUsage,
    TokenUsageLog,
    ToolExecution,
    User,
    UserPreference,
    UserSession,
)
from career_compass.db.session import (
    SessionLocal,
    build_checkpointer,
    dispose_engine,
    engine,
    get_db,
)
from career_compass.http_limits import RequestBodyLimitMiddleware
from career_compass.logging_config import setup_logging
from career_compass.memory.manager import MemoryManager
from career_compass.rate_limits import (
    enforce_rate_limit,
    estimate_generation_tokens,
    reserve_daily_usage,
)
from career_compass.schemas.api import (
    ALLOWED_MODEL_IDS,
    ApproveRequest,
    ChatRequest,
    ConversationSummary,
    ConversationUpdate,
    DashboardStats,
    ToolExecutionRecord,
    UserSettingsResponse,
    UserSettingsUpdate,
)
from career_compass.security.tool_output import sanitize_tool_payload

# ---------------------------------------------------------------------------
# App lifespan: initialise DB tables and the durable graph checkpointer
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_schema(engine)
    logger = logging.getLogger(__name__)
    current_version = get_schema_version(engine)
    if current_version != SCHEMA_VERSION:
        logger.info(
            "Schema version %s applied (previous: %s)", SCHEMA_VERSION, current_version
        )
    if settings.is_postgresql:
        logger.warning(
            "PostgreSQL database configured. Durable conversation state requires "
            "langgraph-checkpoint-postgres; falling back to SQLite checkpoints if "
            "it is not installed."
        )
    async with build_checkpointer(
        settings.effective_database_url,
        checkpoint_path=settings.checkpoint_db_path,
    ) as checkpointer:
        await checkpointer.setup()
        app.state.graph, app.state.stream_graph = compile_graphs(checkpointer)
        try:
            yield
        finally:
            app.state.graph = None
            app.state.stream_graph = None
    dispose_engine()


router = APIRouter()


# ---------------------------------------------------------------------------
# Request/response models (thin wrappers over schemas for the API layer)
# ---------------------------------------------------------------------------

class ChatResponseAPI(BaseModel):
    response: str = ""
    conversation_id: str
    workflow_id: str
    status: str
    tool_calls: list[dict[str, Any]] = []
    approval_required: bool = False
    approval_payload: dict[str, Any] | None = None


class ApproveResponseAPI(BaseModel):
    response: str
    conversation_id: str
    workflow_id: str
    status: str
    approval_required: bool = False
    approval_payload: dict[str, Any] | None = None


class TokenUsageSummary(BaseModel):
    total_calls: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    estimated_cost_usd: float


class AccountDeleteRequest(BaseModel):
    """Re-authentication payload required to delete an account."""

    password: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _config(workflow_id: str, user_id: str) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": f"{user_id}:{workflow_id}"},
        "recursion_limit": max(20, settings.max_graph_steps * 2 + 10),
    }


def _enforce_generation_limits(
    request: Request,
    user: User,
    req: ChatRequest,
    history: list[dict[str, str]],
    scope: str,
    max_tokens: int | None = None,
) -> None:
    if not agent_graph._has_live_key():
        raise HTTPException(
            status_code=422,
            detail="OpenAI API key is not configured. Configure OPENAI_API_KEY to use AI features.",
        )
    if settings.max_graph_steps < 4:
        raise HTTPException(status_code=422, detail="The configured workflow step limit is too low to run a request.")
    if scope == "chat":
        enforce_rate_limit(request, "chat-user", user.id, settings.chat_requests_per_minute, 60)
    else:
        enforce_rate_limit(request, "stream-user", user.id, settings.stream_requests_per_minute, 60)
    if req.workflow:
        enforce_rate_limit(
            request,
            "guided-user",
            user.id,
            settings.guided_requests_per_window,
            settings.guided_rate_limit_window_seconds,
        )
    args_json = json.dumps(req.workflow_args or {}, ensure_ascii=False, separators=(",", ":"))
    model_calls = 1 if req.workflow else 2
    reserve_daily_usage(
        request,
        user.id,
        estimate_generation_tokens(
            req.message, args_json, history, model_calls, max_tokens=max_tokens
        ),
    )


async def _run_graph(
    compiled_graph: Any,
    workflow_id: str,
    user_id: str,
    input_state: dict[str, Any],
) -> tuple[dict[str, Any], bool, dict[str, Any] | None]:
    """Run the graph and retain its state when it pauses for human review."""
    config = _config(workflow_id, user_id)
    try:
        result = await compiled_graph.ainvoke(input_state, config)
    except GraphRecursionError as exc:
        raise HTTPException(status_code=422, detail="The workflow reached its configured step limit.") from exc

    # LangGraph 1.x returns __interrupt__ in the result when a node pauses.
    interrupts = result.get("__interrupt__") if isinstance(result, dict) else None
    if interrupts:
        payload = {}
        try:
            first = interrupts[0] if isinstance(interrupts, (list, tuple)) else interrupts
            payload = first.value if hasattr(first, "value") else (first or {})
        except Exception:  # noqa: BLE001
            payload = {}
        if not payload:
            payload = {"kind": "approval", "message": "Human approval required."}
        return result, True, payload

    return result, False, None


def _load_json_object(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _tool_calls(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Build a safe, deduplicated tool-call summary from graph state."""
    records = state.get("tool_executions")
    if isinstance(records, list) and records:
        calls: list[dict[str, Any]] = []
        seen: set[str] = set()
        for record in records:
            tool_name = str(record.get("tool_name") or "")
            if not tool_name or tool_name in seen:
                continue
            seen.add(tool_name)
            calls.append({
                "tool_name": tool_name,
                "status": record.get("status", "completed"),
                "arguments": sanitize_tool_payload(record.get("input")),
                "result": sanitize_tool_payload(record.get("output")),
                "error": record.get("error"),
            })
        # Surface the tool matching the requested workflow first so the headline
        # result is easy to locate; remaining tools follow execution order.
        _WORKFLOW_TO_TOOL = {
            "job_analysis": "analyze_job_description",
            "skills_gap": "analyze_skills_gap",
            "roadmap": "generate_learning_roadmap",
        }
        primary = _WORKFLOW_TO_TOOL.get(state.get("workflow"))
        if primary and primary in {c["tool_name"] for c in calls}:
            calls = [c for c in calls if c["tool_name"] == primary] + [
                c for c in calls if c["tool_name"] != primary
            ]
        return calls

    chain_results = state.get("tool_chain_results")
    if isinstance(chain_results, dict) and chain_results:
        chain_args = state.get("tool_chain_args") or {}
        return [
            {
                "tool_name": tool_name,
                "status": "completed",
                "arguments": sanitize_tool_payload(
                    chain_args.get(tool_name) or state.get("tool_args") or {}
                ),
                "result": sanitize_tool_payload(result),
                "error": None,
            }
            for tool_name, result in chain_results.items()
        ]
    if not state.get("tool_name"):
        return []
    return [{
        "tool_name": state.get("tool_name"),
        "status": "completed",
        "arguments": sanitize_tool_payload(state.get("tool_args") or {}),
        "result": sanitize_tool_payload(state.get("tool_result") or {}),
        "error": None,
    }]


def generate_conversation_title(first_message: str) -> str:
    """Derive a meaningful conversation title from the first user message.

    No AI provider call is involved: the title is a truncated, sentence-safe
    shortening of the user's own words.
    """
    trimmed = (first_message or "").strip()
    if not trimmed:
        return "New Conversation"
    max_len = 60
    if len(trimmed) <= max_len:
        return trimmed
    cut = trimmed[:max_len]
    last_space = cut.rfind(" ")
    return cut[:last_space] + "…" if last_space > 0 else cut + "…"


def _snapshot_interrupts(snapshot: Any) -> list[Any]:
    return [interrupt for task in snapshot.tasks for interrupt in task.interrupts]


def _filter_stream_citations(
    pending: str, content: str, allowed_ids: set[int] | None
) -> tuple[str, str]:
    """Validate complete streamed numeric references while retaining split tokens."""
    if allowed_ids is None:
        return "", pending + content
    combined = pending + content
    tail = ""
    open_bracket = combined.rfind("[")
    if open_bracket >= 0 and re.fullmatch(r"\d*", combined[open_bracket + 1:]):
        tail = combined[open_bracket:]
        combined = combined[:open_bracket]

    def keep_reference(match: re.Match[str]) -> str:
        digits = match.group(1)
        if len(digits) <= 9 and int(digits) in allowed_ids:
            return match.group(0)
        return ""

    return tail, re.sub(r"\[(\d+)\]", keep_reference, combined)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/health")
async def health():
    """Application health.  Reports overall status plus database connectivity."""
    db_ok = False
    db_detail = None
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:  # noqa: BLE001
        db_detail = type(exc).__name__
    status = "ok" if db_ok else "degraded"
    return {
        "status": status,
        "app": settings.app_name,
        "version": settings.app_version,
        "database": "connected" if db_ok else "disconnected",
        **({"database_error": db_detail} if db_detail else {}),
    }


@router.get("/ready")
async def ready(request: Request):
    """Readiness probe: database reachable and the agent graph is compiled.

    Distinguishes application readiness (this endpoint) from liveness
    (/health).  Fails with 503 until the database and graph are available.
    """
    reasons: list[str] = []
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        reasons.append(f"database: {type(exc).__name__}")
    if getattr(request.app.state, "graph", None) is None:
        reasons.append("agent graph not compiled")
    if reasons:
        raise HTTPException(
            status_code=503, detail={"status": "not ready", "reasons": reasons}
        )
    return {"status": "ready", "app": settings.app_name}


@router.post("/api/chat", response_model=ChatResponseAPI)
async def chat(
    req: ChatRequest,
    request: Request,
    user: Annotated[User, Depends(require_authenticated_csrf)],
):
    conversation_id = req.conversation_id or ""
    workflow_id = str(uuid.uuid4())
    memory = MemoryManager()
    try:
        if conversation_id and memory.get_conversation(conversation_id, user.id) is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        previous_messages = memory.get_messages(conversation_id, user.id) if conversation_id else []
        recent_history = [{"role": m.role, "content": m.content} for m in previous_messages[-6:]]
        saved_prefs = memory.get_stored_ai_settings(user.id)
        effective_model = req.model or (saved_prefs["default_model"] if saved_prefs else None)
        _enforce_generation_limits(
            request,
            user,
            req,
            recent_history,
            "chat",
            max_tokens=saved_prefs["max_tokens"] if saved_prefs else None,
        )
        if not conversation_id:
            conversation_id = memory.create_conversation(
                user.id,
                title=generate_conversation_title(req.message),
                conversation_type="roadmap" if req.workflow == "roadmap" else "conversation",
            )
        memory.save_message(conversation_id, "user", req.message, user.id)
        thread_id = f"{user.id}:{workflow_id}"
        memory.record_conversation_thread(conversation_id, thread_id, user.id)

        input_state: AgentState = {
            "conversation_id": conversation_id,
            "workflow_id": workflow_id,
            "user_id": user.id,
            "user_message": req.message,
            "messages": [
                {"role": item["role"], "content": item["content"]}
                for item in recent_history + [{"role": "user", "content": req.message}]
            ],
            "step_count": 0,
            "model": effective_model,
            "user_preferences": saved_prefs,
            "workflow": req.workflow,
            "workflow_args": req.workflow_args,
        }

        final_state, approval_required, approval_payload = await _run_graph(
            request.app.state.graph, workflow_id, user.id, input_state
        )

        if final_state.get("error"):
            raise HTTPException(status_code=422, detail=final_state["error"])

        response_text = (final_state.get("draft_output") or {}).get("text", "")
        tool_calls = _tool_calls(final_state)

        if approval_required:
            approval_payload = {
                **(approval_payload or {}),
                "workflow_id": workflow_id,
                "conversation_id": conversation_id,
                "draft": response_text,
            }

        return ChatResponseAPI(
            response=response_text,
            conversation_id=conversation_id,
            workflow_id=workflow_id,
            status="approval_pending" if approval_required else "completed",
            tool_calls=tool_calls,
            approval_required=approval_required,
            approval_payload=approval_payload,
        )
    finally:
        memory.close()


class StreamEvent(BaseModel):
    type: str
    status: str | None = None
    content: str | None = None
    conversation_id: str | None = None
    workflow_id: str | None = None
    error: str | None = None
    approval_required: bool = False
    approval_payload: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] = []
    done: bool = False


@router.post("/api/chat/stream")
async def stream_chat(
    req: ChatRequest,
    request: Request,
    user: Annotated[User, Depends(require_authenticated_csrf)],
):
    """Stream the draft from the checkpointed LangGraph execution."""
    if not agent_graph._has_live_key():
        raise HTTPException(
            status_code=422,
            detail="OpenAI API key is not configured. Configure OPENAI_API_KEY to use AI features.",
        )
    if settings.max_graph_steps < 4:
        raise HTTPException(status_code=422, detail="The configured workflow step limit is too low to run a request.")
    enforce_rate_limit(request, "stream-user", user.id, settings.stream_requests_per_minute, 60)
    if req.workflow:
        enforce_rate_limit(
            request,
            "guided-user",
            user.id,
            settings.guided_requests_per_window,
            settings.guided_rate_limit_window_seconds,
        )
    incoming_conversation_id = req.conversation_id or ""
    workflow_id = str(uuid.uuid4())
    memory = MemoryManager()
    if incoming_conversation_id and memory.get_conversation(incoming_conversation_id, user.id) is None:
        memory.close()
        raise HTTPException(status_code=404, detail="Conversation not found")
    previous_messages = memory.get_messages(incoming_conversation_id, user.id) if incoming_conversation_id else []
    recent_history = [{"role": m.role, "content": m.content} for m in previous_messages[-6:]]
    saved_prefs = memory.get_stored_ai_settings(user.id)
    effective_model = req.model or (saved_prefs["default_model"] if saved_prefs else None)
    args_json = json.dumps(req.workflow_args or {}, ensure_ascii=False, separators=(",", ":"))
    model_calls = 1 if req.workflow else 2
    try:
        reserve_daily_usage(
            request,
            user.id,
            estimate_generation_tokens(
                req.message,
                args_json,
                recent_history,
                model_calls,
                max_tokens=saved_prefs["max_tokens"] if saved_prefs else None,
            ),
        )
    except Exception:
        memory.close()
        raise

    async def event_generator():
        conversation_id = incoming_conversation_id
        try:
            if not conversation_id:
                conversation_id = memory.create_conversation(
                    user.id,
                    title=generate_conversation_title(req.message),
                    conversation_type="roadmap" if req.workflow == "roadmap" else "conversation",
                )
            memory.save_message(conversation_id, "user", req.message, user.id)
            thread_id = f"{user.id}:{workflow_id}"
            memory.record_conversation_thread(conversation_id, thread_id, user.id)

            msgs = memory.get_messages(conversation_id, user.id)
            history = [
                {"role": m.role, "content": m.content}
                for m in msgs
            ]

            input_state: AgentState = {
                "conversation_id": conversation_id,
                "workflow_id": workflow_id,
                "user_id": user.id,
                "user_message": req.message,
                "messages": history,
                "step_count": 0,
                "model": effective_model,
                "user_preferences": saved_prefs,
                "workflow": req.workflow,
                "workflow_args": req.workflow_args,
            }
            config = _config(workflow_id, user.id)
            streamed_text = ""
            citation_filter_ready = False
            allowed_citations: set[int] | None = None
            citation_tail = ""
            async for chunk, metadata in request.app.state.stream_graph.astream(
                input_state, config, stream_mode="messages"
            ):
                if metadata.get("langgraph_node") != "draft":
                    continue
                content = chunk.content
                if isinstance(content, str) and content:
                    if not citation_filter_ready:
                        draft_snapshot = await request.app.state.stream_graph.aget_state(config)
                        draft_values = draft_snapshot.values
                        if draft_values.get("tool_name") == "retrieve_career_knowledge":
                            citations = _validated_rag_citations(draft_values.get("tool_result") or {})
                            allowed_citations = {citation["id"] for citation in citations}
                        citation_filter_ready = True
                    citation_tail, safe_content = _filter_stream_citations(
                        citation_tail, content, allowed_citations
                    )
                    if safe_content:
                        streamed_text += safe_content
                        yield _sse(StreamEvent(
                            type="token",
                            content=safe_content,
                            conversation_id=conversation_id,
                            workflow_id=workflow_id,
                        ))

            if citation_tail:
                streamed_text += citation_tail
                yield _sse(StreamEvent(
                    type="token",
                    content=citation_tail,
                    conversation_id=conversation_id,
                    workflow_id=workflow_id,
                ))

            snapshot = await request.app.state.stream_graph.aget_state(config)
            state = snapshot.values
            if state.get("error"):
                yield _sse(StreamEvent(
                    type="error",
                    status="error",
                    error=state["error"],
                    content=state["error"],
                    conversation_id=conversation_id,
                    workflow_id=workflow_id,
                    done=True,
                ))
                return

            full_text = (state.get("draft_output") or {}).get("text", "")
            if not streamed_text and full_text:
                yield _sse(StreamEvent(
                    type="token",
                    content=full_text,
                    conversation_id=conversation_id,
                    workflow_id=workflow_id,
                ))

            interrupts = _snapshot_interrupts(snapshot)
            approval_required = bool(interrupts) and state.get("approval_status") == "pending"
            approval_payload = None
            if approval_required:
                approval_payload = interrupts[0].value or state.get("approval_payload") or {}
                approval_payload = {
                    **approval_payload,
                    "workflow_id": workflow_id,
                    "conversation_id": conversation_id,
                    "draft": full_text,
                }

            yield _sse(
                StreamEvent(
                    type="complete",
                    status="approval_pending" if approval_required else "completed",
                    content=full_text,
                    conversation_id=conversation_id,
                    workflow_id=workflow_id,
                    approval_required=approval_required,
                    approval_payload=approval_payload,
                    tool_calls=_tool_calls(state),
                    done=True,
                )
            )

        except Exception as exc:  # noqa: BLE001
            yield _sse(
                StreamEvent(
                    type="error",
                    status="error",
                    error=str(exc) or "Streaming failed",
                    content=str(exc) or "Streaming failed",
                    conversation_id=conversation_id,
                    workflow_id=workflow_id,
                    done=True,
                )
            )
        finally:
            memory.close()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


def _sse(event: StreamEvent) -> str:
    return f"data: {json.dumps(event.model_dump())}\n\n"


def _delete_checkpoints_for_threads(thread_ids: list[str]) -> None:
    """Remove LangGraph checkpoints and writes for the given thread IDs.

    Opens a separate connection to the LangGraph checkpoint SQLite database so
    conversation deletion purges exactly that conversation's checkpoints and no
    other user's or conversation's data.
    """
    if not thread_ids:
        return
    checkpoint_path = Path(settings.checkpoint_db_path).expanduser().resolve()
    if not checkpoint_path.exists():
        return
    placeholders = ",".join("?" for _ in thread_ids)
    with sqlite3.connect(str(checkpoint_path), timeout=30.0) as conn:
        conn.execute(
            f"DELETE FROM checkpoints WHERE thread_id IN ({placeholders})",
            thread_ids,
        )
        conn.execute(
            f"DELETE FROM writes WHERE thread_id IN ({placeholders})",
            thread_ids,
        )
        conn.commit()


@router.delete("/api/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    user: Annotated[User, Depends(require_authenticated_csrf)],
):
    memory = MemoryManager()
    try:
        conv = memory.get_conversation(conversation_id, user.id)
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        thread_ids = memory.get_conversation_threads(conversation_id, user.id)
        _delete_checkpoints_for_threads(thread_ids)
        memory.delete_conversation_threads(conversation_id, user.id)
        memory.delete_conversation(conversation_id, user.id)
        return {"status": "deleted", "conversation_id": conversation_id}
    finally:
        memory.close()


@router.delete("/api/account")
async def delete_account(
    req: AccountDeleteRequest,
    request: Request,
    response: Response,
    user: Annotated[User, Depends(require_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db)],
):
    """Delete the authenticated account and all of its associated data.

    Requires password re-authentication. Removes the user's conversations
    (including their LangGraph checkpoints), sessions, daily usage, token logs,
    and the user row itself, then clears the session cookies.
    """
    user_row = db.get(User, user.id)
    if user_row is None or not _verify_password(req.password, user_row.password_hash):
        raise HTTPException(status_code=401, detail="Invalid password.")

    memory = MemoryManager(db=db)
    try:
        conversations = memory.list_conversations(user.id)
        for conv in conversations:
            thread_ids = memory.get_conversation_threads(conv.id, user.id)
            _delete_checkpoints_for_threads(thread_ids)
            memory.delete_conversation_threads(conv.id, user.id)
            memory.delete_conversation(conv.id, user.id)

        db.query(DailyUserUsage).filter(DailyUserUsage.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(UserPreference).filter(UserPreference.user_id == user.id).delete(
            synchronize_session=False
        )
        db.query(UserSession).filter(UserSession.user_id == user.id).delete(
            synchronize_session=False
        )
        db.delete(user_row)
        db.commit()
    finally:
        memory.close()

    _clear_session_cookies(response)
    return {"status": "deleted", "user_id": user.id}


@router.post("/api/approve", response_model=ApproveResponseAPI)
async def approve(
    req: ApproveRequest,
    request: Request,
    user: Annotated[User, Depends(require_authenticated_csrf)],
):
    enforce_rate_limit(
        request,
        "approval-user",
        user.id,
        settings.approval_requests_per_minute,
        60,
    )
    workflow_id = req.workflow_id
    config = _config(workflow_id, user.id)

    compiled_graph = request.app.state.graph
    snapshot = await compiled_graph.aget_state(config)
    pending = _snapshot_interrupts(snapshot)
    if (
        not snapshot.values
        or snapshot.values.get("user_id") != user.id
        or snapshot.values.get("conversation_id") != req.conversation_id
        or snapshot.values.get("workflow_id") != workflow_id
        or snapshot.values.get("approval_status") != "pending"
        or not pending
    ):
        raise HTTPException(status_code=409, detail="No matching pending approval workflow.")

    if req.decision == "revise":
        if snapshot.values.get("revision_count", 0) >= settings.max_revisions_per_workflow:
            raise HTTPException(status_code=409, detail="This workflow has reached its revision limit.")
        if snapshot.values.get("step_count", 0) >= settings.max_graph_steps:
            raise HTTPException(status_code=409, detail="This workflow has reached its step limit.")
        history = snapshot.values.get("messages", [])
        args_json = json.dumps(
            {
                "workflow_args": snapshot.values.get("workflow_args") or {},
                "tool_result": snapshot.values.get("tool_result") or {},
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        reserve_daily_usage(
            request,
            user.id,
            estimate_generation_tokens(
                f"{snapshot.values.get('user_message', '')}\n{req.revision_notes or ''}",
                args_json,
                history[-6:],
                model_calls=1,
                max_tokens=(snapshot.values.get("user_preferences") or {}).get("max_tokens"),
            ),
        )

    resume_value = {
        "decision": req.decision,
        "revision_notes": req.revision_notes,
    }

    try:
        final_state = await compiled_graph.ainvoke(Command(resume=resume_value), config)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc) or "Approval failed")

    interrupts = final_state.get("__interrupt__", []) if isinstance(final_state, dict) else []
    approval_required = bool(interrupts)
    response_text = (
        (final_state or {}).get("final_response")
        or ((final_state or {}).get("draft_output") or {}).get("text", "")
    )
    approval_payload = None
    if approval_required:
        interrupt_value = interrupts[0].value if hasattr(interrupts[0], "value") else {}
        approval_payload = {
            **(interrupt_value or (final_state or {}).get("approval_payload") or {}),
            "workflow_id": workflow_id,
            "conversation_id": req.conversation_id,
            "draft": response_text,
        }
        status = "approval_pending"
    else:
        status = (final_state or {}).get("approval_status") or "rejected"
        if status not in ("approved", "rejected"):
            raise HTTPException(status_code=409, detail="Workflow did not reach a final decision.")

    return ApproveResponseAPI(
        response=response_text,
        conversation_id=req.conversation_id,
        workflow_id=workflow_id,
        status=status,
        approval_required=approval_required,
        approval_payload=approval_payload,
    )


@router.get("/api/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    user: Annotated[User, Depends(get_current_user)],
    search: str | None = None,
):
    memory = MemoryManager()
    try:
        rows = memory.list_conversations(user.id, limit=50)
        results = [
            ConversationSummary(
                id=r.id,
                title=r.title,
                updated_at=r.updated_at,
                conversation_type=r.conversation_type or "conversation",
            )
            for r in rows
        ]
        if search:
            term = search.lower()
            results = [
                r for r in results if term in r.title.lower()
            ]
        return results
    finally:
        memory.close()


@router.get("/api/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    user: Annotated[User, Depends(get_current_user)],
):
    memory = MemoryManager()
    try:
        conv = memory.get_conversation(conversation_id, user.id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {
            "id": conv.id,
            "title": conv.title,
            "conversation_type": conv.conversation_type or "conversation",
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
        }
    finally:
        memory.close()


@router.patch("/api/conversations/{conversation_id}", response_model=ConversationSummary)
async def update_conversation(
    conversation_id: str,
    req: ConversationUpdate,
    user: Annotated[User, Depends(get_current_user)],
):
    """Rename a conversation. Title changes are scoped to the authenticated user."""
    memory = MemoryManager()
    try:
        conv = memory.get_conversation(conversation_id, user.id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
        conv.title = req.title.strip()
        memory.db.commit()
        memory.db.refresh(conv)
        return ConversationSummary(
            id=conv.id,
            title=conv.title,
            updated_at=conv.updated_at,
        )
    finally:
        memory.close()


@router.get("/api/models")
async def list_models(user: Annotated[User, Depends(get_current_user)]):
    """Return the administrator-configured model allowlist.

    The provider cannot reliably enumerate models dynamically without an API key,
    so a documented allowlist is the source of truth. The client must not claim
    a model is available merely because its name appears here; the backend
    validates the selection at generation time.
    """
    model_names = {"gpt-4o-mini": "GPT-4o Mini", "gpt-4o": "GPT-4o"}
    allowlist = [
        {"id": model_id, "name": model_names[model_id], "default": model_id == settings.default_model}
        for model_id in ALLOWED_MODEL_IDS
    ]
    return {"models": allowlist, "default": settings.default_model}


@router.get("/api/settings", response_model=UserSettingsResponse)
async def get_settings(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Retrieve the authenticated user's persisted AI settings."""
    memory = MemoryManager(db=db)
    try:
        return UserSettingsResponse(**memory.get_ai_settings(user.id))
    finally:
        memory.close()


@router.put("/api/settings", response_model=UserSettingsResponse)
async def update_settings(
    req: UserSettingsUpdate,
    user: Annotated[User, Depends(require_authenticated_csrf)],
    db: Annotated[Session, Depends(get_db)],
):
    """Update the authenticated user's persisted AI settings."""
    memory = MemoryManager(db=db)
    try:
        updated = memory.update_ai_settings(
            user.id,
            default_model=req.default_model,
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
        return UserSettingsResponse(**updated)
    finally:
        memory.close()


@router.get("/api/conversations/{conversation_id}/messages")
async def get_messages(
    conversation_id: str,
    user: Annotated[User, Depends(get_current_user)],
):
    memory = MemoryManager()
    try:
        if memory.get_conversation(conversation_id, user.id) is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        msgs = memory.get_messages(conversation_id, user.id)
        tool_records = memory.get_tool_executions(conversation_id, user.id)
        tools_by_message: dict[str, list[dict[str, Any]]] = {}
        for record in tool_records:
            if not record.message_id:
                continue
            tools_by_message.setdefault(record.message_id, []).append({
                "tool_name": record.tool_name,
                "status": record.status,
                "arguments": sanitize_tool_payload(_load_json_object(record.input_json)),
                "result": sanitize_tool_payload(_load_json_object(record.output_json)),
                "error": record.error,
            })
        return [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "tool_calls": tools_by_message.get(m.id, []),
            }
            for m in msgs
        ]
    finally:
        memory.close()


@router.get(
    "/api/conversations/{conversation_id}/tool-results",
    response_model=list[ToolExecutionRecord],
)
async def get_tool_results(
    conversation_id: str,
    user: Annotated[User, Depends(get_current_user)],
):
    """Return the authenticated user's durable tool results for a conversation."""
    memory = MemoryManager()
    try:
        if memory.get_conversation(conversation_id, user.id) is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        records = memory.get_tool_executions(conversation_id, user.id)
        return [
            ToolExecutionRecord(
                id=record.id,
                tool_name=record.tool_name,
                status=record.status or "completed",
                input=sanitize_tool_payload(_load_json_object(record.input_json)),
                output=sanitize_tool_payload(_load_json_object(record.output_json)),
                error=record.error,
                message_id=record.message_id,
                workflow_id=record.workflow_id,
                created_at=record.created_at,
            )
            for record in records
        ]
    finally:
        memory.close()


@router.get("/api/token-usage", response_model=TokenUsageSummary)
async def token_usage(user: Annotated[User, Depends(get_current_user)]):
    # Lightweight summary from SQLAlchemy directly
    db = SessionLocal()
    try:
        rows = (
            db.query(TokenUsageLog)
            .join(Conversation, TokenUsageLog.conversation_id == Conversation.id)
            .filter(Conversation.user_id == user.id)
            .all()
        )
        total_in = sum(r.input_tokens for r in rows)
        total_out = sum(r.output_tokens for r in rows)
        total = sum(r.total_tokens for r in rows)
        cost = sum(r.estimated_cost_usd for r in rows) / 1_000_000  # micros -> dollars
        return TokenUsageSummary(
            total_calls=len(rows),
            total_input_tokens=total_in,
            total_output_tokens=total_out,
            total_tokens=total,
            estimated_cost_usd=round(cost, 6),
        )
    finally:
        db.close()


@router.get("/api/dashboard/stats", response_model=DashboardStats)
async def dashboard_stats(
    user: Annotated[User, Depends(get_current_user)],
):
    """Real per-user dashboard statistics derived from durable records.

    Every count is scoped to the authenticated user's own conversations and
    tool executions. Demonstration examples that were never saved as user
    records are never counted.
    """
    db = SessionLocal()
    try:
        conversations = (
            db.query(Conversation)
            .filter(Conversation.user_id == user.id)
            .filter(Conversation.conversation_type == "conversation")
            .count()
        )
        job_analyses = (
            db.query(Conversation.id)
            .distinct()
            .join(ToolExecution, ToolExecution.conversation_id == Conversation.id)
            .filter(
                Conversation.user_id == user.id,
                ToolExecution.tool_name == "analyze_job_description",
            )
            .count()
        )
        roadmaps = (
            db.query(Conversation.id)
            .distinct()
            .filter(Conversation.user_id == user.id)
            .filter(Conversation.conversation_type == "roadmap")
            .count()
        )
        return DashboardStats(
            conversations=conversations,
            job_analyses=job_analyses,
            roadmaps=roadmaps,
        )
    finally:
        db.close()


async def _security_headers(request: Request, call_next):
    """Add defensive security headers to every response."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Referrer-Policy", "strict-origin-when-cross-origin"
    )
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none';",
    )
    if settings.app_env.lower() == "production":
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
    return response


def _validate_production_config() -> None:
    """Fail fast in production when required secrets or settings are missing."""
    if settings.app_env.lower() != "production":
        return
    missing = []
    if not settings.openai_api_key:
        missing.append("OPENAI_API_KEY")
    # Reject wildcard CORS origins in production.
    origins = [
        origin.strip()
        for origin in settings.frontend_origins.split(",")
        if origin.strip()
    ]
    if "*" in origins:
        missing.append("FRONTEND_ORIGINS (wildcard '*' not allowed in production)")
    # Production requires explicitly configured trusted hosts.
    trusted_hosts = [
        h.strip() for h in settings.trusted_hosts.split(",") if h.strip()
    ]
    if not trusted_hosts:
        missing.append("TRUSTED_HOSTS (required in production)")
    if missing:
        raise RuntimeError(
            "Production configuration is incomplete: missing required secret(s): "
            + ", ".join(missing)
        )


def create_app() -> FastAPI:
    """Build an application instance with its own lifespan-managed graph pair."""
    docs_url = None if settings.app_env.lower() == "production" else "/docs"
    redoc_url = None if settings.app_env.lower() == "production" else "/redoc"
    openapi_url = None if settings.app_env.lower() == "production" else "/openapi.json"
    application = FastAPI(
        title="CareerCompass AI",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
    )
    _validate_production_config()
    setup_logging(settings.log_level)
    application.state.database_engine = engine

    # Host-header validation.  In production only configured trusted hosts are
    # accepted; in development localhost is allowed.
    trusted_hosts = [
        h.strip() for h in settings.trusted_hosts.split(",") if h.strip()
    ]
    if settings.app_env.lower() != "production" and not trusted_hosts:
        trusted_hosts = ["*"]
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=trusted_hosts)

    application.add_middleware(
        RequestBodyLimitMiddleware,
        max_bytes=settings.max_request_body_bytes,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            origin.strip() for origin in settings.frontend_origins.split(",") if origin.strip()
        ],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Authorization"],
    )
    application.middleware("http")(_security_headers)
    application.include_router(auth_router)
    application.include_router(router)
    return application


app = create_app()
