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


def _to_minutes(value: str) -> int:
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def test_daily_planner_fills_day_without_overlaps_duplicates_or_blocked_tasks(db_session):
    OrchestratorService(db_session).run_full_pipeline()
    svc = PlanningService(db_session)
    plan = svc.generate_plan("user-001", "2026-07-14", buffer_hours=1.0)

    slots = plan["time_slots"]
    assert slots
    assert plan["available_hours"] == 6.5
    assert plan["buffer_hours"] == 1.0
    assert plan["planned_hours"] >= 5.5
    assert plan["planned_hours"] <= plan["available_hours"]

    # Every slot is valid, inside 09:00-18:00, and sorted.
    for slot in slots:
        start = _to_minutes(slot["start_time"])
        end = _to_minutes(slot["end_time"])
        assert 9 * 60 <= start < end <= 18 * 60
    slot_times = [(_to_minutes(s["start_time"]), _to_minutes(s["end_time"])) for s in slots]
    assert slot_times == sorted(slot_times)

    # No two slots overlap (meetings, focus sessions, breaks, and buffer are all protected).
    for i, (a_start, a_end) in enumerate(slot_times):
        for b_start, b_end in slot_times[i + 1 :]:
            assert not (a_start < b_end and b_start < a_end)

    slot_types = {s["slot_type"] for s in slots}
    assert {"meeting", "task", "buffer"}.issubset(slot_types)
    buffer_titles = [s["title"] for s in slots if s["slot_type"] == "buffer"]
    assert any("Protected Interrupt Buffer" in title for title in buffer_titles)
    assert any("Recovery Break" in title for title in buffer_titles)

    task_slots = [s for s in slots if s["slot_type"] == "task"]
    for slot in task_slots:
        duration = _to_minutes(slot["end_time"]) - _to_minutes(slot["start_time"])
        assert 0 < duration <= 120

    # Multi-session tasks carry valid part metadata and appear once in top agenda.
    part_groups = {}
    for slot in task_slots:
        part_groups.setdefault(slot["task_id"], []).append(slot)
    for parts in part_groups.values():
        if len(parts) > 1:
            assert all(p.get("part_total") == len(parts) for p in parts)
            assert sorted(p.get("part_index") for p in parts) == list(range(1, len(parts) + 1))

    scheduled_ids = {s["task_id"] for s in task_slots if s.get("task_id")}
    overflow = plan["overflow_tasks"]
    overflow_ids = [x["task_id"] for x in overflow if x.get("task_id")]
    remaining_ids = {x["id"] for x in plan["remaining_tasks"]}

    blocked_ids = {
        t.id for t in db_session.query(MasterTask).filter(MasterTask.status == "blocked").all()
    }
    done_ids = {
        t.id for t in db_session.query(MasterTask).filter(MasterTask.status == "done").all()
    }
    assert blocked_ids and scheduled_ids.isdisjoint(blocked_ids)
    assert scheduled_ids.isdisjoint(done_ids)

    # Overflow, agenda, and backlog are disjoint; overflow has no duplicate task IDs.
    assert len(overflow_ids) == len(set(overflow_ids))
    assert scheduled_ids.isdisjoint(overflow_ids)
    assert set(overflow_ids).isdisjoint(remaining_ids)
    assert scheduled_ids.isdisjoint(remaining_ids)
    assert blocked_ids.issubset(set(overflow_ids))
    for item in overflow:
        if item.get("blocked"):
            assert item["reason"].startswith("Blocked")
    # Recommendations call out blocked work without contradicting the focus agenda.
    assert any("blocked task(s)" in rec for rec in plan["recommendations"])


def test_daily_plan_idempotent_and_user_scoped(db_session):
    OrchestratorService(db_session).run_full_pipeline()
    svc = PlanningService(db_session)

    first = svc.generate_plan("user-001", "2026-07-14", buffer_hours=1.0)
    slot_count = len(first["time_slots"])
    second = svc.generate_plan("user-001", "2026-07-14", buffer_hours=1.0)
    assert second["id"] == first["id"]
    assert second["time_slots"] == first["time_slots"]
    assert db_session.query(DailyPlan).filter(
        DailyPlan.user_id == "user-001", DailyPlan.plan_date == "2026-07-14"
    ).count() == 1
    assert db_session.query(TimeSlot).filter(TimeSlot.daily_plan_id == first["id"]).count() == slot_count

    other = svc.generate_plan("user-002", "2026-07-14", buffer_hours=1.0)
    assert other["id"] != first["id"]
    assert svc.get_plan("2026-07-14", "user-001")["id"] == first["id"]
    assert svc.get_plan("2026-07-14", "user-002")["id"] == other["id"]
    assert svc.get_plan("2026-07-14", "user-999").get("not_found") is True
    assert db_session.query(DailyPlan).filter(DailyPlan.plan_date == "2026-07-14").count() == 2

    # Another user's same-date plan must not lock tasks out of user-001's regeneration.
    regenerated = svc.generate_plan("user-001", "2026-07-14", buffer_hours=1.0)
    assert regenerated["id"] == first["id"]
    assert regenerated["planned_hours"] == first["planned_hours"]


def test_multi_day_schedule_has_no_duplicate_task_per_day_and_excludes_blocked(db_session):
    OrchestratorService(db_session).run_full_pipeline()
    svc = PlanningService(db_session)
    schedule = svc.schedule_unplanned_tasks("2026-07-14")
    assert schedule
    assert min(schedule.keys()) >= "2026-07-14"
    assert len(schedule) > 1

    pairs = {}
    for day, items in schedule.items():
        for item in items:
            key = (day, item["task_id"])
            pairs[key] = pairs.get(key, 0) + 1
            assert item["hours"] > 0
    assert all(count == 1 for count in pairs.values())

    blocked_ids = {
        t.id for t in db_session.query(MasterTask).filter(MasterTask.status == "blocked").all()
    }
    done_ids = {
        t.id for t in db_session.query(MasterTask).filter(MasterTask.status == "done").all()
    }
    scheduled_ids = {item["task_id"] for items in schedule.values() for item in items}
    assert scheduled_ids.isdisjoint(blocked_ids)
    assert scheduled_ids.isdisjoint(done_ids)

    # Overflow markers never duplicate a task allocation on the same day.
    for day, items in schedule.items():
        ids_on_day = [item["task_id"] for item in items]
        assert len(ids_on_day) == len(set(ids_on_day))
        for item in items:
            if item.get("overflow"):
                assert item["hours"] > 0
