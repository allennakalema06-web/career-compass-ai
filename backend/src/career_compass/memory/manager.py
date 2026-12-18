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

from career_compass.db.models import (
    Conversation,
    ConversationThread,
    Message,
    UserPreference,
)
from career_compass.db.session import SessionLocal, engine_for_path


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

    def get_preference(self, key: str) -> str | None:
        row = self.db.query(UserPreference).filter(UserPreference.key == key).first()
        if not row:
            return None
        try:
            return json.loads(row.value_json)
        except json.JSONDecodeError:
            return row.value_json

    def set_preference(self, key: str, value: Any) -> None:
        row = self.db.query(UserPreference).filter(UserPreference.key == key).first()
        value_json = json.dumps(value)
        if row:
            row.value_json = value_json
        else:
            row = UserPreference(key=key, value_json=value_json)
            self.db.add(row)
        self.db.commit()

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
