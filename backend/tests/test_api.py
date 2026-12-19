import hashlib
import os
import sys
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models  # noqa: F401
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.source_event import SourceEvent
from app.services import agent_1_ingestion_service
from app.services.agent_0_orchestrator_service import OrchestratorService


@pytest.fixture()
def client_and_db(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT_PER_MIN", 30)
    monkeypatch.setattr(settings, "RATE_LIMIT_PIPELINE_PER_MIN", 10)
    app.state.rate_limiter.reset()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_fk(dbapi_conn, _):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    seed_db = TestingSessionLocal()
    OrchestratorService(seed_db).run_full_pipeline()
    seed_db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()


def test_health_and_removed_debug_endpoint(client_and_db):
    client, _ = client_and_db
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["config"]["pipeline_mode"] == "deterministic"
    assert body["config"]["llm_scope"] == "none"
    assert body["config"]["zero_llm"] is True
    assert "llm_diagnostics" not in body
    assert "X-Request-ID" in resp.headers

    # Debug route was intentionally removed
    assert client.get("/api/v1/debug/plans").status_code == 404


def test_http_error_semantics_and_api_key_gate(client_and_db, monkeypatch):
    client, _ = client_and_db

    # Proper 404 and 400 HTTP codes (never HTTP 200 on missing/invalid resources)
    assert client.get("/api/v1/tasks/non-existent-id").status_code == 404
    assert client.post("/api/v1/tasks/non-existent-id/status", json={"status": "done"}).status_code == 404
    assert client.get("/api/v1/orchestrate/status/missing-run").status_code == 404
    assert client.get("/api/v1/daily-plan/not-a-date").status_code == 400

    # API key security boundary when TASKPILOT_API_KEY is configured
    monkeypatch.setattr(settings, "API_KEY", "super-secret-test-key")
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/tasks").status_code == 401
    assert client.get("/api/v1/tasks", headers={"X-API-Key": "wrong-key"}).status_code == 401
    assert client.get("/api/v1/tasks", headers={"X-API-Key": "super-secret-test-key"}).status_code == 200


def test_sliding_window_rate_limiter_on_chat(client_and_db, monkeypatch):
    client, _ = client_and_db
    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT_PER_MIN", 2)
    app.state.rate_limiter.reset()

    r1 = client.post("/api/v1/chat", json={"message": "How many tasks?"})
    r2 = client.post("/api/v1/chat", json={"message": "Top priorities?"})
    r3 = client.post("/api/v1/chat", json={"message": "Today schedule?"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers


def test_stage_7_tasks_crud_validation_and_workload(client_and_db):
    client, _ = client_and_db

    list_resp = client.get("/api/v1/tasks")
    assert list_resp.status_code == 200
    tasks_data = list_resp.json()["data"]["tasks"]
    assert len(tasks_data) > 0
    first_id = tasks_data[0]["id"]

    detail_resp = client.get(f"/api/v1/tasks/{first_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()["data"]
    assert detail["task"]["id"] == first_id
    assert detail["quality"] is not None
    assert detail["priority"] is not None

    bad_status = client.post(f"/api/v1/tasks/{first_id}/status", json={"status": "invalid_state"})
    assert bad_status.status_code == 422

    ok_status = client.post(f"/api/v1/tasks/{first_id}/status", json={"status": "in_progress"})
    assert ok_status.status_code == 200
    assert ok_status.json()["data"]["status"] == "in_progress"

    create_resp = client.post(
        "/api/v1/tasks",
        json={
            "title": "Fix critical Redis cluster failover timeout in production",
            "description": "Redis Sentinel failover fails with 503 error on checkout service.",
            "task_type": "incident",
            "urgency": "critical",
            "assignee": "user-011",
            "estimated_hours": 2.5,
        },
    )
    assert create_resp.status_code == 200
    created = create_resp.json()["data"]
    assert created["task"]["title"].startswith("Fix critical Redis")
    assert created["priority"]["overall_score"] >= 8.0

    workload_resp = client.get("/api/v1/tasks/analytics/workload")
    assert workload_resp.status_code == 200
    assert "developers" in workload_resp.json()["data"]

    users_resp = client.get("/api/v1/users")
    assert users_resp.status_code == 200
    users_data = users_resp.json()["data"]
    assert any(user["id"] == "user-001" and user.get("name") for user in users_data)

    task_list = client.get("/api/v1/tasks").json()["data"]["tasks"]
    assert all("priority_score" in task and "priority_rank" in task for task in task_list)


def test_quality_reports_and_planner_and_custom_ingestion(client_and_db, monkeypatch):
    client, _ = client_and_db

    q_resp = client.get("/api/v1/quality/reports")
    assert q_resp.status_code == 200
    reports = q_resp.json()["data"]
    assert len(reports) > 0
    assert reports[0]["task_id"] == reports[0]["master_task_id"]

    cal_resp = client.get("/api/v1/planner/calendar")
    assert cal_resp.status_code == 200
    assert len(cal_resp.json()["data"]) > 0

    sched_resp = client.post("/api/v1/planner/schedule?start_date=2026-07-14")
    assert sched_resp.status_code == 200
    assert min(sched_resp.json()["data"].keys()) >= "2026-07-14"

    # Custom JSON event ingestion
    ev_resp = client.post(
        "/api/v1/ingest/events",
        json={
            "events": [
                {
                    "source": "email",
                    "source_id": "custom-evt-1",
                    "title": "35 customers impacted by webhook queue lag",
                    "content": "P0 escalation: queue lag exceeding 5 minutes.",
                    "priority": "critical",
                }
            ],
            "run_pipeline": True,
        },
    )
    assert ev_resp.status_code == 200
    assert ev_resp.json()["data"]["new_events"] == 1

    # Mocked live GitHub repo ingestion
    mock_resp = MagicMock()
    mock_resp.json.return_value = [
        {
            "number": 77,
            "title": "Fix timeout on pagination query",
            "body": "Offset query times out over 10k rows.",
            "state": "open",
            "labels": [{"name": "bug"}],
            "user": {"login": "dev1"},
            "assignee": None,
            "created_at": "2026-11-01T10:00:00Z",
            "updated_at": "2026-11-01T11:00:00Z",
        }
    ]
    mock_resp.raise_for_status.return_value = None
    mock_client = MagicMock()
    mock_client.__enter__.return_value.get.return_value = mock_resp
    monkeypatch.setattr(agent_1_ingestion_service.httpx, "Client", lambda timeout=15.0: mock_client)

    gh_resp = client.post("/api/v1/ingest/github", json={"repo": "example-org/service-api", "limit": 5})
    assert gh_resp.status_code == 200
    assert gh_resp.json()["data"]["new_events"] == 1
    assert client.post("/api/v1/ingest/github", json={"repo": "bad-format"}).status_code == 422


def test_chat_deterministic_telemetry_and_tfidf_lookup(client_and_db):
    client, SessionLocal = client_and_db
    db = SessionLocal()
    before_events = db.query(SourceEvent).count()
    db.close()

    for query in (
        "Top priorities?",
        "Show deficient quality tasks",
        "Task statistics",
        "What is today's schedule?",
    ):
        resp = client.post("/api/v1/chat", json={"message": query})
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["mode"] == "telemetry"
        assert data["injected"] is False
        assert data["engine"] == "deterministic_tfidf_telemetry"
        assert len(data["reply"]) > 20

    # TF-IDF task lookup against real seeded task keywords
    lookup_resp = client.post("/api/v1/chat", json={"message": "Razorpay SSL latency webhook"})
    assert lookup_resp.status_code == 200
    lookup_data = lookup_resp.json()["data"]
    assert lookup_data["mode"] == "telemetry"
    assert "Task Match" in lookup_data["reply"] or "Top Ranked Priorities" in lookup_data["reply"]
    assert "zero llm" not in lookup_data["reply"].lower()
    assert "sqlite" not in lookup_data["reply"].lower()

    db = SessionLocal()
    after_events = db.query(SourceEvent).count()
    db.close()
    assert after_events == before_events


def test_chat_explicit_inject_is_deterministic_and_preserves_seed_files(client_and_db):
    client, SessionLocal = client_and_db

    repo_data_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data"))
    data_files = [
        os.path.join(repo_data_dir, f)
        for f in ("emails.json", "slack_data.json", "github_data.json", "calendar.json", "meeting_notes.json")
    ]
    before_hashes = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in data_files}

    # 1. Natural /inject command format
    resp = client.post(
        "/api/v1/chat",
        json={"message": "Inject P1 task: Payment checkout flow failing on Safari"},
    )
    assert resp.status_code == 200
    data1 = resp.json()["data"]
    assert data1["mode"] == "inject"
    assert data1["injected"] is True
    assert data1["engine"] == "deterministic_pipeline"
    assert "Urgent Task Added" in data1["reply"]
    assert "zero llm" not in data1["reply"].lower()
    assert "stage " not in data1["reply"].lower()
    assert "ranked **#" in data1["reply"].lower()

    # 2. Structured P1 form injection payload
    resp2 = client.post(
        "/api/v1/chat",
        json={
            "message": "Database connection pool exhausted on auth worker",
            "mode": "inject",
            "title": "Database connection pool exhausted on auth worker",
            "source": "slack",
            "priority": "critical",
            "assignee": "Arjun",
        },
    )
    assert resp2.status_code == 200
    data2 = resp2.json()["data"]
    assert data2["injected"] is True
    assert data2["source"] == "slack"
    assert data2["priority"] == "critical"
    assert data2["task_id"] is not None

    # Verify ranked tasks endpoint includes frontend compatibility aliases (`type` & `source`)
    ranked_resp = client.get("/api/v1/tasks/ranked")
    assert ranked_resp.status_code == 200
    ranked_items = ranked_resp.json()["data"]
    assert len(ranked_items) > 0
    assert "type" in ranked_items[0]
    assert "source" in ranked_items[0]

    after_hashes = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in data_files}
    assert after_hashes == before_hashes

    db = SessionLocal()
    injected = db.query(SourceEvent).filter(SourceEvent.ingestion_run_id == "chat-inject").all()
    db.close()
    assert len(injected) == 2
