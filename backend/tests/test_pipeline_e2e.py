import os
import sys

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models  # noqa: F401
from agents.agent_2_extraction_agent import ExtractionAgent
from agents.agent_2_validation import TaskValidator
from agents.agent_5_prioritization_agent import PrioritizationAgent
from app.database import Base
from app.models.daily_plan import DailyPlan, TimeSlot
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskCandidate, TaskContextLink
from app.services.agent_0_orchestrator_service import OrchestratorService
from app.services.agent_4_quality_service import QualityService
from app.services.agent_6_planning_service import PlanningService


@pytest.fixture()
def db_session():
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
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def test_full_deterministic_pipeline_end_to_end(db_session):
    assert "groq" not in sys.modules
    assert not os.path.exists(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents", "llm_client.py")
    )
    orch = OrchestratorService(db_session)
    result = orch.run_full_pipeline()

    assert result["status"] == "completed"
    assert result["pipeline_mode"] == "deterministic"
    assert result["completed_agents"] == [
        "ingestion",
        "extraction",
        "fusion",
        "quality",
        "prioritization",
        "planning",
    ]

    events = db_session.query(SourceEvent).all()
    candidates = db_session.query(TaskCandidate).all()
    masters = db_session.query(MasterTask).all()
    links = db_session.query(TaskContextLink).all()
    qualities = db_session.query(QualityReport).all()
    scores = db_session.query(PriorityScore).order_by(PriorityScore.rank).all()
    plans = db_session.query(DailyPlan).all()
    slots = db_session.query(TimeSlot).all()

    # Structural invariants (not locked to exact synthetic counts)
    assert len(events) > 0
    assert len(candidates) >= len(masters) > 0
    assert len(qualities) == len(masters)
    assert len(scores) == len(masters)
    assert len(plans) == 1

    # No duplicate TaskContextLink rows for same (master_task_id, source_event_id)
    link_pairs = [(lnk.master_task_id, lnk.source_event_id) for lnk in links]
    assert len(link_pairs) == len(set(link_pairs))

    # Every MasterTask has estimated_hours populated
    assert all(m.estimated_hours is not None and m.estimated_hours >= 0.5 for m in masters)

    # Merged PRs preserve status="done" and are deprioritized to 1.0/10
    done_tasks = [m for m in masters if m.status == "done"]
    assert len(done_tasks) >= 1
    score_map = {s.master_task_id: s for s in scores}
    for dt in done_tasks:
        assert score_map[dt.id].overall_score == 1.0

    # Score explanation always matches numeric overall_score (no blocker boost drift)
    for s in scores:
        assert f"{s.overall_score}/10" in (s.explanation or "")

    # Slack sentence-level mention binding assigns Vikram Singh (user-004) to API docs
    api_docs = [c for c in candidates if "api docs" in c.title.lower()]
    assert api_docs and api_docs[0].assignee == "user-004"

    # Daily plan has no task overlapping any fixed meeting
    task_slots = [sl for sl in slots if sl.slot_type == "task"]
    meeting_slots = [sl for sl in slots if sl.slot_type == "meeting"]
    assert len(task_slots) >= 1
    assert len(meeting_slots) >= 1
    for ts in task_slots:
        for ms in meeting_slots:
            assert not (ts.start_time < ms.end_time and ts.end_time > ms.start_time)


def test_atomic_pipeline_rolls_back_on_stage_failure(db_session, monkeypatch):
    orch = OrchestratorService(db_session)
    first_run = orch.run_full_pipeline()
    assert first_run["status"] == "completed"

    before_events = db_session.query(SourceEvent).count()
    before_masters = db_session.query(MasterTask).count()
    before_scores = db_session.query(PriorityScore).count()
    assert before_masters > 0 and before_scores > 0

    def crash_quality(self, commit=True):
        raise RuntimeError("Simulated mid-pipeline crash at Stage 4")

    monkeypatch.setattr(QualityService, "evaluate_all", crash_quality)
    failed_run = orch.run_full_pipeline()

    assert failed_run["status"] == "failed"
    assert failed_run["failed_agent"] == "quality"
    # Atomic savepoint rollback preserves all prior data intact
    assert db_session.query(SourceEvent).count() == before_events
    assert db_session.query(MasterTask).count() == before_masters
    assert db_session.query(PriorityScore).count() == before_scores


def test_scheduler_uses_db_calendar_and_respects_start_date(db_session):
    OrchestratorService(db_session).run_full_pipeline()
    planner = PlanningService(db_session)

    multi_schedule = planner.schedule_unplanned_tasks("2026-07-14")
    assert multi_schedule
    assert min(multi_schedule.keys()) >= "2026-07-14"

    day1_task_ids = {
        sl.master_task_id
        for sl in db_session.query(TimeSlot).filter(TimeSlot.slot_type == "task").all()
        if sl.master_task_id
    }
    plan2 = planner.generate_plan("user-001", "2026-07-15", buffer_hours=1.0)
    day2_task_ids = {
        sl["task_id"] for sl in plan2["time_slots"] if sl["slot_type"] == "task" and sl.get("task_id")
    }
    assert day1_task_ids.isdisjoint(day2_task_ids)


def test_unseen_domain_extraction_and_malformed_inputs():
    extractor = ExtractionAgent()
    validator = TaskValidator()
    scorer = PrioritizationAgent()

    # Non-TechFlow FinTech email with numeric affected users and CVSS
    email = {
        "id": "ext-1",
        "subject": "ALERT: Stripe payout worker returning 502 for 58 customers",
        "body": "CVSS 9.1 issue affecting 58 customers on invoice export. Please patch before September 10.",
        "priority": "high",
        "labels": ["billing", "sev-1"],
    }
    extracted = extractor.extract_hidden_tasks("email", email)
    assert len(extracted) == 1
    validated = validator.validate_batch(extracted, "email")
    assert len(validated) == 1
    assert validated[0]["urgency"] == "critical"
    assert validated[0]["deadline"].endswith("-09-10")

    score = scorer.score_task({**validated[0], "id": "ext-1", "source_count": 2}, quality_score=75.0)
    assert score["customer_impact_score"] >= 9.0
    assert score["severity_score"] >= 9.4
    assert score["overall_score"] >= 8.0

    # Malformed / empty payloads degrade gracefully without exceptions
    assert extractor.extract_hidden_tasks("email", {}) == []
    assert extractor.extract_hidden_tasks("slack", {"content": ""}) == []
    assert extractor.extract_hidden_tasks("meeting", {"action_items": None}) == []
    assert validator.validate({"title": "   "}, "slack") is None
