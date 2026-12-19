"""SQLAlchemy ORM models for persistence."""

from uuid import uuid4

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from career_compass.db.session import Base


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    title = Column(String, nullable=False, default="New Conversation")
    conversation_type = Column(
        String, nullable=False, default="conversation", index=True
    )  # "conversation" | "roadmap"
    user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")
    tool_executions = relationship("ToolExecution", back_populates="conversation", cascade="all, delete-orphan")
    token_usage = relationship("TokenUsageLog", back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    role = Column(String, nullable=False)  # "user" | "assistant" | "system"
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    conversation = relationship("Conversation", back_populates="messages")


class ToolExecution(Base):
    __tablename__ = "tool_executions"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    message_id = Column(String, ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, index=True)
    workflow_id = Column(String, nullable=True, index=True)
    execution_key = Column(String, nullable=True, index=True)
    tool_name = Column(String, nullable=False)
    status = Column(String, nullable=False, default="completed")
    input_json = Column(Text, nullable=False)
    output_json = Column(Text, nullable=False)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    conversation = relationship("Conversation", back_populates="tool_executions")

    __table_args__ = (
        UniqueConstraint("user_id", "execution_key", name="uq_tool_executions_user_execution_key"),
    )


class TokenUsageLog(Base):
    __tablename__ = "token_usage_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True)
    model = Column(String, nullable=False)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Integer, nullable=False, default=0)  # stored as micros (int)
    operation_tag = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    conversation = relationship("Conversation", back_populates="token_usage")


class UserPreference(Base):
    __tablename__ = "user_preferences"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    key = Column(String, nullable=False, index=True)
    value_json = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "key", name="uq_user_preferences_user_key"),
    )


class ConversationThread(Base):
    """Durable mapping from a user conversation to its LangGraph checkpoint thread IDs.

    Each chat/workflow run for a conversation creates a distinct LangGraph
    thread_id (`f"{user_id}:{workflow_id}"`) whose checkpoints are stored in the
    separate LangGraph checkpoint SQLite database. This table lets conversation
    deletion remove exactly that conversation's checkpoints - and no other
    user's or conversation's data.
    """

    __tablename__ = "conversation_threads"

    conversation_id = Column(
        String,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    thread_id = Column(String, nullable=False, index=True)
    user_id = Column(
        String,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class RoadmapProvenanceRecord(Base):
    __tablename__ = "roadmap_provenance"

    token_hash = Column(String(64), primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(
        String,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_id = Column(String, nullable=False, index=True)
    execution_id = Column(String, nullable=False, index=True)
    job_analysis_json = Column(Text, nullable=False)
    skills_gap_json = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    consumed_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    username = Column(String(64), nullable=False, unique=True, index=True)
    password_hash = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "user_sessions"

    # Store only the digest of the opaque cookie credential.
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    csrf_token_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="sessions")


class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"

    # The key is a digest of endpoint + account/IP; raw identifiers are not stored.
    bucket_key = Column(String(64), primary_key=True)
    window_id = Column(Integer, nullable=False)
    request_count = Column(Integer, nullable=False)
    last_seen_epoch = Column(Integer, nullable=False)


class DailyUserUsage(Base):
    __tablename__ = "daily_user_usage"

    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    usage_date = Column(Date, primary_key=True)
    request_count = Column(Integer, nullable=False, default=0)
    estimated_tokens = Column(Integer, nullable=False, default=0)
