"""End-to-end workflow, checkpoint, and approval API regression tests."""

import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import career_compass.agent.graph as agent_graph
from career_compass import main
from career_compass.auth import _password_hash, get_db
from career_compass.db.models import Base, Conversation, Message, TokenUsageLog, ToolExecution, User
from career_compass.memory import manager as memory_manager
from career_compass.rate_limits import enforce_rate_limit
from career_compass.tools.base import ToolResult


class FakeModel:
    calls = 0

    def with_structured_output(self, schema, method="function_calling"):
        return self

    def invoke(self, messages, config=None):
        type(self).calls += 1
        if "routing assistant" in str(messages[0].content):
            return {"route": "chat", "tool_name": None, "tool_args": None, "reasoning": "test routing"}
        prompt = str(messages[-1].content)
        text = "Revised draft includes the requested feedback." if "Revision requested:" in prompt else "Draft based on the selected career tool."
        return AIMessage(content=text)

    async def astream(self, messages, config=None):
        type(self).calls += 1
        yield AIMessageChunk(content="Streamed draft ")
        yield AIMessageChunk(content="for review.")


@pytest.fixture
def workflow_environment(monkeypatch, tmp_path):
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
    return tmp_path, test_sessions


@pytest.fixture
def client(workflow_environment):
    _, test_sessions = workflow_environment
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
        response = test_client.post("/api/auth/register", headers={"X-CSRF-Token": csrf}, json={"username": "owner-a", "password": "correct horse battery"})
        assert response.status_code == 201
        test_client.csrf_token = response.json()["csrf_token"]
        test_client.headers.update({"X-CSRF-Token": test_client.csrf_token})
        test_client.user_id = test_sessions().query(User).filter_by(username="owner-a").first().id
        test_client.test_sessions = test_sessions
        yield test_client


def get_snapshot(test_client, workflow_id):
    return test_client.portal.call(
        test_client.app.state.graph.aget_state,
        main._config(workflow_id, test_client.user_id),
    )


