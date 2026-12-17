from collections import Counter
from datetime import datetime, timedelta, timezone
import logging
import time
import uuid

from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.workflow_run import WorkflowRun
from app.services.agent_1_ingestion_service import IngestionService
from app.services.agent_2_extraction_service import ExtractionService
from app.services.agent_3_fusion_service import FusionService
from app.services.agent_4_quality_service import QualityService
from app.services.agent_5_prioritization_service import PrioritizationService
from app.services.agent_6_planning_service import PlanningService


class OrchestratorService:
    """Stage 0 Control Plane: Atomic deterministic 6-stage pipeline orchestrator."""

    PIPELINE_SOURCES = ["github", "slack", "email", "calendar", "meetings"]

    def __init__(self, db):
        self.db = db

    def _resolve_plan_date(self) -> str:
        cal_events = self.db.query(SourceEvent).filter(SourceEvent.source == "calendar").all()
        dates = [
            (e.metadata_json or {}).get("date")
            for e in cal_events
            if isinstance(e.metadata_json, dict) and (e.metadata_json or {}).get("date")
        ]
        if dates:
            return Counter(dates).most_common(1)[0][0]
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def run_full_pipeline(
        self,
        existing_run_id: str = None,
        incremental: bool = False,
        user_id: str = "user-001",
    ):
        logger = logging.getLogger("taskpilot.orchestrator")
        start_ts = time.perf_counter()

        if existing_run_id:
            run = self.db.query(WorkflowRun).filter(WorkflowRun.id == existing_run_id).first()
            if not run:
                run = WorkflowRun(id=existing_run_id, status="running", current_agent="ingestion")
                self.db.add(run)
        else:
            run = WorkflowRun(id=str(uuid.uuid4()), status="running", current_agent="ingestion")
            self.db.add(run)
        self.db.commit()

        logger.info(f"Starting atomic deterministic pipeline run_id={run.id} incremental={incremental}")
        results = {}
        completed = []
        current_stage = "ingestion"

        if incremental:
            steps = [
                ("ingestion", lambda: {"total_events": IngestionService(self.db).get_event_count(), "incremental": True}),
                ("extraction", lambda: ExtractionService(self.db).extract_all(True, 0.5, incremental=True, commit=False)),
            ]
        else:
            steps = [
                ("ingestion", lambda: IngestionService(self.db).ingest_all(self.PIPELINE_SOURCES, clear=True, commit=False)),
                ("extraction", lambda: ExtractionService(self.db).extract_all(True, 0.5, commit=False)),
            ]

        steps += [
            ("fusion", lambda: FusionService(self.db).fuse_all(commit=False)),
            ("quality", lambda: QualityService(self.db).evaluate_all(commit=False)),
            ("prioritization", lambda: PrioritizationService(self.db).prioritize_all(commit=False)),
            ("planning", lambda: PlanningService(self.db).generate_plan(user_id, self._resolve_plan_date(), 1.0, commit=False)),
        ]

        try:
            # Atomic SAVEPOINT: any failure rolls back all stage mutations, preventing partial DB wipes
            with self.db.begin_nested():
                for name, fn in steps:
                    current_stage = name
                    run.current_agent = name
                    stage_start = time.perf_counter()
                    results[name] = fn()
                    stage_ms = round((time.perf_counter() - stage_start) * 1000, 1)
                    completed.append(name)
                    logger.info(f"Stage '{name}' completed in {stage_ms}ms")
        except Exception as exc:
            logger.error(f"Stage '{current_stage}' failed; rolled back atomic pipeline transaction: {exc}")
            run.status = "failed"
            run.current_agent = current_stage
            run.agents_completed = completed
            run.error_log = f"{current_stage} failed: {exc}"
            run.completed_at = datetime.utcnow()
            self.db.commit()
            return {
                "run_id": run.id,
                "status": "failed",
                "failed_agent": current_stage,
                "error": "Pipeline execution failed and was rolled back atomically.",
                "completed_agents": completed,
                "results": {},
            }

        run.status = "completed"
        run.current_agent = None
        run.agents_completed = completed
        run.completed_at = datetime.utcnow()
        self.db.commit()

        duration_ms = round((time.perf_counter() - start_ts) * 1000, 1)
        logger.info(f"Atomic deterministic pipeline completed in {duration_ms}ms (run_id={run.id})")

        return {
            "run_id": run.id,
            "status": "completed",
            "duration_ms": duration_ms,
            "pipeline_mode": "deterministic",
            "completed_agents": completed,
            "results": results,
        }

    def get_status(self, run_id):
        run = self.db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first()
        if not run:
            return None
        return {
            "run_id": run.id,
            "status": run.status,
            "started_at": str(run.started_at),
            "completed_at": str(run.completed_at) if run.completed_at else None,
            "current_agent": run.current_agent,
            "agents_completed": run.agents_completed or [],
            "error": run.error_log,
        }

    def get_latest_run(self):
        import os

        run = self.db.query(WorkflowRun).order_by(WorkflowRun.started_at.desc()).first()
        total_runs = self.db.query(WorkflowRun).count()

        reports = self.db.query(QualityReport).all()
        avg_quality_score = (
            round(sum(r.overall_score for r in reports) / len(reports), 1)
            if reports
            else 0.0
        )
        environment = os.getenv("APP_ENV", "Development")

        completed_runs = (
            self.db.query(WorkflowRun)
            .filter(WorkflowRun.status == "completed", WorkflowRun.completed_at.isnot(None))
            .order_by(WorkflowRun.started_at.desc())
            .limit(10)
            .all()
        )
        durations_ms = [
            round((r.completed_at - r.started_at).total_seconds() * 1000, 1)
            for r in completed_runs
            if r.completed_at and r.started_at and r.completed_at >= r.started_at
        ]
        avg_latency = round(sum(durations_ms) / len(durations_ms), 1) if durations_ms else 0.0

        base_payload = {
            "total_runs": total_runs,
            "avg_quality_score": avg_quality_score,
            "system_accuracy": avg_quality_score,  # backward-compatible alias for dashboard UI
            "environment": environment,
            "pipeline_mode": "deterministic",
            "average_latency": avg_latency,
        }

        if not run:
            return {"latest_run": None, **base_payload}

        status = run.status
        current_agent = run.current_agent
        completed_agents = run.agents_completed or []
        error_log = run.error_log

        if status == "running" and run.started_at:
            elapsed = datetime.utcnow() - run.started_at.replace(tzinfo=None)
            if elapsed > timedelta(minutes=5):
                status = "failed"
                current_agent = None
                error_log = "Pipeline was interrupted (server restarted or process killed). Marked as stale."
                run.status = status
                run.current_agent = current_agent
                run.error_log = error_log
                run.completed_at = datetime.utcnow()
                self.db.commit()

        return {
            "latest_run": {
                "run_id": run.id,
                "status": status,
                "started_at": str(run.started_at),
                "completed_at": str(run.completed_at) if run.completed_at else None,
                "current_agent": current_agent,
                "agents_completed": completed_agents,
                "error": error_log,
            },
            **base_payload,
        }
