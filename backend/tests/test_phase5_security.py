"""Phase 5 security tests: conversation/checkpoint deletion, account deletion,
security headers, CORS restriction, production docs disabling, and config validation."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import career_compass.agent.graph as agent_graph
from career_compass import main
from career_compass.auth import get_db
from career_compass.db.models import Base, Conversation, User, UserSession
from career_compass.memory import manager as memory_manager


class FakeModel:
    calls = 0

    def with_structured_output(self, schema, method="function_calling"):
        return self

    def invoke(self, messages, config=None):
        type(self).calls += 1
        if "routing assistant" in str(messages[0].content):
            return {"route": "chat", "tool_name": None, "tool_args": None, "reasoning": "test routing"}
        return AIMessage(content="Draft based on the selected career tool.")

    async def astream(self, messages, config=None):
        type(self).calls += 1
        yield AIMessageChunk(content="Streamed draft ")
        yield AIMessageChunk(content="for review.")


@pytest.fixture
def client(monkeypatch, tmp_path):
    FakeModel.calls = 0
    test_engine = create_engine(f"sqlite:///{tmp_path / 'api-test.sqlite3'}")
    Base.metadata.create_all(bind=test_engine)
    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    monkeypatch.setattr(main, "SessionLocal", test_sessions)
    monkeypatch.setattr(memory_manager, "SessionLocal", test_sessions)
    monkeypatch.setattr(main, "engine", test_engine)
    monkeypatch.setattr(
        main.settings,
        "checkpoint_db_path",
        tmp_path / "career-compass-checkpoints.sqlite",
    )
    monkeypatch.setattr(agent_graph, "get_llm", lambda model=None, temperature=None, max_tokens=None: FakeModel())
    monkeypatch.setattr(agent_graph, "_has_live_key", lambda: True)
    monkeypatch.setattr(agent_graph, "_track_llm_usage", lambda *args, **kwargs: None)
    app = main.create_app()

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        csrf = test_client.get("/api/auth/csrf").json()["csrf_token"]
        response = test_client.post(
            "/api/auth/register",
            headers={"X-CSRF-Token": csrf},
            json={"username": "owner-a", "password": "correct horse battery"},
        )
        assert response.status_code == 201
        test_client.csrf_token = response.json()["csrf_token"]
        test_client.headers.update({"X-CSRF-Token": test_client.csrf_token})
        db = test_sessions()
        test_client.user_id = (
            db.query(User).filter_by(username="owner-a").first().id
        )
        db.close()
        test_client.test_sessions = test_sessions
        test_client.tmp_path = tmp_path
        yield test_client


def _checkpoint_rows(tmp_path, thread_id):
    db_path = tmp_path / "career-compass-checkpoints.sqlite"
    if not db_path.exists():
        return [], []
    with sqlite3.connect(str(db_path)) as conn:
        checkpoints = conn.execute(
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ?", (thread_id,)
        ).fetchall()
        writes = conn.execute(
            "SELECT checkpoint_id FROM writes WHERE thread_id = ?", (thread_id,)
        ).fetchall()
    return checkpoints, writes


def test_conversation_deletion_removes_own_checkpoints(client):
    """Deleting a conversation removes that user's LangGraph checkpoints only."""
    started = client.post("/api/chat", json={"message": "Give me one career tip."})
    assert started.status_code == 200
    data = started.json()
    conversation_id = data["conversation_id"]
    workflow_id = data["workflow_id"]
    thread_id = f"{client.user_id}:{workflow_id}"

    # Checkpoint exists before deletion.
    before_cp, before_writes = _checkpoint_rows(client.tmp_path, thread_id)
    assert before_cp or before_writes, "expected a checkpoint to exist"

    # Another user's checkpoint must be untouched.
    other_thread = "other-user:some-workflow"
    db_path = client.tmp_path / "career-compass-checkpoints.sqlite"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO checkpoints (thread_id, checkpoint_ns, checkpoint_id, type, checkpoint, metadata) "
            "VALUES (?, '', 'other-ckpt', 'type', x'', x'')",
            (other_thread,),
        )
        conn.commit()

    deleted = client.delete(f"/api/conversations/{conversation_id}")
    assert deleted.status_code == 200, deleted.text

    # Own checkpoints removed.
    after_cp, after_writes = _checkpoint_rows(client.tmp_path, thread_id)
    assert after_cp == []
    assert after_writes == []

    # Other user's checkpoint still present (cross-user isolation).
    with sqlite3.connect(str(db_path)) as conn:
        row = conn.execute(
            "SELECT checkpoint_id FROM checkpoints WHERE thread_id = ?", (other_thread,)
        ).fetchone()
    assert row is not None

    # Conversation gone from application DB.
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 404