@pytest.mark.parametrize(
    ("workflow", "args", "tool_name", "result_key"),
    [
        (
            "job_analysis",
            {"job_description": "Data analyst role requiring Python and SQL."},
            "analyze_job_description",
            "technical_skills",
        ),
        (
            "skills_gap",
            {"target_role": "Data analyst", "current_skills": "Python, SQL"},
            "analyze_skills_gap",
            "critical_skill_gaps",
        ),
        (
            "roadmap",
            {
                "job_description": "Data Analyst role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "Data analyst",
                "weekly_hours": 6,
                "duration_weeks": 8,
            },
            "generate_learning_roadmap",
            "phases",
        ),
    ],
)
def test_guided_workflows_return_tool_results_and_pending_drafts(
    client, workflow, args, tool_name, result_key
):
    rejected_extra = client.post(
        "/api/chat",
        json={"message": "Run the requested career workflow.", "workflow": workflow, "workflow_args": args, "user_id": "attacker-selected-user"},
    )
    assert rejected_extra.status_code == 422
    assert FakeModel.calls == 0
    response = client.post(
        "/api/chat",
        json={"message": "Run the requested career workflow.", "workflow": workflow, "workflow_args": args},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "approval_pending"
    assert data["approval_required"] is True
    assert data["response"] == "Draft based on the selected career tool."
    assert data["workflow_id"] == data["approval_payload"]["workflow_id"]
    assert data["tool_calls"][0]["tool_name"] == tool_name
    assert result_key in data["tool_calls"][0]["result"]
    assert data["approval_payload"]["tool_result"] == data["tool_calls"][0]["result"]
    db = client.test_sessions()
    conversation = db.get(Conversation, data["conversation_id"])
    assert conversation.user_id == client.user_id
    db.close()
    approved = client.post(
        "/api/approve",
        json={"conversation_id": data["conversation_id"], "workflow_id": data["workflow_id"], "decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_complete_job_skills_roadmap_chain_pending_then_persists_on_approval(client):
    started = client.post(
        "/api/chat",
        json={
            "message": "Analyze this nursing role and build a roadmap.",
            "workflow": "job_analysis",
            "workflow_args": {
                "job_description": (
                    "Registered Nurse role. Required: Bachelor of Nursing, "
                    "AHPRA registration, and emergency nursing experience."
                ),
                "candidate_profile": "Patient care experience",
                "generate_roadmap": True,
                "weekly_hours": 8,
                "duration_weeks": 12,
            },
        },
    )
    assert started.status_code == 200
    pending = started.json()
    assert pending["approval_required"] is True
    assert pending["status"] == "approval_pending"
    tool_names = [call["tool_name"] for call in pending["tool_calls"]]
    assert tool_names == [
        "analyze_job_description",
        "analyze_skills_gap",
        "generate_learning_roadmap",
    ]
    calls_by_name = {
        call["tool_name"]: call["arguments"]
        for call in pending["tool_calls"]
    }
    assert calls_by_name["analyze_job_description"]["job_description"]
    assert calls_by_name["analyze_skills_gap"]["current_skills"] == "Patient care experience"
    assert "provenance_token" not in calls_by_name["generate_learning_roadmap"]
    assert calls_by_name["generate_learning_roadmap"]["weekly_hours"] == 8
    assert pending["approval_payload"]["tool_result"]["roadmap_status"] in (
        "completed",
        "insufficient_evidence",
    )

    approved = client.post(
        "/api/approve",
        json={
            "conversation_id": pending["conversation_id"],
            "workflow_id": pending["workflow_id"],
            "decision": "approve",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    saved = client.get(f"/api/conversations/{pending['conversation_id']}/messages").json()
    assert [message["role"] for message in saved] == ["user", "assistant"]


def test_api_cannot_bypass_roadmap_provenance(client):
    response = client.post(
        "/api/chat",
        json={
            "message": "Create a roadmap.",
            "workflow": "roadmap",
            "workflow_args": {
                "target_role": "Backend Developer",
                "provenance_token": "caller-forged-token-cannot-be-valid",
                "job_requirements": ["Quantum Computing"],
            },
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["approval_required"] is True
    assert data["approval_payload"]["tool_result"]["roadmap_status"] == "insufficient_evidence"
    assert data["approval_payload"]["tool_result"]["phases"] == []


def test_failed_chain_does_not_persist_assistant_message(client, monkeypatch):
    from career_compass.tools.roadmap import RoadmapTool

    monkeypatch.setattr(
        RoadmapTool,
        "run",
        lambda self, arguments, conversation_id=None, server_context=None: ToolResult(
            tool_name="generate_learning_roadmap",
            success=False,
            error="Roadmap unavailable",
            data={},
        ),
    )
    response = client.post(
        "/api/chat",
        json={
            "message": "Analyze this role and build a roadmap.",
            "workflow": "job_analysis",
            "workflow_args": {
                "job_description": "Backend Developer requiring Python and SQL.",
                "candidate_profile": "Python",
                "generate_roadmap": True,
            },
        },
    )
    assert response.status_code == 422
    assert "roadmap unavailable" in response.json()["detail"].lower()

    db = client.test_sessions()
    assistant_count = db.query(Message).filter_by(role="assistant").count()
    db.close()
    assert assistant_count == 0


def test_unexpected_tool_exception_is_sanitized_and_does_not_persist_assistant_message(
    client, monkeypatch
):
    from career_compass.tools.roadmap import RoadmapTool

    def _raise_internal_error(self, arguments, conversation_id=None, server_context=None):
        raise RuntimeError("Internal sqlite failure at /srv/private/dummy_secrets.db")

    monkeypatch.setattr(RoadmapTool, "run", _raise_internal_error)
    response = client.post(
        "/api/chat",
        json={
            "message": "Analyze this role and build a roadmap.",
            "workflow": "job_analysis",
            "workflow_args": {
                "job_description": "Backend Developer requiring Python and SQL.",
                "candidate_profile": "Python",
                "generate_roadmap": True,
            },
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "The career tool could not complete this request."
    body_lower = response.text.lower()
    assert "internal sqlite failure" not in body_lower
    assert "/srv/private" not in body_lower
    assert "dummy_secrets.db" not in body_lower

    db = client.test_sessions()
    assistant_count = db.query(Message).filter_by(role="assistant").count()
    db.close()
    assert assistant_count == 0


def test_skills_gap_failure_after_job_analysis_does_not_continue(client, monkeypatch):
    from career_compass.tools.skills_gap import SkillsGapTool

    monkeypatch.setattr(
        SkillsGapTool,
        "run",
        lambda self, arguments, conversation_id=None: SimpleNamespace(
            success=False,
            error="Skills-gap unavailable",
            data={},
        ),
    )
    response = client.post(
        "/api/chat",
        json={
            "message": "Analyze this role and compare skills.",
            "workflow": "job_analysis",
            "workflow_args": {
                "job_description": "Backend Developer requiring Python and Kubernetes.",
                "candidate_profile": "Python",
                "generate_roadmap": True,
            },
        },
    )
    assert response.status_code == 422
    assert "skills-gap unavailable" in response.json()["detail"].lower()


def test_normal_chat_returns_direct_response_without_approval(client):
    started = client.post("/api/chat", json={"message": "What skills do I need to become a software engineer?"})
    assert started.status_code == 200
    data = started.json()
    assert data["status"] == "completed", data
    assert data["approval_required"] is False
    assert data["approval_payload"] is None
    assert data["response"]
    db = client.test_sessions()
    assistant_messages = (
        db.query(Message)
        .filter_by(conversation_id=data["conversation_id"], role="assistant")
        .all()
    )
    db.close()
    assert len(assistant_messages) == 1


def test_streamed_normal_chat_persists_assistant_message_once(client):
    response = client.post(
        "/api/chat/stream",
        json={"message": "What skills do I need to become a software engineer?"},
    )
    assert response.status_code == 200

    db = client.test_sessions()
    conversations = (
        db.query(Conversation)
        .filter_by(user_id=client.user_id)
        .order_by(Conversation.created_at.desc())
        .all()
    )
    assert conversations
    assistant_messages = (
        db.query(Message)
        .filter_by(conversation_id=conversations[0].id, role="assistant")
        .all()
    )
    db.close()
    assert len(assistant_messages) == 1


def test_chat_without_openai_key_returns_controlled_error(client, monkeypatch):
    monkeypatch.setattr(agent_graph, "_has_live_key", lambda: False)
    response = client.post(
        "/api/chat",
        json={"message": "What skills do I need to become a software engineer?"},
    )
    assert response.status_code == 422
    assert "OPENAI_API_KEY" in response.json()["detail"]


def test_stream_chat_without_openai_key_returns_controlled_error_without_demo(client, monkeypatch):
    monkeypatch.setattr(agent_graph, "_has_live_key", lambda: False)
    response = client.post(
        "/api/chat/stream",
        json={"message": "What skills do I need to become a software engineer?"},
    )
    assert response.status_code == 422
    assert "OPENAI_API_KEY" in response.json()["detail"]
    assert "OFFLINE DEMO" not in response.text
    assert "Streamed draft" not in response.text


def test_graph_pauses_then_revises_and_approves_same_checkpoint(client):
    started = client.post(
        "/api/chat",
        json={
            "message": "Create a learning roadmap for becoming a data analyst.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Data Analyst role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "data analyst",
                "weekly_hours": 10,
            },
        },
    )
    pending = started.json()
    workflow_id = pending["workflow_id"]

    snapshot = get_snapshot(client, workflow_id)
    assert snapshot.next == ("approval",)
    assert snapshot.values["approval_status"] == "pending"
    assert snapshot.tasks[0].interrupts[0].value["workflow_id"] == workflow_id

    revised = client.post(
        "/api/approve",
        json={
            "conversation_id": pending["conversation_id"],
            "workflow_id": workflow_id,
            "decision": "revise",
            "revision_notes": "Make the plan beginner friendly.",
        },
    )
    assert revised.status_code == 200
    revision_data = revised.json()
    assert revision_data["status"] == "approval_pending"
    assert revision_data["approval_required"] is True
    assert "requested feedback" in revision_data["response"]
    assert get_snapshot(client, workflow_id).next == ("approval",)
    pending_saved = client.get(f"/api/conversations/{pending['conversation_id']}/messages").json()
    assert [message["role"] for message in pending_saved] == ["user"]

    approved = client.post(
        "/api/approve",
        json={
            "conversation_id": pending["conversation_id"],
            "workflow_id": workflow_id,
            "decision": "approve",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["response"] == "Revised draft includes the requested feedback."
    assert get_snapshot(client, workflow_id).next == ()
    saved = client.get(f"/api/conversations/{pending['conversation_id']}/messages").json()
    assert [message["role"] for message in saved] == ["user", "assistant"]


def test_rejection_does_not_save_proposal_and_cannot_be_replayed(client):
    started = client.post(
        "/api/chat",
        json={
            "message": "What skills am I missing for a data analyst role?",
            "workflow": "skills_gap",
            "workflow_args": {"target_role": "data analyst"},
        },
    )
    pending = started.json()
    decision = {
        "conversation_id": pending["conversation_id"],
        "workflow_id": pending["workflow_id"],
        "decision": "reject",
    }

    rejected = client.post("/api/approve", json=decision)
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert "no output was saved" in rejected.json()["response"].lower()
    saved = client.get(f"/api/conversations/{pending['conversation_id']}/messages").json()
    assert [message["role"] for message in saved] == ["user"]
    assert client.post("/api/approve", json={**decision, "decision": "approve"}).status_code == 409


def test_workflow_ids_isolate_pending_requests_and_conversations(client):
    first = client.post(
        "/api/chat",
        json={
            "message": "First career question.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Backend Developer role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "developer",
                "weekly_hours": 10,
            },
        },
    ).json()
    second = client.post(
        "/api/chat",
        json={
            "message": "Second career question.",
            "conversation_id": first["conversation_id"],
            "workflow": "skills_gap",
            "workflow_args": {"target_role": "designer"},
        },
    ).json()
    assert first["workflow_id"] != second["workflow_id"]

    mismatched = client.post(
        "/api/approve",
        json={
            "conversation_id": "unrelated-conversation",
            "workflow_id": first["workflow_id"],
            "decision": "approve",
        },
    )
    assert mismatched.status_code == 409
    assert get_snapshot(client, second["workflow_id"]).next == ("approval",)


def test_streaming_pauses_in_shared_graph_and_resumes_for_approval(client):
    response = client.post(
        "/api/chat/stream",
        json={
            "message": "Create a learning roadmap.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Backend Developer role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "developer",
                "weekly_hours": 10,
            },
        },
        headers={"Accept": "text/event-stream"},
    )
    assert response.status_code == 200
    events = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    token_events = [event for event in events if event["type"] == "token"]
    complete = next(event for event in events if event["type"] == "complete")
    assert token_events
    assert complete["status"] == "approval_pending"
    assert complete["workflow_id"]
    assert get_snapshot(client, complete["workflow_id"]).next == ("approval",)

    resumed = client.post(
        "/api/approve",
        json={
            "conversation_id": complete["conversation_id"],
            "workflow_id": complete["workflow_id"],
            "decision": "approve",
        },
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "approved"


def test_pending_checkpoint_recovers_across_application_instances(workflow_environment):
    _, test_sessions = workflow_environment
    app = main.create_app()
    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as first_app:
        csrf = first_app.get("/api/auth/csrf").json()["csrf_token"]
        login = first_app.post("/api/auth/register", headers={"X-CSRF-Token": csrf}, json={"username": "owner-a", "password": "correct horse battery"})
        assert login.status_code == 201
        first_app.user_id = test_sessions().query(User).filter_by(username="owner-a").first().id
        first_app.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})
        started = first_app.post("/api/chat", json={
            "message": "Create a learning roadmap for becoming a data analyst.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Data Analyst role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "data analyst",
                "weekly_hours": 10,
            },
        })
        assert started.status_code == 200
        pending = started.json()
        workflow_id = pending["workflow_id"]
        first_snapshot = get_snapshot(first_app, workflow_id)
        assert first_snapshot.next == ("approval",)
        assert first_snapshot.values["approval_status"] == "pending"

    # Closing the first TestClient exits FastAPI lifespan and closes the saver.
    # The second app opens the same SQLite file as a new checkpointer instance.
    restarted = main.create_app()
    restarted.dependency_overrides[get_db] = override_get_db
    with TestClient(restarted) as restarted_app:
        csrf = restarted_app.get("/api/auth/csrf").json()["csrf_token"]
        login = restarted_app.post("/api/auth/login", headers={"X-CSRF-Token": csrf}, json={"username": "owner-a", "password": "correct horse battery"})
        assert login.status_code == 200
        restarted_app.user_id = first_app.user_id
        restarted_app.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})
        recovered = get_snapshot(restarted_app, workflow_id)
        assert recovered.next == ("approval",)
        assert recovered.values["workflow_id"] == workflow_id
        assert recovered.values["conversation_id"] == pending["conversation_id"]
        assert recovered.values["approval_status"] == "pending"

        approved = restarted_app.post(
            "/api/approve",
            json={
                "conversation_id": pending["conversation_id"],
                "workflow_id": workflow_id,
                "decision": "approve",
            },
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"
        assert approved.json()["workflow_id"] == workflow_id
        assert get_snapshot(restarted_app, workflow_id).next == ()


def test_unauthenticated_requests_reject_protected_endpoints(workflow_environment):
    _, test_sessions = workflow_environment
    app = main.create_app()
    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/conversations").status_code == 401
        assert anonymous.get("/api/models").status_code == 401
        assert anonymous.get("/api/token-usage").status_code == 401
        assert anonymous.get("/api/conversations/known/messages").status_code == 401
        assert anonymous.post("/api/chat", json={"message": "hello"}).status_code == 401
        assert anonymous.post("/api/chat/stream", json={"message": "hello"}).status_code == 401
        assert anonymous.post("/api/approve", json={"conversation_id":"x","workflow_id":"y","decision":"approve"}).status_code == 401


def test_login_errors_are_generic_and_cookie_mutations_require_csrf(client):
    missing_csrf = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": ""},
        json={"username": "owner-a", "password": "correct horse battery"},
    )
    assert missing_csrf.status_code == 403
    unknown = client.post(
        "/api/auth/login",
        json={"username": "unknown-user", "password": "incorrect passphrase"},
    )
    known = client.post(
        "/api/auth/login",
        json={"username": "owner-a", "password": "incorrect passphrase"},
    )
    assert unknown.status_code == known.status_code == 401
    assert unknown.json() == known.json()
    db = client.test_sessions()
    user = db.query(User).filter_by(username="owner-a").one()
    assert user.password_hash != "correct horse battery"
    assert user.password_hash.startswith("scrypt$")
    db.close()


def test_registration_rejects_password_shorter_than_twelve_characters(client):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={"username": "short-password-user", "password": "short-pass"},
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
    assert response.json()["detail"][0]["ctx"]["min_length"] == 12


def test_registration_accepts_password_with_twelve_characters(client):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={"username": "minimum-password-user", "password": "123456789012"},
    )

    assert response.status_code == 201
    assert response.json()["user"]["username"] == "minimum-password-user"
    db = client.test_sessions()
    user = db.query(User).filter_by(username="minimum-password-user").one()
    assert user.password_hash.startswith("scrypt$")
    db.close()


def test_login_accepts_existing_short_password(client):
    short_password = "legacy123"
    db = client.test_sessions()
    db.add(User(username="legacy-user", password_hash=_password_hash(short_password)))
    db.commit()
    db.close()

    client.post("/api/auth/logout", json={})
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"username": "legacy-user", "password": short_password},
    )

    assert response.status_code == 200
    assert response.json()["user"]["username"] == "legacy-user"
    assert client.get("/api/auth/me").status_code == 200


def test_login_rejects_incorrect_password_for_existing_short_password(client):
    db = client.test_sessions()
    db.add(User(username="legacy-user", password_hash=_password_hash("legacy123")))
    db.commit()
    db.close()

    client.post("/api/auth/logout", json={})
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"username": "legacy-user", "password": "incorrect"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid username or password."}


def test_login_rejects_empty_password(client):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"username": "owner-a", "password": ""},
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
    assert response.json()["detail"][0]["ctx"]["min_length"] == 1


