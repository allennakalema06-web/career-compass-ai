"""Short-term and long-term memory management.

Short-term: conversation message history loaded into the LangGraph thread state
via the SQLite checkpointer.
Long-term: durable user preferences and conversation archive in SQLAlchemy.
"""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_compass.config import settings
from career_compass.db.models import (
    Conversation,
    ConversationThread,
    Message,
    ToolExecution,
    UserPreference,
)
from career_compass.db.session import SessionLocal, engine_for_path
from career_compass.schemas.api import (
    ALLOWED_MODEL_IDS,
    MAX_MAX_TOKENS,
    MAX_TEMPERATURE,
    MIN_MAX_TOKENS,
    MIN_TEMPERATURE,
)

AI_SETTINGS_PREFERENCE_KEY = "ai_settings"


class MemoryManager:
    def __init__(self, db: Session | None = None, db_path: str | None = None) -> None:
        if db is not None:
            self.db = db
            self._owns_db = False
        elif db_path is not None:
            SessionFactory = engine_for_path(db_path)
            self.db = SessionFactory()
            self._owns_db = True
        else:
            self.db = SessionLocal()
            self._owns_db = True

    def create_conversation(
        self,
        user_id: str,
        title: str = "New Conversation",
        conversation_type: str = "conversation",
    ) -> str:
        now = datetime.now(UTC)
        conv = Conversation(
            user_id=user_id,
            title=title,
            conversation_type=conversation_type,
            created_at=now,
            updated_at=now,
        )
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        return conv.id

    def get_conversation(self, conversation_id: str, user_id: str) -> Conversation | None:
        return (
            self.db.query(Conversation)
            .filter(Conversation.id == conversation_id, Conversation.user_id == user_id)
            .first()
        )

    def list_conversations(self, user_id: str, limit: int = 50):
        return (
            self.db.query(Conversation)
            .filter(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .all()
        )

    def save_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        user_id: str,
    ) -> str:
        if self.get_conversation(conversation_id, user_id) is None:
            raise ValueError("Conversation not found")
        msg = Message(conversation_id=conversation_id, role=role, content=content)
        self.db.add(msg)
        self.db.commit()
        self.db.refresh(msg)
        return msg.id

    def get_messages(self, conversation_id: str, user_id: str) -> list[Message]:
        return (
            self.db.query(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .filter(
                Message.conversation_id == conversation_id,
                Conversation.user_id == user_id,
            )
            .order_by(Message.created_at.asc())
            .all()
        )

    def save_tool_execution(
        self,
        *,
        user_id: str,
        conversation_id: str,
        tool_name: str,
        status: str,
        input_json: str,
        output_json: str,
        workflow_id: str | None = None,
        message_id: str | None = None,
        error: str | None = None,
        execution_key: str | None = None,
    ) -> ToolExecution | None:
        """Persist one tool execution once for a given user and workflow step.

        The (user_id, execution_key) uniqueness constraint makes retries,
        stream replays, and history restoration idempotent. Legacy rows without
        an owner are never reclaimed by an authenticated user.
        """
        if not user_id:
            return None
        key = execution_key or f"{user_id}:{workflow_id or ''}:{tool_name}"
        existing = (
            self.db.query(ToolExecution)
            .filter(
                ToolExecution.user_id == user_id,
                ToolExecution.execution_key == key,
            )
            .first()
        )
        if existing is not None:
            return existing

        record = ToolExecution(
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=message_id,
            workflow_id=workflow_id,
            execution_key=key,
            tool_name=tool_name,
            status=status,
            input_json=input_json,
            output_json=output_json,
            error=error,
        )
        self.db.add(record)
        try:
            self.db.commit()
            self.db.refresh(record)
            return record
        except IntegrityError:
            self.db.rollback()
            return (
                self.db.query(ToolExecution)
                .filter(
                    ToolExecution.user_id == user_id,
                    ToolExecution.execution_key == key,
                )
                .first()
            )

    def get_tool_executions(
        self, conversation_id: str, user_id: str
    ) -> list[ToolExecution]:
        """Return only the authenticated user's durable tool executions."""
        return (
            self.db.query(ToolExecution)
            .join(Conversation, ToolExecution.conversation_id == Conversation.id)
            .filter(
                ToolExecution.conversation_id == conversation_id,
                ToolExecution.user_id == user_id,
                Conversation.user_id == user_id,
            )
            .order_by(ToolExecution.created_at.asc(), ToolExecution.id.asc())
            .all()
        )

    def _preference_query(self, key: str, user_id: str | None = None):
        query = self.db.query(UserPreference).filter(UserPreference.key == key)
        if user_id is None:
            return query.filter(UserPreference.user_id.is_(None))
        return query.filter(UserPreference.user_id == user_id)

    def get_preference(self, key: str, user_id: str | None = None) -> Any:
        row = self._preference_query(key, user_id=user_id).first()
        if not row:
            return None
        try:
            return json.loads(row.value_json)
        except json.JSONDecodeError:
            return row.value_json

    def set_preference(self, key: str, value: Any, user_id: str | None = None) -> None:
        row = self._preference_query(key, user_id=user_id).first()
        value_json = json.dumps(value)
        if row:
            row.value_json = value_json
        else:
            row = UserPreference(user_id=user_id, key=key, value_json=value_json)
            self.db.add(row)
        self.db.commit()

    def get_stored_ai_settings(self, user_id: str) -> dict[str, Any] | None:
        """Load persisted AI settings for an authenticated user, or None if unset."""
        if not user_id:
            raise ValueError("user_id is required")
        raw = self.get_preference(AI_SETTINGS_PREFERENCE_KEY, user_id=user_id)
        if not isinstance(raw, dict):
            return None
        model = raw.get("default_model")
        if model not in ALLOWED_MODEL_IDS:
            model = settings.default_model
        temp = raw.get("temperature")
        if (
            isinstance(temp, bool)
            or not isinstance(temp, (int, float))
            or not (MIN_TEMPERATURE <= float(temp) <= MAX_TEMPERATURE)
        ):
            temp = settings.default_temperature
        else:
            temp = float(temp)
        max_tokens = raw.get("max_tokens")
        if (
            isinstance(max_tokens, bool)
            or not isinstance(max_tokens, int)
            or max_tokens < MIN_MAX_TOKENS
            or max_tokens > MAX_MAX_TOKENS
        ):
            max_tokens = settings.default_max_tokens
        return {
            "default_model": model,
            "temperature": temp,
            "max_tokens": max_tokens,
        }

    def get_ai_settings(self, user_id: str) -> dict[str, Any]:
        """Return effective AI settings for an authenticated user with defaults."""
        stored = self.get_stored_ai_settings(user_id)
        if stored is not None:
            return stored
        return {
            "default_model": settings.default_model,
            "temperature": settings.default_temperature,
            "max_tokens": settings.default_max_tokens,
        }

    def update_ai_settings(
        self,
        user_id: str,
        *,
        default_model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Persist validated AI settings scoped to the authenticated user."""
        if not user_id:
            raise ValueError("user_id is required")
        current = self.get_ai_settings(user_id)
        updated = {
            "default_model": default_model if default_model is not None else current["default_model"],
            "temperature": float(temperature) if temperature is not None else current["temperature"],
            "max_tokens": int(max_tokens) if max_tokens is not None else current["max_tokens"],
        }
        self.set_preference(AI_SETTINGS_PREFERENCE_KEY, updated, user_id=user_id)
        return updated

    def delete_conversation(self, conversation_id: str, user_id: str) -> bool:
        conv = self.get_conversation(conversation_id, user_id)
        if not conv:
            return False
        self.db.delete(conv)
        self.db.commit()
        return True

    def record_conversation_thread(self, conversation_id: str, thread_id: str, user_id: str) -> None:
        """Record that a conversation uses a LangGraph checkpoint thread (idempotent)."""
        try:
            self.db.add(
                ConversationThread(
                    conversation_id=conversation_id,
                    thread_id=thread_id,
                    user_id=user_id,
                )
            )
            self.db.commit()
        except IntegrityError:
            self.db.rollback()

    def get_conversation_threads(self, conversation_id: str, user_id: str) -> list[str]:
        """Return every checkpoint thread ID mapped to a user's conversation."""
        rows = (
            self.db.query(ConversationThread.thread_id)
            .filter(
                ConversationThread.conversation_id == conversation_id,
                ConversationThread.user_id == user_id,
            )
            .all()
        )
        return [row[0] for row in rows]

    def delete_conversation_threads(self, conversation_id: str, user_id: str) -> int:
        """Remove thread mappings for a user's conversation. Returns rows deleted."""
        deleted = (
            self.db.query(ConversationThread)
            .filter(
                ConversationThread.conversation_id == conversation_id,
                ConversationThread.user_id == user_id,
            )
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return deleted

    def close(self) -> None:
        if self._owns_db:
            self.db.close()
