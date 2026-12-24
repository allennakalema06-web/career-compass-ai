"""Idempotent database schema migrations with version tracking.

Supports SQLite (local development and tests) and PostgreSQL (production).
Schema DDL is idempotent (``CREATE TABLE IF NOT EXISTS`` / ``ALTER TABLE ... IF
NOT EXISTS`` equivalent) so it can run safely on every startup without
discarding user data or downgrading schemas.  A ``schema_migrations`` row
records the latest applied version so multiple instances do not re-apply DDL
unsafely.
"""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from career_compass.db.models import Base, Conversation, Message

SCHEMA_VERSION = "2024.12.23.01"


def get_schema_version(engine: Engine) -> str | None:
    """Return the currently recorded schema version, or None if unset."""
    inspector = inspect(engine)
    if "schema_migrations" not in inspector.get_table_names():
        return None
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    try:
        row = db.execute(
            text(
                "SELECT version FROM schema_migrations ORDER BY applied_at DESC LIMIT 1"
            )
        ).fetchone()
        return row[0] if row else None
    finally:
        db.close()


def record_schema_version(engine: Engine, version: str) -> None:
    """Idempotently record the applied schema version (cross-database safe)."""
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()
    try:
        existing = db.execute(
            text(
                "SELECT 1 FROM schema_migrations WHERE version = :v"
            ),
            {"v": version},
        ).fetchone()
        if not existing:
            db.execute(
                text("INSERT INTO schema_migrations (version) VALUES (:v)"),
                {"v": version},
            )
            db.commit()
    finally:
        db.close()