def test_production_session_cookie_is_secure_httponly_and_strict(client, monkeypatch):
    monkeypatch.setattr(main.settings, "app_env", "production")
    response = client.post(
        "/api/auth/login",
        json={"username": "owner-a", "password": "correct horse battery"},
    )
    assert response.status_code == 200
    session_cookie = next(
        cookie for cookie in response.headers.get_list("set-cookie")
        if cookie.startswith("careercompass_session=")
    )
    assert "HttpOnly" in session_cookie
    assert "Secure" in session_cookie
    assert "SameSite=strict" in session_cookie


def test_users_cannot_read_mutate_delete_or_resume_another_users_resources(client):
    owner_a_id = client.user_id
    pending = client.post(
        "/api/chat",
        json={
            "message": "Create a learning roadmap for becoming a data analyst.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Data Analyst role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "data analyst",
                "weekly_hours": 10,
            },
        },
    ).json()
    conversation_id = pending["conversation_id"]
    workflow_id = pending["workflow_id"]
    db = client.test_sessions()
    db.add(TokenUsageLog(conversation_id=conversation_id, model="test", input_tokens=7, output_tokens=5, total_tokens=12, estimated_cost_usd=0, operation_tag="test"))
    db.commit()
    db.close()
    assert client.get("/api/conversations").json()

    client.post("/api/auth/logout", json={})
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    registered = client.post("/api/auth/register", headers={"X-CSRF-Token": csrf}, json={"username": "owner-b", "password": "another secure passphrase"})
    assert registered.status_code == 201
    client.headers.update({"X-CSRF-Token": registered.json()["csrf_token"]})
    client.user_id = None

    assert client.get("/api/conversations").json() == []
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 404
    assert client.get(f"/api/conversations/{conversation_id}/messages").status_code == 404
    assert client.post("/api/chat", json={"message": "overwrite", "conversation_id": conversation_id}).status_code == 404
    assert client.delete(f"/api/conversations/{conversation_id}").status_code == 404
    assert client.get("/api/token-usage").json()["total_calls"] == 0
    for decision in ("approve", "reject", "revise"):
        response = client.post("/api/approve", json={"conversation_id": conversation_id, "workflow_id": workflow_id, "decision": decision, "revision_notes": "change"})
        assert response.status_code == 409

    client.post("/api/auth/logout", json={})
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    login = client.post("/api/auth/login", headers={"X-CSRF-Token": csrf}, json={"username": "owner-a", "password": "correct horse battery"})
    assert login.status_code == 200
    client.user_id = owner_a_id
    client.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 200
    assert client.get("/api/token-usage").json()["total_tokens"] == 12
    assert client.post("/api/approve", json={"conversation_id": conversation_id, "workflow_id": workflow_id, "decision": "approve"}).status_code == 200
    assert client.delete(f"/api/conversations/{conversation_id}").status_code == 200
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 404


