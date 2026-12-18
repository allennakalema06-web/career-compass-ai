"""Ownership migration preserves pre-authentication conversations."""

from sqlalchemy import create_engine, text

from career_compass.db.migrations import initialize_schema


def _seed_placeholder_conversations(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE conversations (id VARCHAR PRIMARY KEY, title VARCHAR NOT NULL, created_at DATETIME, updated_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE messages (id VARCHAR PRIMARY KEY, conversation_id VARCHAR NOT NULL, role VARCHAR NOT NULL, content TEXT NOT NULL, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "INSERT INTO conversations (id, title) VALUES "
            "('c-placeholder', 'New Conversation'), "
            "('c-real', 'My Real Title'), "
            "('c-no-user-msg', 'New Conversation')"
        )
        connection.exec_driver_sql(
            "INSERT INTO messages (id, conversation_id, role, content) VALUES "
            "('m1', 'c-placeholder', 'user', 'How do I become a data scientist?'), "
            "('m2', 'c-placeholder', 'assistant', 'Study Python and SQL.'), "
            "('m3', 'c-no-user-msg', 'assistant', 'Hello')"
        )


def _titles(engine):
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT id, title FROM conversations ORDER BY id")
        ).all()
    return {row.id: row.title for row in rows}


def test_legacy_conversation_is_retained_without_claiming_an_owner(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.sqlite3'}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE conversations (id VARCHAR PRIMARY KEY, title VARCHAR NOT NULL, created_at DATETIME, updated_at DATETIME)"
        )
        connection.exec_driver_sql(
            "INSERT INTO conversations (id, title) VALUES ('legacy-conversation', 'Existing private history')"
        )

    initialize_schema(engine)

    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT id, title, user_id FROM conversations WHERE id = 'legacy-conversation'")
        ).one()
    assert row.id == "legacy-conversation"
    assert row.title == "Existing private history"
    assert row.user_id is None
    engine.dispose()


def test_backfill_retitles_placeholder_conversations_from_first_user_message(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'backfill.sqlite3'}")
    try:
        _seed_placeholder_conversations(engine)
        initialize_schema(engine)

        titles = _titles(engine)
        assert titles["c-placeholder"] == "How do I become a data scientist?"
        assert titles["c-real"] == "My Real Title"
        assert titles["c-no-user-msg"] == "New Conversation"
    finally:
        engine.dispose()


def test_initialize_schema_creates_roadmap_provenance_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'provenance-migration.sqlite3'}")
    try:
        initialize_schema(engine)
        with engine.connect() as connection:
            tables = connection.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name='roadmap_provenance'")
            ).fetchall()
        assert len(tables) == 1
    finally:
        engine.dispose()


def test_backfill_is_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'idempotent.sqlite3'}")
    try:
        _seed_placeholder_conversations(engine)
        initialize_schema(engine)
        first = _titles(engine)
        initialize_schema(engine)
        second = _titles(engine)
        assert first == second
        assert first["c-placeholder"] != "New Conversation"
    finally:
        engine.dispose()
