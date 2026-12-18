"""Tests for persistent, per-user AI settings and LLM preference wiring."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import career_compass.agent.graph as agent_graph
from career_compass import main
from career_compass.auth import get_db
from career_compass.config import settings
from career_compass.db.migrations import initialize_schema
from career_compass.db.models import Base, User, UserPreference
from career_compass.memory import manager as memory_manager
from career_compass.tools import job_analysis as job_analysis_module


class RecordingModel:
    def __init__(self, calls_log, model=None, temperature=None, max_tokens=None):
        self.calls_log = calls_log
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens

    def with_structured_output(self, schema, method="function_calling"):
        return self

    def invoke(self, messages, config=None):
        prompt_text = "\n".join(str(getattr(m, "content", m)) for m in messages)
        self.calls_log.append(
            {
                "model": self.model,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "prompt": prompt_text,
            }
        )
        if "routing assistant" in str(messages[0].content):
            return {
                "route": "chat",
                "tool_name": None,
                "tool_args": None,
                "reasoning": "test routing",
            }
        return AIMessage(content="Persisted settings applied response.")

    async def astream(self, messages, config=None):
        prompt_text = "\n".join(str(getattr(m, "content", m)) for m in messages)
        self.calls_log.append(
            {
                "model": self.model,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "prompt": prompt_text,
            }
        )
        yield AIMessageChunk(content="Streamed ")
        yield AIMessageChunk(content="response.")


def _setup_app(monkeypatch, tmp_path, llm_calls=None):
    calls = llm_calls if llm_calls is not None else []
    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'settings-test.sqlite3'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=test_engine)
    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    monkeypatch.setattr(main, "SessionLocal", test_sessions)
    monkeypatch.setattr(memory_manager, "SessionLocal", test_sessions)
    monkeypatch.setattr(main, "engine", test_engine)
    monkeypatch.setattr(
        main.settings,
        "checkpoint_db_path",
        tmp_path / "settings-checkpoints.sqlite",
    )
    monkeypatch.setattr(
        agent_graph,
        "get_llm",
        lambda model=None, temperature=None, max_tokens=None: RecordingModel(
            calls,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        ),
    )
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
    return app, test_sessions, test_engine, calls


def _register_user(client: TestClient, username: str, password: str = "correct horse battery"):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={"username": username, "password": password},
    )
    assert response.status_code == 201, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return response.json()["csrf_token"]


def test_settings_require_auth_and_return_defaults_when_unset(monkeypatch, tmp_path):
    app, _, engine, _ = _setup_app(monkeypatch, tmp_path)
    try:
        with TestClient(app) as anon:
            assert anon.get("/api/settings").status_code == 401
            csrf = anon.get("/api/auth/csrf").json()["csrf_token"]
            assert (
                anon.put(
                    "/api/settings",
                    headers={"X-CSRF-Token": csrf},
                    json={"default_model": "gpt-4o", "temperature": 0.5, "max_tokens": 1000},
                ).status_code
                == 401
            )

        with TestClient(app) as user_client:
            _register_user(user_client, "defaults-user")
            res = user_client.get("/api/settings")
            assert res.status_code == 200
            assert res.json() == {
                "default_model": settings.default_model,
                "temperature": settings.default_temperature,
                "max_tokens": settings.default_max_tokens,
            }
    finally:
        engine.dispose()


def test_settings_update_persists_across_sessions_and_requires_csrf(monkeypatch, tmp_path):
    app, _, engine, _ = _setup_app(monkeypatch, tmp_path)
    try:
        with TestClient(app) as client:
            _register_user(client, "persist-user")

            # CSRF required for PUT
            no_csrf = client.put(
                "/api/settings",
                headers={"X-CSRF-Token": "wrong-token"},
                json={"default_model": "gpt-4o", "temperature": 0.7, "max_tokens": 1200},
            )
            assert no_csrf.status_code == 403

            updated = client.put(
                "/api/settings",
                json={"default_model": "gpt-4o", "temperature": 0.7, "max_tokens": 1200},
            )
            assert updated.status_code == 200, updated.text
            assert updated.json() == {
                "default_model": "gpt-4o",
                "temperature": 0.7,
                "max_tokens": 1200,
            }

            assert client.post("/api/auth/logout", json={}).status_code == 200
            assert client.get("/api/settings").status_code == 401

            # New login session retrieves the persisted settings from DB
            csrf = client.get("/api/auth/csrf").json()["csrf_token"]
            login = client.post(
                "/api/auth/login",
                headers={"X-CSRF-Token": csrf},
                json={"username": "persist-user", "password": "correct horse battery"},
            )
            assert login.status_code == 200
            client.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})

            fetched = client.get("/api/settings")
            assert fetched.status_code == 200
            assert fetched.json() == {
                "default_model": "gpt-4o",
                "temperature": 0.7,
                "max_tokens": 1200,
            }
    finally:
        engine.dispose()


def test_settings_are_isolated_per_user_and_reject_client_user_id(monkeypatch, tmp_path):
    app, sessions, engine, _ = _setup_app(monkeypatch, tmp_path)
    try:
        with TestClient(app) as client_a, TestClient(app) as client_b:
            _register_user(client_a, "settings-user-a")
            _register_user(client_b, "settings-user-b")

            db = sessions()
            user_a_id = db.query(User).filter_by(username="settings-user-a").first().id
            db.close()

            res_a = client_a.put(
                "/api/settings",
                json={"default_model": "gpt-4o", "temperature": 0.9, "max_tokens": 1024},
            )
            assert res_a.status_code == 200

            # User B still gets defaults, not User A's settings
            assert client_b.get("/api/settings").json() == {
                "default_model": settings.default_model,
                "temperature": settings.default_temperature,
                "max_tokens": settings.default_max_tokens,
            }

            # User B cannot overwrite User A's settings via client-supplied user_id
            spoof = client_b.put(
                "/api/settings",
                json={
                    "user_id": user_a_id,
                    "default_model": "gpt-4o-mini",
                    "temperature": 0.1,
                    "max_tokens": 500,
                },
            )
            assert spoof.status_code == 422

            # User B updates their own settings independently
            res_b = client_b.put(
                "/api/settings",
                json={"default_model": "gpt-4o-mini", "temperature": 0.1, "max_tokens": 512},
            )
            assert res_b.status_code == 200
            assert client_a.get("/api/settings").json() == {
                "default_model": "gpt-4o",
                "temperature": 0.9,
                "max_tokens": 1024,
            }
            assert client_b.get("/api/settings").json() == {
                "default_model": "gpt-4o-mini",
                "temperature": 0.1,
                "max_tokens": 512,
            }
    finally:
        engine.dispose()


def test_settings_validation_rejects_invalid_values(monkeypatch, tmp_path):
    app, _, engine, _ = _setup_app(monkeypatch, tmp_path)
    try:
        with TestClient(app) as client:
            _register_user(client, "validation-user")
            invalid_payloads = [
                {},
                {"temperature": -0.1},
                {"temperature": 2.1},
                {"temperature": True},
                {"temperature": "not-a-number"},
                {"temperature": None},
                {"max_tokens": 0},
                {"max_tokens": -10},
                {"max_tokens": 8193},
                {"max_tokens": 12.5},
                {"max_tokens": False},
                {"max_tokens": None},
                {"default_model": "gpt-5"},
                {"default_model": ""},
            ]
            for payload in invalid_payloads:
                response = client.put("/api/settings", json=payload)
                assert response.status_code == 422, f"Expected 422 for {payload}, got {response.text}"
    finally:
        engine.dispose()


def test_saved_settings_are_applied_to_llm_chat_stream_and_job_analysis(monkeypatch, tmp_path):
    llm_calls = []
    tool_llm_calls = []

    class FakeToolLLM:
        def __init__(self, **kwargs):
            tool_llm_calls.append(kwargs)

        def with_structured_output(self, schema, method="function_calling"):
            return self

        def invoke(self, messages):
            return {
                "job_title": "Backend Developer",
                "sector": "Technology",
                "summary": "Build APIs",
                "responsibilities": [],
                "essential_requirements": ["Python"],
                "desirable_requirements": [],
                "required_skills": ["Python"],
                "preferred_skills": [],
                "technical_skills": ["Python"],
                "soft_skills": [],
                "experience_level": "Not specified",
                "qualifications": [],
                "suitability_assessment": "Not assessed",
                "matching_strengths": [],
                "potential_gaps": [],
                "preparation_recommendations": [],
                "keywords": ["Python"],
            }

    monkeypatch.setattr(job_analysis_module, "_has_live_key", lambda: True)
    monkeypatch.setattr(job_analysis_module, "ChatOpenAI", FakeToolLLM)

    app, _, engine, _ = _setup_app(monkeypatch, tmp_path, llm_calls=llm_calls)
    try:
        with TestClient(app) as client:
            _register_user(client, "llm-settings-user")

            # 1. With no saved preferences, defaults are preserved
            default_chat = client.post("/api/chat", json={"message": "Tell me about career paths."})
            assert default_chat.status_code == 200
            assert llm_calls
            assert all(call["model"] is None and call["temperature"] is None and call["max_tokens"] is None for call in llm_calls)

            default_job = client.post(
                "/api/chat",
                json={
                    "message": "Analyze this job.",
                    "workflow": "job_analysis",
                    "workflow_args": {"job_description": "Backend Developer needing Python."},
                },
            )
            assert default_job.status_code == 200
            assert len(tool_llm_calls) == 1
            assert tool_llm_calls[0]["model"] == settings.default_model
            assert tool_llm_calls[0]["temperature"] == 0
            assert tool_llm_calls[0]["max_tokens"] == settings.default_max_tokens

            # 2. Save custom settings and verify chat, stream, and job analysis apply them
            llm_calls.clear()
            tool_llm_calls.clear()
            saved = client.put(
                "/api/settings",
                json={"default_model": "gpt-4o", "temperature": 0.8, "max_tokens": 1400},
            )
            assert saved.status_code == 200

            custom_chat = client.post("/api/chat", json={"message": "How do I grow as an engineer?"})
            assert custom_chat.status_code == 200
            assert llm_calls
            assert all(
                call["model"] == "gpt-4o"
                and call["temperature"] == 0.8
                and call["max_tokens"] == 1400
                for call in llm_calls
            )

            llm_calls.clear()
            stream_res = client.post(
                "/api/chat/stream",
                json={"message": "Stream a career tip."},
            )
            assert stream_res.status_code == 200
            assert llm_calls
            assert all(
                call["model"] == "gpt-4o"
                and call["temperature"] == 0.8
                and call["max_tokens"] == 1400
                for call in llm_calls
            )

            llm_calls.clear()
            custom_job = client.post(
                "/api/chat",
                json={
                    "message": "Analyze this job.",
                    "workflow": "job_analysis",
                    "workflow_args": {"job_description": "Backend Developer needing Python."},
                },
            )
            assert custom_job.status_code == 200
            assert len(tool_llm_calls) == 1
            assert tool_llm_calls[0]["model"] == "gpt-4o"
            assert tool_llm_calls[0]["temperature"] == 0.8
            assert tool_llm_calls[0]["max_tokens"] == 1400
            assert llm_calls
            assert all(
                call["model"] == "gpt-4o"
                and call["temperature"] == 0.8
                and call["max_tokens"] == 1400
                for call in llm_calls
            )
    finally:
        engine.dispose()


def test_get_llm_applies_explicit_settings_and_defaults(monkeypatch):
    constructed = []

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            constructed.append(kwargs)

    monkeypatch.setattr(agent_graph, "_has_live_key", lambda: True)
    monkeypatch.setattr(agent_graph, "ChatOpenAI", FakeChatOpenAI)

    agent_graph.get_llm()
    agent_graph.get_llm(model="gpt-4o", temperature=0.85, max_tokens=1024)

    assert len(constructed) == 2
    assert constructed[0]["model"] == settings.default_model
    assert constructed[0]["temperature"] == settings.default_temperature
    assert constructed[0]["max_tokens"] == settings.default_max_tokens
    assert constructed[1]["model"] == "gpt-4o"
    assert constructed[1]["temperature"] == 0.85
    assert constructed[1]["max_tokens"] == 1024


@pytest.mark.asyncio
async def test_concurrent_users_do_not_leak_preferences(monkeypatch, tmp_path):
    llm_calls = []
    app, _, engine, _ = _setup_app(monkeypatch, tmp_path, llm_calls=llm_calls)
    try:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(transport=transport, base_url="http://testserver") as client_a,
                httpx.AsyncClient(transport=transport, base_url="http://testserver") as client_b,
            ):
                async def register_async(client: httpx.AsyncClient, username: str):
                    csrf = (await client.get("/api/auth/csrf")).json()["csrf_token"]
                    res = await client.post(
                        "/api/auth/register",
                        headers={"X-CSRF-Token": csrf},
                        json={"username": username, "password": "correct horse battery"},
                    )
                    assert res.status_code == 201, res.text
                    client.headers.update({"X-CSRF-Token": res.json()["csrf_token"]})

                await register_async(client_a, "concurrent-a")
                await register_async(client_b, "concurrent-b")

                assert (
                    await client_a.put(
                        "/api/settings",
                        json={"default_model": "gpt-4o", "temperature": 1.1, "max_tokens": 3000},
                    )
                ).status_code == 200
                assert (
                    await client_b.put(
                        "/api/settings",
                        json={"default_model": "gpt-4o-mini", "temperature": 0.1, "max_tokens": 500},
                    )
                ).status_code == 200

                async def send_for(client: httpx.AsyncClient, marker: str):
                    for _ in range(3):
                        res = await client.post(
                            "/api/chat",
                            json={"message": f"Advice for {marker}"},
                        )
                        assert res.status_code == 200, res.text

                await asyncio.gather(
                    send_for(client_a, "USER_A_MARKER"),
                    send_for(client_b, "USER_B_MARKER"),
                )

                calls_a = [c for c in llm_calls if "USER_A_MARKER" in c["prompt"]]
                calls_b = [c for c in llm_calls if "USER_B_MARKER" in c["prompt"]]
                assert calls_a and calls_b
                assert all(
                    (c["model"], c["temperature"], c["max_tokens"]) == ("gpt-4o", 1.1, 3000)
                    for c in calls_a
                )
                assert all(
                    (c["model"], c["temperature"], c["max_tokens"]) == ("gpt-4o-mini", 0.1, 500)
                    for c in calls_b
                )
    finally:
        engine.dispose()


def test_user_preferences_migration_preserves_legacy_rows_and_isolates_owners(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'prefs-migration.sqlite3'}")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE users (id VARCHAR PRIMARY KEY, username VARCHAR(64) NOT NULL, "
                "password_hash VARCHAR(512) NOT NULL, created_at DATETIME)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE user_preferences ("
                '"key" VARCHAR NOT NULL, '
                "value_json TEXT NOT NULL, "
                "updated_at DATETIME, "
                'PRIMARY KEY ("key"))'
            )
            connection.exec_driver_sql(
                "INSERT INTO user_preferences (key, value_json) "
                "VALUES ('ai_settings', '{\"default_model\":\"gpt-4o\",\"temperature\":1.5,\"max_tokens\":999}')"
            )

        initialize_schema(engine)
        initialize_schema(engine)  # Idempotent

        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT id, user_id, key, value_json FROM user_preferences")
            ).fetchall()
        assert len(rows) == 1
        assert rows[0].user_id is None
        assert rows[0].key == "ai_settings"

        sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = sessions()
        try:
            mgr = memory_manager.MemoryManager(db=db)
            # Legacy unowned row is never claimed by any user
            assert mgr.get_ai_settings("user-1") == {
                "default_model": settings.default_model,
                "temperature": settings.default_temperature,
                "max_tokens": settings.default_max_tokens,
            }
            mgr.update_ai_settings("user-1", default_model="gpt-4o", temperature=0.6, max_tokens=1100)
            mgr.update_ai_settings("user-2", default_model="gpt-4o-mini", temperature=0.3, max_tokens=700)
            assert mgr.get_ai_settings("user-1")["max_tokens"] == 1100
            assert mgr.get_ai_settings("user-2")["max_tokens"] == 700
            assert db.query(UserPreference).count() == 3
        finally:
            db.close()
    finally:
        engine.dispose()