def test_login_and_registration_have_ip_and_account_rate_limits(client, monkeypatch):
    monkeypatch.setattr(main.settings, "login_ip_requests_per_window", 2)
    monkeypatch.setattr(main.settings, "login_username_requests_per_window", 20)
    for _ in range(2):
        response = client.post(
            "/api/auth/login",
            json={"username": "owner-a", "password": "incorrect passphrase"},
        )
        assert response.status_code == 401
    limited_login = client.post(
        "/api/auth/login",
        json={"username": "owner-a", "password": "incorrect passphrase"},
    )
    assert limited_login.status_code == 429
    assert limited_login.headers["retry-after"]

    monkeypatch.setattr(main.settings, "registration_ip_requests_per_window", 2)
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    allowed = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={"username": "owner-b", "password": "another secure passphrase"},
    )
    assert allowed.status_code == 201
    client.headers.update({"X-CSRF-Token": allowed.json()["csrf_token"]})
    blocked = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": csrf},
        json={"username": "owner-c", "password": "yet another secure phrase"},
    )
    assert blocked.status_code == 429

    monkeypatch.setattr(main.settings, "login_ip_requests_per_window", 100)
    monkeypatch.setattr(main.settings, "login_username_requests_per_window", 1)
    first_account_attempt = client.post(
        "/api/auth/login",
        json={"username": "owner-c", "password": "incorrect passphrase"},
    )
    second_account_attempt = client.post(
        "/api/auth/login",
        json={"username": "owner-c", "password": "incorrect passphrase"},
    )
    assert first_account_attempt.status_code == 401
    assert second_account_attempt.status_code == 429


