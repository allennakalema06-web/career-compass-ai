"""SQLAlchemy ORM models for persistence."""

from uuid import uuid4

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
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


# ---------------------------------------------------------------------------
# Structured global occupational knowledge base.
#
# These tables hold the authoritative occupational / skills / education
# reference data (ISCO-08, ESCO, O*NET, ISCED, ILOSTAT, World Bank) that the
# RAG layer and career tools can join against.  Source identifiers and original
# classification codes are preserved verbatim; mappings between classifications
# are many-to-many and marked with an evidence level so uncertain equivalences
# are never presented as exact.
# ---------------------------------------------------------------------------


class DatasetVersion(Base):
    """A snapshot of one external data source (publication, version, licence)."""

    __tablename__ = "dataset_versions"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    source_organization = Column(String, nullable=False, index=True)  # ILO, EC, USDOL, UNESCO, World Bank
    dataset_name = Column(String, nullable=False)                     # ISCO-08, ESCO, O*NET, ISCED, ILOSTAT, GJID
    version = Column(String, nullable=False)                          # e.g. "2008", "31.1", "2024"
    publication_date = Column(Date, nullable=True)
    license = Column(String, nullable=False)
    attribution = Column(Text, nullable=True)
    source_url = Column(String, nullable=True)
    checksum = Column(String, nullable=True)                          # SHA-256 of the source payload
    row_count = Column(Integer, nullable=True, default=0)
    retrieved_at = Column(DateTime(timezone=True), server_default=func.now())
    status = Column(String, nullable=False, default="ingested")       # ingested | stale | failed

    occupations = relationship("Occupation", back_populates="dataset_version")
    skills = relationship("Skill", back_populates="dataset_version")
    qualifications = relationship("Qualification", back_populates="dataset_version")


class Occupation(Base):
    """One occupation, keyed by its original classification codes."""

    __tablename__ = "occupations"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    isco_code = Column(String, nullable=True, index=True)             # ISCO-08 4-digit code
    esco_code = Column(String, nullable=True, index=True)             # ESCO occupation URI code
    onet_code = Column(String, nullable=True, index=True)             # O*NET SOC code
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    major_group = Column(String, nullable=True, index=True)
    submajor_group = Column(String, nullable=True)
    minor_group = Column(String, nullable=True)
    unit_group = Column(String, nullable=True)
    sector = Column(String, nullable=True, index=True)                # broad occupational sector
    country_coverage = Column(String, nullable=True, index=True)      # "global" or ISO-3166 alpha-3
    is_regulated = Column(Integer, nullable=False, default=0)         # 0/1 boolean
    license_required = Column(Text, nullable=True)
    dataset_version_id = Column(String, ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    dataset_version = relationship("DatasetVersion", back_populates="occupations")
    skill_links = relationship("OccupationSkill", back_populates="occupation", cascade="all, delete-orphan")
    country_mappings = relationship("OccupationCountryMapping", back_populates="occupation", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("isco_code", "esco_code", "onet_code", name="uq_occupation_codes"),
    )


class Skill(Base):
    """One skill / competency / knowledge area."""

    __tablename__ = "skills"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    esco_skill_code = Column(String, nullable=True, index=True)
    onet_skill_code = Column(String, nullable=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    skill_type = Column(String, nullable=False, index=True)           # knowledge | skill | ability | interest
    dataset_version_id = Column(String, ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    dataset_version = relationship("DatasetVersion", back_populates="skills")
    occupation_links = relationship("OccupationSkill", back_populates="skill", cascade="all, delete-orphan")
    aliases = relationship("SkillAlias", back_populates="skill", cascade="all, delete-orphan")


class OccupationSkill(Base):
    """Many-to-many occupation <-> skill relationship with evidence."""

    __tablename__ = "occupation_skills"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    occupation_id = Column(String, ForeignKey("occupations.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id = Column(String, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True)
    relationship_type = Column(String, nullable=False, index=True)    # essential | optional | related
    evidence_level = Column(String, nullable=False, default="mapped") # verified | mapped | inferred
    source = Column(String, nullable=True)                            # which classification provided the link
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    occupation = relationship("Occupation", back_populates="skill_links")
    skill = relationship("Skill", back_populates="occupation_links")

    __table_args__ = (
        UniqueConstraint("occupation_id", "skill_id", name="uq_occupation_skill"),
    )


class SkillAlias(Base):
    """Alternative / local names for a skill (supports keyword matching)."""

    __tablename__ = "skill_aliases"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    skill_id = Column(String, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True)
    alias = Column(String, nullable=False, index=True)
    locale = Column(String, nullable=True, default="en")              # language / locale of the alias

    skill = relationship("Skill", back_populates="aliases")

    __table_args__ = (
        UniqueConstraint("skill_id", "alias", "locale", name="uq_skill_alias"),
    )


class Qualification(Base):
    """Education / qualification classification (ISCED-aligned)."""

    __tablename__ = "qualifications"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    isced_code = Column(String, nullable=True, index=True)            # ISCED 2011 code
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    level = Column(String, nullable=True, index=True)                 # broad ISCED level
    dataset_version_id = Column(String, ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    dataset_version = relationship("DatasetVersion", back_populates="qualifications")


class OccupationCountryMapping(Base):
    """Country-specific localisation of an occupation (title, code, demand)."""

    __tablename__ = "occupation_country_mappings"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    occupation_id = Column(String, ForeignKey("occupations.id", ondelete="CASCADE"), nullable=False, index=True)
    country_code = Column(String, nullable=False, index=True)         # ISO-3166 alpha-3
    local_title = Column(String, nullable=True)
    local_code = Column(String, nullable=True)                        # national occupation code
    source = Column(String, nullable=True)                            # national statistical office, etc.
    demand_level = Column(String, nullable=True)                      # high | medium | low | unknown
    salary_median_usd = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    occupation = relationship("Occupation", back_populates="country_mappings")

    __table_args__ = (
        UniqueConstraint("occupation_id", "country_code", name="uq_occupation_country"),
    )


class LabourMarketIndicator(Base):
    """Country-level labour-market statistic (ILOSTAT / World Bank)."""

    __tablename__ = "labour_market_indicators"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    country_code = Column(String, nullable=False, index=True)         # ISO-3166 alpha-3
    indicator_name = Column(String, nullable=False, index=True)
    value = Column(Float, nullable=False)
    year = Column(Integer, nullable=True, index=True)
    source = Column(String, nullable=True)                            # ILOSTAT | World Bank GJID
    dataset_version_id = Column(String, ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
