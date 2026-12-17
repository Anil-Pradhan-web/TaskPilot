import logging
import uuid
from concurrent.futures import ThreadPoolExecutor

from agents.agent_2_extraction_agent import ExtractionAgent
from agents.agent_2_validation import TaskValidator
from app.models.daily_plan import DailyPlan, TimeSlot
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskCandidate, TaskContextLink

logger = logging.getLogger("taskpilot.extraction_service")


class ExtractionService:
    """Stage 2 service: orchestrates deterministic task extraction and validation."""

    def __init__(self, db):
        self.db = db
        self.agent = ExtractionAgent()

    def extract_all(self, include_hidden=True, min_confidence=0.5, incremental=False, commit: bool = True):
        if incremental:
            self.db.query(TimeSlot).delete(synchronize_session=False)
            self.db.query(DailyPlan).delete(synchronize_session=False)
            self.db.query(PriorityScore).delete(synchronize_session=False)
            self.db.query(QualityReport).delete(synchronize_session=False)
            self.db.query(TaskContextLink).delete(synchronize_session=False)
            self.db.query(MasterTask).delete(synchronize_session=False)
            self.db.flush()
            existing_event_ids = {
                row[0]
                for row in self.db.query(TaskCandidate.source_event_id).all()
                if row[0]
            }
            events = [
                e for e in self.db.query(SourceEvent).all()
                if e.id not in existing_event_ids
            ]
        else:
            self.db.query(TimeSlot).delete(synchronize_session=False)
            self.db.query(DailyPlan).delete(synchronize_session=False)
            self.db.query(PriorityScore).delete(synchronize_session=False)
            self.db.query(QualityReport).delete(synchronize_session=False)
            self.db.query(TaskContextLink).delete(synchronize_session=False)
            self.db.query(MasterTask).delete(synchronize_session=False)
            self.db.query(TaskCandidate).delete(synchronize_session=False)
            self.db.flush()
            events = self.db.query(SourceEvent).all()

        explicit_count = 0
        hidden_count = 0
        filtered_count = 0
        tasks = []
        validator = TaskValidator()
        validator.reset()

        # Snapshot plain payloads so worker threads never touch ORM instances
        hidden_snapshots = []
        for event in events:
            item = dict(event.metadata_json or {})
            if (
                event.source in ("jira", "github", "incident", "manual")
                or event.event_type == "incident"
                or item.get("explicit")
            ):
                result = self.agent.extract_explicit_task(event.source, item)
                validated = validator.validate(result, event.source)
                if validated is None:
                    filtered_count += 1
                    continue
                candidate = self._create_candidate(event, validated, is_hidden=False)
                self.db.add(candidate)
                explicit_count += 1
                tasks.append(candidate)
            elif event.source in ("slack", "email", "meeting") and include_hidden:
                hidden_snapshots.append((event, event.source, item))

        def process_hidden(snapshot):
            event_obj, src, payload = snapshot
            return event_obj, src, self.agent.extract_hidden_tasks(src, payload)

        if hidden_snapshots:
            with ThreadPoolExecutor(max_workers=4) as executor:
                hidden_results = list(executor.map(process_hidden, hidden_snapshots))

            for event, src, results in hidden_results:
                validated_results = validator.validate_batch(results, src)
                for hidden in validated_results:
                    confidence = float(hidden.get("confidence", 0.7) or 0.7)
                    if confidence < min_confidence:
                        filtered_count += 1
                        continue
                    candidate = self._create_candidate(event, hidden, is_hidden=True, confidence=confidence)
                    self.db.add(candidate)
                    hidden_count += 1
                    tasks.append(candidate)

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        validation_stats = validator.get_stats()
        logger.info(
            f"Extraction complete: {explicit_count} explicit + {hidden_count} hidden = "
            f"{explicit_count + hidden_count} tasks ({filtered_count} filtered out). "
            f"Validation: {validation_stats}"
        )
        return {
            "total_tasks": explicit_count + hidden_count,
            "explicit_tasks": explicit_count,
            "hidden_tasks": hidden_count,
            "filtered_out": filtered_count,
            "validation_stats": validation_stats,
            "incremental": incremental,
            "tasks": [self._candidate_out(task) for task in tasks],
        }

    def get_results(self):
        candidates = self.db.query(TaskCandidate).all()
        return {
            "total": len(candidates),
            "explicit": len([c for c in candidates if not c.is_hidden]),
            "hidden": len([c for c in candidates if c.is_hidden]),
            "tasks": [self._candidate_out(c) for c in candidates],
        }

    def _create_candidate(self, event, data, is_hidden, confidence=1.0):
        return TaskCandidate(
            id=str(uuid.uuid4()),
            title=data.get("title") or event.title or "Untitled task",
            description=data.get("description") or event.content or "",
            source_event_id=event.id,
            task_type=data.get("task_type") or ("request" if is_hidden else event.event_type),
            status=data.get("status", "open"),
            is_hidden=is_hidden,
            assignee=data.get("assignee"),
            deadline=data.get("deadline"),
            urgency=data.get("urgency", "medium"),
            confidence=confidence,
            estimated_hours=data.get("estimated_hours", 1.0),
            artifact_refs=data.get("artifact_refs", []),
            extraction_run_id="deterministic",
        )

    def _candidate_out(self, candidate):
        return {
            "id": candidate.id,
            "title": candidate.title,
            "description": candidate.description,
            "task_type": candidate.task_type,
            "status": candidate.status or "open",
            "is_hidden": candidate.is_hidden,
            "assignee": candidate.assignee,
            "deadline": candidate.deadline,
            "urgency": candidate.urgency,
            "confidence": candidate.confidence,
            "estimated_hours": candidate.estimated_hours or 1.0,
            "artifact_refs": candidate.artifact_refs or [],
            "source_event_id": candidate.source_event_id,
        }