def test_chat_and_stream_rate_limits_stop_model_calls(client, monkeypatch):
    # Fixed-window buckets must both fall in the same minute; freeze the clock
    # so a wall-clock boundary cannot make the second request appear allowed.
    monkeypatch.setattr("career_compass.rate_limits.time.time", lambda: 1_700_000_030)
    monkeypatch.setattr(main.settings, "chat_requests_per_minute", 1)
    first = client.post("/api/chat", json={"message": "First request."})
    assert first.status_code == 200
    calls = FakeModel.calls
    second = client.post("/api/chat", json={"message": "Second request."})
    assert second.status_code == 429
    assert FakeModel.calls == calls

    monkeypatch.setattr(main.settings, "stream_requests_per_minute", 1)
    first_stream = client.post("/api/chat/stream", json={"message": "First streamed request."})
    assert first_stream.status_code == 200
    calls = FakeModel.calls
    second_stream = client.post("/api/chat/stream", json={"message": "Second streamed request."})
    assert second_stream.status_code == 429
    assert FakeModel.calls == calls


def test_guided_and_approval_rate_limits_apply_per_user(client, monkeypatch):
    monkeypatch.setattr(main.settings, "guided_requests_per_window", 1)
    guided_args = {"job_description": "A data analyst role requiring SQL and Python."}
    pending = client.post(
        "/api/chat",
        json={"message": "Analyze this role.", "workflow": "job_analysis", "workflow_args": guided_args},
    )
    assert pending.status_code == 200
    calls = FakeModel.calls
    second_guided = client.post(
        "/api/chat",
        json={"message": "Analyze another role.", "workflow": "job_analysis", "workflow_args": guided_args},
    )
    assert second_guided.status_code == 429
    assert FakeModel.calls == calls

    monkeypatch.setattr(main.settings, "approval_requests_per_minute", 1)
    pending_data = pending.json()
    decision = {
        "conversation_id": pending_data["conversation_id"],
        "workflow_id": pending_data["workflow_id"],
        "decision": "reject",
    }
    assert client.post("/api/approve", json=decision).status_code == 200
    calls = FakeModel.calls
    assert client.post("/api/approve", json={**decision, "decision": "approve"}).status_code == 429
    assert FakeModel.calls == calls