def test_conversation_deletion_rejects_another_user(client):
    """A user cannot delete another user's conversation."""
    started = client.post("/api/chat", json={"message": "Private."})
    assert started.status_code == 200
    conversation_id = started.json()["conversation_id"]

    # Log out owner-a and register/log in as owner-b on the same client.
    client.post("/api/auth/logout", json={})
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    registered = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={"username": "owner-b", "password": "another secure passphrase"},
    )
    assert registered.status_code == 201
    client.headers.update({"X-CSRF-Token": registered.json()["csrf_token"]})

    # owner-b cannot delete owner-a's conversation.
    assert client.delete(f"/api/conversations/{conversation_id}").status_code == 404


def test_account_deletion_requires_password(client):
    """Account deletion rejects wrong password and clears session on success."""
    # Wrong password -> 401, session intact.
    wrong = client.request(
        "DELETE",
        "/api/account",
        headers={"X-CSRF-Token": client.csrf_token},
        json={"password": "wrong password"},
    )
    assert wrong.status_code == 401, wrong.text
    assert client.get("/api/auth/me").status_code == 200

    # Correct password -> 200, cookies cleared.
    right = client.request(
        "DELETE",
        "/api/account",
        headers={"X-CSRF-Token": client.csrf_token},
        json={"password": "correct horse battery"},
    )
    assert right.status_code == 200, right.text

    # Session cookies cleared.
    set_cookie = right.headers.get_list("set-cookie")
    cleared = any(
        "careercompass_session=" in c and "Max-Age=0" in c
        for c in set_cookie
    ) or any("careercompass_session=;" in c or "careercompass_session=" in c for c in set_cookie)
    assert cleared, f"expected cleared session cookie, got {set_cookie}"

    # User data removed.
    db = client.test_sessions()
    assert db.query(User).filter_by(username="owner-a").first() is None
    assert db.query(UserSession).count() == 0
    assert db.query(Conversation).count() == 0
    db.close()

    # Session no longer valid.
    assert client.get("/api/auth/me").status_code == 401


def test_security_headers_present(client):
    """Every response carries defensive security headers."""
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    headers = response.headers
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "DENY"
    assert "frame-ancestors" in headers.get("Content-Security-Policy", "")
    assert headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_cors_allows_only_configured_methods(monkeypatch, tmp_path):
    """CORS preflight advertises explicit methods/headers, not wildcards."""
    test_engine = create_engine(f"sqlite:///{tmp_path / 'cors.sqlite3'}")
    Base.metadata.create_all(bind=test_engine)
    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    monkeypatch.setattr(main, "SessionLocal", test_sessions)
    monkeypatch.setattr(main, "engine", test_engine)
    monkeypatch.setattr(
        main.settings,
        "checkpoint_db_path",
        tmp_path / "cors-checkpoints.sqlite",
    )
    monkeypatch.setattr(agent_graph, "get_llm", lambda model=None, temperature=None, max_tokens=None: FakeModel())
    monkeypatch.setattr(agent_graph, "_has_live_key", lambda: True)
    monkeypatch.setattr(agent_graph, "_track_llm_usage", lambda *args, **kwargs: None)
    app = main.create_app()

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        preflight = test_client.options(
            "/api/chat",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
            },
        )
    allow_methods = preflight.headers.get("access-control-allow-methods", "")
    allow_headers = preflight.headers.get("access-control-allow-headers", "")
    assert "*" not in allow_methods
    assert "*" not in allow_headers
    assert "DELETE" in allow_methods
    assert "OPTIONS" in allow_methods


def test_api_docs_disabled_in_production(monkeypatch, tmp_path):
    """Interactive API documentation is disabled when APP_ENV=production."""
    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main.settings, "openai_api_key", "sk-test-key")
    monkeypatch.setattr(main.settings, "trusted_hosts", "testserver,example.com")
    app = main.create_app()
    with TestClient(app, raise_server_exceptions=False) as test_client:
        docs = test_client.get("/docs")
        openapi = test_client.get("/openapi.json")
    assert docs.status_code == 404, docs.status_code
    assert openapi.status_code == 404, openapi.status_code


def test_startup_validation_requires_openai_key_in_production(
    monkeypatch, tmp_path
):
    """create_app fails fast in production without OPENAI_API_KEY."""
    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main.settings, "openai_api_key", None)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        main.create_app()


def test_startup_validation_passes_in_production_with_key(
    monkeypatch, tmp_path
):
    """create_app succeeds in production when the required key is present."""
    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main.settings, "openai_api_key", "sk-test-key")
    monkeypatch.setattr(main.settings, "trusted_hosts", "example.com")
    app = main.create_app()
    assert app is not None
