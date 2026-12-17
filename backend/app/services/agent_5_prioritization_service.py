import logging
import uuid
from datetime import datetime, timezone

from agents.agent_5_prioritization_agent import PrioritizationAgent
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskContextLink

logger = logging.getLogger("taskpilot.prioritization_service")


class PrioritizationService:
    """Stage 5 service: deterministic multi-factor scoring, ranking & workload balance."""

    def __init__(self, db):
        self.db = db
        self.agent = PrioritizationAgent()

    def prioritize_all(self, reference_date: str | None = None, commit: bool = True):
        if reference_date is None:
            latest_ts = (
                self.db.query(SourceEvent.timestamp)
                .filter(SourceEvent.timestamp.isnot(None))
                .order_by(SourceEvent.timestamp.desc())
                .first()
            )
            if latest_ts and latest_ts[0]:
                reference_date = latest_ts[0].strftime("%Y-%m-%d")
            else:
                reference_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.db.query(PriorityScore).delete(synchronize_session=False)
        self.db.flush()
        quality_by_task = {
            report.master_task_id: report.overall_score
            for report in self.db.query(QualityReport).all()
        }

        tasks = self.db.query(MasterTask).all()
        tasks_list = [self._task_dict(task) for task in tasks]
        batch_results = self.agent.score_batch(tasks_list, quality_by_task, reference_date=reference_date)

        # Compute developer workload across open/active tasks
        workload: dict[str, dict] = {}
        for task in tasks:
            if (task.status or "open").lower() == "done" or not task.assignee:
                continue
            entry = workload.setdefault(
                task.assignee,
                {"assignee": task.assignee, "open_tasks": 0, "estimated_hours": 0.0, "overloaded": False},
            )
            entry["open_tasks"] += 1
            entry["estimated_hours"] = round(entry["estimated_hours"] + float(task.estimated_hours or 1.0), 2)

        for assignee, entry in workload.items():
            if entry["open_tasks"] > 3 or entry["estimated_hours"] > 10.0:
                entry["overloaded"] = True
                logger.warning(
                    f"Developer '{assignee}' queue overloaded: {entry['open_tasks']} tasks ({entry['estimated_hours']}h)."
                )

        scored = []
        for task in tasks:
            result = batch_results.get(task.id, {})
            score = PriorityScore(
                id=str(uuid.uuid4()),
                master_task_id=task.id,
                overall_score=result.get("overall_score", 5.0),
                severity_score=result.get("severity_score"),
                deadline_score=result.get("deadline_score"),
                production_impact_score=result.get("production_impact_score"),
                customer_impact_score=result.get("customer_impact_score"),
                dependency_score=result.get("dependency_score"),
                blocker_score=result.get("blocker_score"),
                business_impact_score=result.get("business_impact_score"),
                quality_factor_score=result.get("quality_factor_score"),
                explanation=result.get("explanation", ""),
                priority_reason=result.get("priority_reason", []),
            )
            self.db.add(score)
            scored.append((task, score))

        links = (
            self.db.query(TaskContextLink.master_task_id, SourceEvent.source)
            .join(SourceEvent, SourceEvent.id == TaskContextLink.source_event_id)
            .all()
        )
        task_sources: dict[str, set[str]] = {}
        for master_task_id, source in links:
            task_sources.setdefault(master_task_id, set()).add(source)

        # Active tasks rank above completed tasks when tied, then by descending overall_score
        scored.sort(
            key=lambda pair: (
                0 if (pair[0].status or "open").lower() != "done" else 1,
                -(pair[1].overall_score or 0.0),
            )
        )
        ranked = []
        for rank, (task, score) in enumerate(scored, start=1):
            score.rank = rank
            ranked.append(self._score_out(score, task, task_sources.get(task.id, set())))

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return {
            "total_ranked": len(ranked),
            "ranked_tasks": ranked,
            "workload": sorted(workload.values(), key=lambda w: w["open_tasks"], reverse=True),
        }

    def get_ranked(self):
        tasks = {task.id: task for task in self.db.query(MasterTask).all()}
        scores = self.db.query(PriorityScore).order_by(PriorityScore.rank).all()

        links = (
            self.db.query(TaskContextLink.master_task_id, SourceEvent.source)
            .join(SourceEvent, SourceEvent.id == TaskContextLink.source_event_id)
            .all()
        )
        task_sources: dict[str, set[str]] = {}
        for master_task_id, source in links:
            task_sources.setdefault(master_task_id, set()).add(source)

        return [
            self._score_out(score, tasks.get(score.master_task_id), task_sources.get(score.master_task_id, set()))
            for score in scores
        ]

    def _task_dict(self, task):
        return {
            "id": task.id,
            "title": task.title,
            "description": task.description,
            "task_type": task.task_type,
            "status": task.status or "open",
            "urgency": task.urgency,
            "deadline": task.deadline,
            "source_count": task.source_count,
        }

    def _score_out(self, score, task, sources=None):
        task_title = task.title if task else ""
        if sources is None and task:
            sources = [
                s[0]
                for s in self.db.query(SourceEvent.source)
                .join(TaskContextLink, TaskContextLink.source_event_id == SourceEvent.id)
                .filter(TaskContextLink.master_task_id == task.id)
                .distinct()
                .all()
            ]
        elif sources is None:
            sources = []

        platform_list = sorted(list(sources))
        return {
            "id": score.id,
            "rank": score.rank,
            "master_task_id": score.master_task_id,
            "task_id": score.master_task_id,
            "task_title": task_title,
            "title": task_title,
            "status": task.status if task else "open",
            "overall_score": score.overall_score,
            "score": score.overall_score,
            "priority_score": score.overall_score,
            "explanation": score.explanation,
            "priority_reason": score.priority_reason or [],
            "severity_score": score.severity_score,
            "deadline_score": score.deadline_score,
            "production_impact_score": score.production_impact_score,
            "customer_impact_score": score.customer_impact_score,
            "dependency_score": score.dependency_score,
            "blocker_score": score.blocker_score,
            "business_impact_score": score.business_impact_score,
            "quality_factor_score": score.quality_factor_score,
            "urgency": task.urgency if task else None,
            "task_type": task.task_type if task else None,
            "type": task.task_type if task else None,
            "assignee": task.assignee if task else None,
            "estimated_hours": task.estimated_hours if task else None,
            "source_count": task.source_count if task else 0,
            "source": platform_list[0] if platform_list else "manual",
            "platforms": platform_list,
            "agent_summary": (
                f"Priority matrix scored this from {task.source_count if task else 0} fused signal(s), "
                "balancing impact, deadline proximity, blockers, and quality score."
            ),
            "created_at": task.created_at.isoformat() if (task and task.created_at) else None,
        }