def test_request_and_workflow_argument_size_validation_precedes_model_calls(client):
    oversized = client.post("/api/chat", content=b"{" + b" " * 70000 + b"}", headers={"Content-Type": "application/json"})
    assert oversized.status_code == 413
    too_deep = "leaf"
    for _ in range(10):
        too_deep = {"nested": too_deep}
    nested = client.post(
        "/api/chat",
        json={"message": "Analyze this role.", "workflow": "job_analysis", "workflow_args": {"job_description": "A realistic job description", "extra": too_deep}},
    )
    assert nested.status_code == 422
    assert FakeModel.calls == 0


def test_invalid_model_and_long_revision_notes_are_rejected_before_llm(client):
    invalid_model = client.post(
        "/api/chat",
        json={"message": "Give me career advice.", "model": "unapproved-model"},
    )
    assert invalid_model.status_code == 422
    assert FakeModel.calls == 0

    pending = client.post("/api/chat", json={"message": "Give me one career tip."}).json()
    calls = FakeModel.calls
    invalid_revision = client.post(
        "/api/approve",
        json={
            "conversation_id": pending["conversation_id"],
            "workflow_id": pending["workflow_id"],
            "decision": "revise",
            "revision_notes": "x" * (main.settings.max_revision_notes_chars + 1),
        },
    )
    assert invalid_revision.status_code == 422
    assert FakeModel.calls == calls