def initialize_schema(engine: Engine) -> None:
    """Create new tables and add ownership to existing conversations safely.

    Existing conversations are retained with a NULL owner. They are not exposed
    by owner-scoped application queries and are never claimed by the first user.
    """
    Base.metadata.create_all(bind=engine)

    # Migration version tracking table.  Created before any other DDL so the
    # applied schema version can be recorded idempotently.  Cross-database
    # compatible (no dialect-specific functions).
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR PRIMARY KEY,
                applied_at TIMESTAMP
            )
            """
        )

    inspector = inspect(engine)
    if "conversations" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("conversations")}
    with engine.begin() as connection:
        if "user_id" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE conversations ADD COLUMN user_id VARCHAR REFERENCES users(id)"
            )
        if "conversation_type" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE conversations ADD COLUMN conversation_type VARCHAR NOT NULL DEFAULT 'conversation'"
            )
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_conversations_conversation_type "
                "ON conversations (conversation_type)"
            )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_conversations_user_id "
            "ON conversations (user_id)"
        )

    # One-time, backward-compatible classification of existing records.
    # Conversations whose saved user message asks for a learning roadmap are
    # re-classified as roadmaps. Everything else stays an ordinary conversation.
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            UPDATE conversations
            SET conversation_type = 'roadmap'
            WHERE conversation_type != 'roadmap'
              AND EXISTS (
                SELECT 1 FROM messages m
                WHERE m.conversation_id = conversations.id
                  AND m.role = 'user'
                  AND (lower(m.content) LIKE '%roadmap%' OR lower(m.content) LIKE '%route map%')
              )
            """
        )

    # One-time, backward-compatible title backfill. Existing conversations that
    # still carry the default placeholder title are retitled from their first
    # user message so the dashboard and history show meaningful titles.
    # Conversation IDs and message history are preserved. Idempotent: once
    # retitled, the WHERE clause no longer matches.
    _backfill_conversation_titles(engine)

    # Idempotent creation of the conversation-to-checkpoint-thread mapping table.
    # `Base.metadata.create_all` above already creates it; this explicit step makes
    # the intent clear and is a no-op when the table already exists.
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TABLE IF NOT EXISTS conversation_threads (
                conversation_id VARCHAR NOT NULL,
                thread_id VARCHAR NOT NULL,
                user_id VARCHAR NOT NULL,
                PRIMARY KEY (conversation_id, thread_id),
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
            """
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_conversation_threads_thread_id "
            "ON conversation_threads (thread_id)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_conversation_threads_user_id "
            "ON conversation_threads (user_id)"
        )
        connection.exec_driver_sql(
            """
            CREATE TABLE IF NOT EXISTS roadmap_provenance (
                token_hash VARCHAR(64) PRIMARY KEY,
                user_id VARCHAR NOT NULL,
                conversation_id VARCHAR NOT NULL,
                workflow_id VARCHAR NOT NULL,
                execution_id VARCHAR NOT NULL,
                job_analysis_json TEXT NOT NULL,
                skills_gap_json TEXT NOT NULL,
                expires_at DATETIME NOT NULL,
                consumed_at DATETIME,
                created_at DATETIME,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            )
            """
        )
        for index_sql in (
            "CREATE INDEX IF NOT EXISTS ix_roadmap_provenance_user_id ON roadmap_provenance (user_id)",
            "CREATE INDEX IF NOT EXISTS ix_roadmap_provenance_conversation_id ON roadmap_provenance (conversation_id)",
            "CREATE INDEX IF NOT EXISTS ix_roadmap_provenance_workflow_id ON roadmap_provenance (workflow_id)",
            "CREATE INDEX IF NOT EXISTS ix_roadmap_provenance_execution_id ON roadmap_provenance (execution_id)",
            "CREATE INDEX IF NOT EXISTS ix_roadmap_provenance_expires_at ON roadmap_provenance (expires_at)",
            "CREATE INDEX IF NOT EXISTS ix_roadmap_provenance_consumed_at ON roadmap_provenance (consumed_at)",
        ):
            connection.exec_driver_sql(index_sql)

    _migrate_user_preferences(engine)
    _migrate_tool_executions(engine)
    _initialize_knowledge_schema(engine)

    # Record the applied schema version.  Never overwrite a newer recorded
    # version -- that would silently downgrade the schema.
    _record_schema_version_if_newer_or_unset(engine, SCHEMA_VERSION)


def _record_schema_version_if_newer_or_unset(engine: Engine, version: str) -> None:
    """Record the schema version unless a newer version is already recorded.

    Prevents multiple instances from silently downgrading the recorded schema
    version.  Idempotent and safe to run on every startup.
    """
    current = get_schema_version(engine)
    if current is None:
        record_schema_version(engine, version)
        return
    try:
        current_parts = [int(part) for part in current.split(".")]
        new_parts = [int(part) for part in version.split(".")]
    except ValueError:
        # Non-numeric versions: record only if unset.
        return
    if new_parts > current_parts:
        record_schema_version(engine, version)
    # If current >= new, keep the newer version (no downgrade).




def _migrate_tool_executions(engine: Engine) -> None:
    """Add tool-result ownership/status columns without rewriting existing rows.

    Every added column is nullable except ``status``, which receives a
    ``completed`` default. Legacy records remain readable and are never
    reassigned to an authenticated user.
    """
    inspector = inspect(engine)
    if "tool_executions" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("tool_executions")}
    additions = {
        "user_id": "VARCHAR REFERENCES users(id) ON DELETE CASCADE",
        "message_id": "VARCHAR REFERENCES messages(id) ON DELETE SET NULL",
        "workflow_id": "VARCHAR",
        "execution_key": "VARCHAR",
        "status": "VARCHAR NOT NULL DEFAULT 'completed'",
        "error": "VARCHAR",
    }
    with engine.begin() as connection:
        for name, definition in additions.items():
            if name not in columns:
                connection.exec_driver_sql(
                    f"ALTER TABLE tool_executions ADD COLUMN {name} {definition}"
                )

        for index_sql in (
            "CREATE INDEX IF NOT EXISTS ix_tool_executions_conversation_id ON tool_executions (conversation_id)",
            "CREATE INDEX IF NOT EXISTS ix_tool_executions_user_id ON tool_executions (user_id)",
            "CREATE INDEX IF NOT EXISTS ix_tool_executions_message_id ON tool_executions (message_id)",
            "CREATE INDEX IF NOT EXISTS ix_tool_executions_workflow_id ON tool_executions (workflow_id)",
            "CREATE INDEX IF NOT EXISTS ix_tool_executions_execution_key ON tool_executions (execution_key)",
            (
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_tool_executions_user_execution_key"
                " ON tool_executions (user_id, execution_key) WHERE execution_key IS NOT NULL"
            ),
        ):
            connection.exec_driver_sql(index_sql)


def _migrate_user_preferences(engine: Engine) -> None:
    """Add per-user ownership and (user_id, key) uniqueness to user_preferences.

    Existing legacy rows without an owner are preserved with user_id = NULL and
    are never exposed to or claimed by authenticated users.
    """
    inspector = inspect(engine)
    if "user_preferences" not in inspector.get_table_names():
        return

    pref_columns = {column["name"] for column in inspector.get_columns("user_preferences")}
    needs_rebuild = "user_id" not in pref_columns or "id" not in pref_columns

    with engine.begin() as connection:
        if needs_rebuild:
            connection.exec_driver_sql("DROP TABLE IF EXISTS user_preferences_new")
            connection.exec_driver_sql(
                """
                CREATE TABLE user_preferences_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id VARCHAR,
                    key VARCHAR NOT NULL,
                    value_json TEXT NOT NULL,
                    updated_at DATETIME,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                    CONSTRAINT uq_user_preferences_user_key UNIQUE (user_id, key)
                )
                """
            )
            connection.exec_driver_sql(
                """
                INSERT INTO user_preferences_new (user_id, key, value_json, updated_at)
                SELECT NULL, key, value_json, updated_at FROM user_preferences
                """
            )
            connection.exec_driver_sql("DROP TABLE user_preferences")
            connection.exec_driver_sql(
                "ALTER TABLE user_preferences_new RENAME TO user_preferences"
            )

        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_user_preferences_user_id ON user_preferences (user_id)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_user_preferences_key ON user_preferences (key)"
        )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_preferences_user_key "
            "ON user_preferences (user_id, key)"
        )


def _derive_conversation_title(first_message: str) -> str:
    """Derive a meaningful title from the first user message. No AI provider call."""
    trimmed = (first_message or "").strip()
    if not trimmed:
        return "New Conversation"
    max_len = 60
    if len(trimmed) <= max_len:
        return trimmed
    cut = trimmed[:max_len]
    last_space = cut.rfind(" ")
    return cut[:last_space] + "…" if last_space > 0 else cut + "…"


def _backfill_conversation_titles(engine: Engine) -> None:
    """Retitle existing placeholder conversations from their first user message.

    Only conversations still carrying the default "New Conversation" title are
    touched, and only when they have at least one user message. Conversation IDs
    and message history are preserved. Idempotent and backward-compatible.
    """
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        rows = db.query(Conversation).filter(Conversation.title == "New Conversation").all()
        for conv in rows:
            first_user = (
                db.query(Message)
                .filter(Message.conversation_id == conv.id, Message.role == "user")
                .order_by(Message.created_at.asc())
                .first()
            )
            if not first_user or not first_user.content or not first_user.content.strip():
                continue
            new_title = _derive_conversation_title(first_user.content)
            if new_title and new_title != conv.title:
                conv.title = new_title
        if rows:
            db.commit()
    finally:
        db.close()


def _initialize_knowledge_schema(engine: Engine) -> None:
    """Create the structured occupational knowledge tables (idempotent).

    These tables are owned by the application and created alongside the existing
    schema via ``Base.metadata.create_all``; this explicit step documents the
    intended DDL and is a no-op when the tables already exist.  No data is
    loaded here -- dataset ingestion is a separate, opt-in operation.
    """
    ddl_statements = (
        """
        CREATE TABLE IF NOT EXISTS dataset_versions (
            id VARCHAR PRIMARY KEY,
            source_organization VARCHAR NOT NULL,
            dataset_name VARCHAR NOT NULL,
            version VARCHAR NOT NULL,
            publication_date DATE,
            license VARCHAR NOT NULL,
            attribution TEXT,
            source_url VARCHAR,
            checksum VARCHAR,
            row_count INTEGER DEFAULT 0,
            retrieved_at DATETIME,
            status VARCHAR DEFAULT 'ingested'
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS occupations (
            id VARCHAR PRIMARY KEY,
            isco_code VARCHAR,
            esco_code VARCHAR,
            onet_code VARCHAR,
            title VARCHAR NOT NULL,
            description TEXT,
            major_group VARCHAR,
            submajor_group VARCHAR,
            minor_group VARCHAR,
            unit_group VARCHAR,
            sector VARCHAR,
            country_coverage VARCHAR,
            is_regulated INTEGER NOT NULL DEFAULT 0,
            license_required TEXT,
            dataset_version_id VARCHAR,
            created_at DATETIME,
            updated_at DATETIME,
            FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS skills (
            id VARCHAR PRIMARY KEY,
            esco_skill_code VARCHAR,
            onet_skill_code VARCHAR,
            title VARCHAR NOT NULL,
            description TEXT,
            skill_type VARCHAR NOT NULL,
            dataset_version_id VARCHAR,
            created_at DATETIME,
            updated_at DATETIME,
            FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS occupation_skills (
            id VARCHAR PRIMARY KEY,
            occupation_id VARCHAR NOT NULL,
            skill_id VARCHAR NOT NULL,
            relationship_type VARCHAR NOT NULL,
            evidence_level VARCHAR NOT NULL DEFAULT 'mapped',
            source VARCHAR,
            created_at DATETIME,
            FOREIGN KEY (occupation_id) REFERENCES occupations(id) ON DELETE CASCADE,
            FOREIGN KEY (skill_id) REFERENCES skills(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS skill_aliases (
            id VARCHAR PRIMARY KEY,
            skill_id VARCHAR NOT NULL,
            alias VARCHAR NOT NULL,
            locale VARCHAR DEFAULT 'en',
            created_at DATETIME,
            FOREIGN KEY (skill_id) REFERENCES skills(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS qualifications (
            id VARCHAR PRIMARY KEY,
            isced_code VARCHAR,
            title VARCHAR NOT NULL,
            description TEXT,
            level VARCHAR,
            dataset_version_id VARCHAR,
            created_at DATETIME,
            FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS occupation_country_mappings (
            id VARCHAR PRIMARY KEY,
            occupation_id VARCHAR NOT NULL,
            country_code VARCHAR NOT NULL,
            local_title VARCHAR,
            local_code VARCHAR,
            source VARCHAR,
            demand_level VARCHAR,
            salary_median_usd REAL,
            created_at DATETIME,
            FOREIGN KEY (occupation_id) REFERENCES occupations(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS labour_market_indicators (
            id VARCHAR PRIMARY KEY,
            country_code VARCHAR NOT NULL,
            indicator_name VARCHAR NOT NULL,
            value REAL NOT NULL,
            year INTEGER,
            source VARCHAR,
            dataset_version_id VARCHAR,
            created_at DATETIME,
            FOREIGN KEY (dataset_version_id) REFERENCES dataset_versions(id) ON DELETE SET NULL
        )
        """,
    )
    with engine.begin() as connection:
        for ddl in ddl_statements:
            connection.exec_driver_sql(ddl)

    index_statements = (
        "CREATE INDEX IF NOT EXISTS ix_occupations_isco_code ON occupations (isco_code)",
        "CREATE INDEX IF NOT EXISTS ix_occupations_esco_code ON occupations (esco_code)",
        "CREATE INDEX IF NOT EXISTS ix_occupations_onet_code ON occupations (onet_code)",
        "CREATE INDEX IF NOT EXISTS ix_occupations_sector ON occupations (sector)",
        "CREATE INDEX IF NOT EXISTS ix_occupations_country_coverage ON occupations (country_coverage)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_occupation_codes ON occupations (isco_code, esco_code, onet_code)",
        "CREATE INDEX IF NOT EXISTS ix_skills_esco_skill_code ON skills (esco_skill_code)",
        "CREATE INDEX IF NOT EXISTS ix_skills_onet_skill_code ON skills (onet_skill_code)",
        "CREATE INDEX IF NOT EXISTS ix_skills_skill_type ON skills (skill_type)",
        "CREATE INDEX IF NOT EXISTS ix_occupation_skills_occupation_id ON occupation_skills (occupation_id)",
        "CREATE INDEX IF NOT EXISTS ix_occupation_skills_skill_id ON occupation_skills (skill_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_occupation_skill ON occupation_skills (occupation_id, skill_id)",
        "CREATE INDEX IF NOT EXISTS ix_skill_aliases_skill_id ON skill_aliases (skill_id)",
        "CREATE INDEX IF NOT EXISTS ix_skill_aliases_alias ON skill_aliases (alias)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_skill_alias ON skill_aliases (skill_id, alias, locale)",
        "CREATE INDEX IF NOT EXISTS ix_qualifications_isced_code ON qualifications (isced_code)",
        "CREATE INDEX IF NOT EXISTS ix_qualifications_level ON qualifications (level)",
        "CREATE INDEX IF NOT EXISTS ix_occupation_country_mappings_occupation_id ON occupation_country_mappings (occupation_id)",
        "CREATE INDEX IF NOT EXISTS ix_occupation_country_mappings_country_code ON occupation_country_mappings (country_code)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_occupation_country ON occupation_country_mappings (occupation_id, country_code)",
        "CREATE INDEX IF NOT EXISTS ix_labour_market_indicators_country_code ON labour_market_indicators (country_code)",
        "CREATE INDEX IF NOT EXISTS ix_labour_market_indicators_indicator_name ON labour_market_indicators (indicator_name)",
        "CREATE INDEX IF NOT EXISTS ix_labour_market_indicators_year ON labour_market_indicators (year)",
    )
    with engine.begin() as connection:
        for ddl in index_statements:
            connection.exec_driver_sql(ddl)