def test_graph_step_limit_blocks_generation_before_model_call(client, monkeypatch):
    monkeypatch.setattr(main.settings, "max_graph_steps", 1)
    response = client.post("/api/chat", json={"message": "Give me one career tip."})
    assert response.status_code == 422
    assert "step limit" in response.json()["detail"].lower()
    assert FakeModel.calls == 0


def test_revision_limit_and_daily_usage_quotas_block_additional_generation(client, monkeypatch):
    monkeypatch.setattr(main.settings, "max_revisions_per_workflow", 1)
    pending = client.post(
        "/api/chat",
        json={
            "message": "Create a learning roadmap for becoming a data analyst.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Data Analyst role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "data analyst",
                "weekly_hours": 10,
            },
        },
    ).json()
    first_revision = client.post(
        "/api/approve",
        json={
            "conversation_id": pending["conversation_id"],
            "workflow_id": pending["workflow_id"],
            "decision": "revise",
            "revision_notes": "Make it more actionable.",
        },
    )
    assert first_revision.status_code == 200
    calls = FakeModel.calls
    second_revision = client.post(
        "/api/approve",
        json={
            "conversation_id": pending["conversation_id"],
            "workflow_id": pending["workflow_id"],
            "decision": "revise",
            "revision_notes": "Try again.",
        },
    )
    assert second_revision.status_code == 409
    assert FakeModel.calls == calls

    monkeypatch.setattr(main.settings, "daily_user_token_limit", 1)
    over_token_budget = client.post("/api/chat", json={"message": "A request over the token budget."})
    assert over_token_budget.status_code == 429
    assert FakeModel.calls == calls


def test_daily_request_quota_is_atomic_and_blocks_model_calls(client, monkeypatch):
    monkeypatch.setattr(main.settings, "daily_user_request_limit", 1)
    first = client.post("/api/chat", json={"message": "First daily generation."})
    assert first.status_code == 200
    calls = FakeModel.calls
    second = client.post("/api/chat", json={"message": "Second daily generation."})
    assert second.status_code == 429
    assert FakeModel.calls == calls


def test_rate_limits_are_shared_by_independent_engines_using_same_sqlite_file(client, workflow_environment):
    _, test_sessions = workflow_environment
    database_engine = test_sessions.kw["bind"]
    second_engine = create_engine(str(database_engine.url))
    first_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(database_engine=database_engine)))
    second_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(database_engine=second_engine)))
    enforce_rate_limit(first_request, "shared-test-scope", client.user_id, limit=1, window_seconds=60)
    with pytest.raises(HTTPException) as limited:
        enforce_rate_limit(second_request, "shared-test-scope", client.user_id, limit=1, window_seconds=60)
    assert limited.value.status_code == 429
    second_engine.dispose()


def test_failed_generation_does_not_persist_assistant_message(client, monkeypatch):
    class FailingModel:
        def invoke(self, messages, config=None):
            raise RuntimeError("model unavailable")

        async def astream(self, messages, config=None):
            raise RuntimeError("model unavailable")
            yield

    monkeypatch.setattr(agent_graph, "get_llm", lambda model=None, temperature=None, max_tokens=None: FailingModel())
    response = client.post(
        "/api/chat",
        json={"message": "What skills do I need to become a software engineer?"},
    )
    assert response.status_code == 422

    db = client.test_sessions()
    assistant_count = db.query(Message).filter_by(role="assistant").count()
    db.close()
    assert assistant_count == 0


def test_normal_chat_completes_without_approval_interrupt(client):
    """Ordinary informational career questions must not trigger an approval gate."""
    response = client.post(
        "/api/chat",
        json={"message": "What skills do I need to become a software engineer?"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "completed", data
    assert data["approval_required"] is False, data
    assert data["approval_payload"] is None, data
    assert data["response"], data


def test_dashboard_stats_empty_account_shows_zeros(client):
    response = client.get("/api/dashboard/stats")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data == {"conversations": 0, "job_analyses": 0, "roadmaps": 0}, data


def test_dashboard_stats_counts_conversations_and_tool_executions(client):
    from datetime import UTC, datetime

    db = client.test_sessions()
    try:
        now = datetime.now(UTC)
        # Create two conversations for owner-a.
        c1 = Conversation(
            user_id=client.user_id, title="First chat", created_at=now, updated_at=now
        )
        c2 = Conversation(
            user_id=client.user_id, title="Second chat", created_at=now, updated_at=now
        )
        db.add_all([c1, c2])
        db.commit()
        db.refresh(c1)
        db.refresh(c2)

        # A job analysis tool execution on c1.
        db.add(
            ToolExecution(
                conversation_id=c1.id,
                tool_name="analyze_job_description",
                input_json="{}",
                output_json="{}",
            )
        )
        # A roadmap conversation on c2.
        c2.conversation_type = "roadmap"
        db.commit()
    finally:
        db.close()

    response = client.get("/api/dashboard/stats")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["conversations"] == 1, data
    assert data["job_analyses"] == 1, data
    assert data["roadmaps"] == 1, data


def test_dashboard_stats_scoped_to_authenticated_user(client):
    from datetime import UTC, datetime

    db = client.test_sessions()
    try:
        now = datetime.now(UTC)
        # Create a conversation and job analysis belonging to a different user
        # in the SAME database.
        other_user_id = "other-user-id"
        conv = Conversation(
            user_id=other_user_id,
            title="Other user chat",
            created_at=now,
            updated_at=now,
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)
        db.add(
            ToolExecution(
                conversation_id=conv.id,
                tool_name="analyze_job_description",
                input_json="{}",
                output_json="{}",
            )
        )
        db.commit()
    finally:
        db.close()

    # owner-a's dashboard must not see other user's records.
    response = client.get("/api/dashboard/stats")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["conversations"] == 0, data
    assert data["job_analyses"] == 0, data
    assert data["roadmaps"] == 0, data


def test_new_conversation_title_derived_from_first_message(client):
    response = client.post(
        "/api/chat", json={"message": "How can I prepare for my first technical interview?"}
    )
    assert response.status_code == 200, response.text
    conversation_id = response.json()["conversation_id"]

    got = client.get(f"/api/conversations/{conversation_id}").json()
    assert got["title"] == "How can I prepare for my first technical interview?"
    assert got["conversation_type"] == "conversation"

    roadmap = client.post(
        "/api/chat",
        json={
            "message": "Create a learning roadmap for becoming a data analyst.",
            "workflow": "roadmap",
            "workflow_args": {
                "job_description": "Data Analyst role requiring Python and SQL.",
                "candidate_profile": "Python",
                "target_role": "data analyst",
                "weekly_hours": 10,
            },
        },
    )
    assert roadmap.status_code == 200, roadmap.text
    roadmap_id = roadmap.json()["conversation_id"]

    got = client.get(f"/api/conversations/{roadmap_id}").json()
    assert got["title"] == "Create a learning roadmap for becoming a data analyst."
    assert got["conversation_type"] == "roadmap"

    listed = client.get("/api/conversations").json()
    types = {item["id"]: item["conversation_type"] for item in listed}
    assert types[conversation_id] == "conversation"
    assert types[roadmap_id] == "roadmap"


def test_long_first_message_title_is_truncated(client):
    long_message = " ".join(["word"] * 40)
    response = client.post("/api/chat", json={"message": long_message})
    assert response.status_code == 200, response.text
    conversation_id = response.json()["conversation_id"]

    got = client.get(f"/api/conversations/{conversation_id}").json()
    assert got["title"] != long_message
    assert len(got["title"]) <= 60
    assert got["title"].endswith("…")
