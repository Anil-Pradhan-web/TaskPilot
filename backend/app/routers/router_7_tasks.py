from datetime import datetime
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from agents.agent_4_quality_agent import QualityAgent
from app.database import get_db
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskContextLink
from app.schemas.common import APIResponse
from app.schemas.task import TaskCreateRequest, TaskStatusUpdate, TaskUpdateRequest
from app.services.agent_5_prioritization_service import PrioritizationService

router = APIRouter(prefix="/api/v1", tags=["tasks"])
logger = logging.getLogger("taskpilot.api")

WORKLOAD_MAX_OPEN_TASKS = 3
WORKLOAD_MAX_ESTIMATED_HOURS = 10.0
COMPLETED_TASK_STATUSES = {"done", "completed", "closed"}


def _is_completed_status(status: str | None) -> bool:
    return (status or "open").strip().lower() in COMPLETED_TASK_STATUSES


@router.get("/tasks", response_model=APIResponse)
async def get_tasks(
    status: str = Query(None),
    assignee: str = Query(None),
    source: str = Query(None, description="Comma-separated source filter, e.g. source=github,slack"),
    db: Session = Depends(get_db),
):
    try:
        query = db.query(MasterTask)
        if status:
            query = query.filter(MasterTask.status == status)
        if assignee:
            query = query.filter(MasterTask.assignee == assignee)
        tasks = query.all()

        source_map = _bulk_source_platforms(db)
        context_counts = _bulk_context_counts(db)
        priority_map = _bulk_priority_scores(db)

        requested_sources = None
        if source:
            requested_sources = {s.strip().lower() for s in source.split(",") if s.strip()}

        result = []
        for t in tasks:
            platforms = source_map.get(t.id, [])
            if requested_sources is not None:
                if not requested_sources & {p.lower() for p in platforms}:
                    continue
            result.append(
                _task_summary(
                    t,
                    platforms,
                    context_counts.get(t.id, 0),
                    priority_map.get(t.id),
                )
            )

        return APIResponse(success=True, data={"total": len(result), "tasks": result}, message="OK")
    except Exception as exc:
        logger.error(f"Tasks fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch tasks")


@router.get("/tasks/analytics/workload", response_model=APIResponse)
async def get_developer_workload(db: Session = Depends(get_db)):
    try:
        tasks = db.query(MasterTask).all()
        workload: dict[str, dict] = {}
        unassigned_open = 0

        for t in tasks:
            if _is_completed_status(t.status):
                continue
            if not t.assignee:
                unassigned_open += 1
                continue
            entry = workload.setdefault(
                t.assignee,
                {
                    "assignee": t.assignee,
                    "open_tasks": 0,
                    "blocked_tasks": 0,
                    "estimated_hours": 0.0,
                    "overloaded": False,
                },
            )
            entry["open_tasks"] += 1
            if (t.status or "").lower() == "blocked":
                entry["blocked_tasks"] += 1
            entry["estimated_hours"] = round(entry["estimated_hours"] + float(t.estimated_hours or 1.0), 2)

        for entry in workload.values():
            entry["overloaded"] = (
                entry["open_tasks"] > WORKLOAD_MAX_OPEN_TASKS
                or entry["estimated_hours"] > WORKLOAD_MAX_ESTIMATED_HOURS
            )

        developers = sorted(workload.values(), key=lambda x: (x["open_tasks"], x["estimated_hours"]), reverse=True)
        return APIResponse(
            success=True,
            data={"developers": developers, "unassigned_open": unassigned_open},
            message="OK",
        )
    except Exception as exc:
        logger.error(f"Workload analytics fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch workload analytics")


@router.post("/tasks", response_model=APIResponse)
def create_task(payload: TaskCreateRequest, db: Session = Depends(get_db)):
    try:
        now = datetime.utcnow()
        event_id = str(uuid.uuid4())
        source_name = (payload.source or "manual").strip().lower()
        event = SourceEvent(
            id=event_id,
            source=source_name,
            source_id=f"{source_name}-{event_id[:8]}",
            event_type="incident" if payload.task_type == "incident" else "manual",
            title=payload.title.strip(),
            content=payload.description.strip() or payload.title.strip(),
            author=payload.assignee or "user-001",
            timestamp=now,
            metadata_json=payload.model_dump(),
            ingestion_run_id="manual",
        )
        db.add(event)

        master = MasterTask(
            id=str(uuid.uuid4()),
            title=payload.title.strip(),
            description=payload.description.strip() or payload.title.strip(),
            task_type=payload.task_type,
            status=payload.status,
            assignee=payload.assignee,
            deadline=payload.deadline,
            urgency=payload.urgency,
            source_count=1,
            estimated_hours=payload.estimated_hours,
            fusion_run_id="manual",
        )
        db.add(master)
        db.flush()

        db.add(
            TaskContextLink(
                id=str(uuid.uuid4()),
                master_task_id=master.id,
                source_event_id=event.id,
                link_type="origin",
                similarity_score=1.0,
            )
        )

        qa = QualityAgent().evaluate(
            title=master.title,
            description=master.description or "",
            task_type=master.task_type or "",
            assignee=master.assignee or "",
            deadline=master.deadline or "",
            urgency=master.urgency or "medium",
            status=master.status or "open",
        )
        db.add(
            QualityReport(
                id=str(uuid.uuid4()),
                master_task_id=master.id,
                overall_score=qa["overall_score"],
                clear_title_score=qa["clear_title"],
                reproduction_steps_score=qa["reproduction_steps"],
                error_logs_score=qa["error_logs"],
                environment_score=qa["environment"],
                expected_behavior_score=qa["expected_behavior"],
                severity_score=qa["severity"],
                assignee_score=qa["assignee"],
                missing_info=qa["missing_info"],
                clarification_questions=qa["clarification_questions"],
                actionability=qa["actionability"],
            )
        )
        PrioritizationService(db).prioritize_all(commit=False)
        db.commit()

        score = db.query(PriorityScore).filter(PriorityScore.master_task_id == master.id).first()
        return APIResponse(
            success=True,
            data={
                "task": _task_summary(master, [source_name], 1, score),
                "priority": {
                    "overall_score": score.overall_score,
                    "rank": score.rank,
                } if score else None,
            },
            message="Task created and ranked deterministically",
        )
    except Exception as exc:
        db.rollback()
        logger.error(f"Task creation failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to create task")


@router.get("/tasks/{task_id}", response_model=APIResponse)
async def get_task_detail(task_id: str, db: Session = Depends(get_db)):
    try:
        task = db.query(MasterTask).filter(MasterTask.id == task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        quality = db.query(QualityReport).filter(QualityReport.master_task_id == task_id).first()
        priority = db.query(PriorityScore).filter(PriorityScore.master_task_id == task_id).first()
        links = db.query(TaskContextLink).filter(TaskContextLink.master_task_id == task_id).all()

        event_ids = [lnk.source_event_id for lnk in links if lnk.source_event_id]
        events_map = (
            {
                ev.id: ev
                for ev in db.query(SourceEvent).filter(SourceEvent.id.in_(event_ids)).all()
            }
            if event_ids
            else {}
        )

        context = []
        platforms = []
        for link in links:
            event = events_map.get(link.source_event_id)
            if event:
                if event.source not in platforms:
                    platforms.append(event.source)
                context.append(
                    {
                        "source": event.source,
                        "title": event.title,
                        "content": event.content[:200] if event.content else None,
                        "link_type": link.link_type,
                    }
                )

        result = {
            "task": _task_summary(task, platforms, len(links), priority),
            "quality": {
                "overall_score": quality.overall_score,
                "actionability": quality.actionability,
                "missing_info": quality.missing_info,
                "clarification_questions": quality.clarification_questions,
                "clear_title_score": quality.clear_title_score,
                "reproduction_steps_score": quality.reproduction_steps_score,
                "error_logs_score": quality.error_logs_score,
                "environment_score": quality.environment_score,
                "expected_behavior_score": quality.expected_behavior_score,
                "severity_score": quality.severity_score,
                "assignee_score": quality.assignee_score,
            } if quality else None,
            "priority": {
                "overall_score": priority.overall_score,
                "rank": priority.rank,
                "explanation": priority.explanation,
                "priority_reason": priority.priority_reason or [],
                "severity_score": priority.severity_score,
                "deadline_score": priority.deadline_score,
                "production_impact_score": priority.production_impact_score,
                "customer_impact_score": priority.customer_impact_score,
                "dependency_score": priority.dependency_score,
                "blocker_score": priority.blocker_score,
                "business_impact_score": priority.business_impact_score,
                "quality_factor_score": priority.quality_factor_score,
            } if priority else None,
            "context_links": context,
        }
        return APIResponse(success=True, data=result, message="OK")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Task detail fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch task detail")


@router.patch("/tasks/{task_id}", response_model=APIResponse)
def update_task(task_id: str, payload: TaskUpdateRequest, db: Session = Depends(get_db)):
    try:
        task = db.query(MasterTask).filter(MasterTask.id == task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            setattr(task, field, value)
        db.flush()

        PrioritizationService(db).prioritize_all(commit=False)
        db.commit()
        platforms = _source_platforms(db, task.id)
        priority = db.query(PriorityScore).filter(PriorityScore.master_task_id == task.id).first()
        return APIResponse(
            success=True,
            data={"task": _task_summary(task, platforms, _context_count(db, task.id), priority)},
            message="Task updated",
        )
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        logger.error(f"Task update failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to update task")


@router.post("/tasks/{task_id}/status", response_model=APIResponse)
def update_task_status(task_id: str, payload: TaskStatusUpdate, db: Session = Depends(get_db)):
    try:
        task = db.query(MasterTask).filter(MasterTask.id == task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        task.status = payload.status
        db.commit()
        logger.info(f"Updated status of task {task_id} to {payload.status}")
        return APIResponse(
            success=True,
            data={"task_id": task_id, "status": payload.status},
            message=f"Task status updated to {payload.status}",
        )
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        logger.error(f"Task status update failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to update task status")


def _task_summary(
    task: MasterTask,
    platforms: list[str],
    context_count: int,
    priority: PriorityScore | None = None,
) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "task_type": task.task_type,
        "type": task.task_type,
        "status": task.status,
        "assignee": task.assignee,
        "deadline": task.deadline,
        "urgency": task.urgency,
        "source_count": task.source_count,
        "estimated_hours": task.estimated_hours,
        "is_hidden": any(p in ("slack", "email", "meeting") for p in platforms),
        "sources": platforms,
        "source_platforms": platforms,
        "context_count": context_count,
        "agent_summary": _agent_summary(task.source_count, platforms),
        "priority_score": priority.overall_score if priority else None,
        "priority_rank": priority.rank if priority else None,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    }


def _bulk_priority_scores(db: Session) -> dict[str, PriorityScore]:
    return {score.master_task_id: score for score in db.query(PriorityScore).all()}


def _bulk_source_platforms(db: Session) -> dict[str, list[str]]:
    rows = (
        db.query(TaskContextLink.master_task_id, SourceEvent.source)
        .join(SourceEvent, SourceEvent.id == TaskContextLink.source_event_id)
        .all()
    )
    mapping: dict[str, list[str]] = {}
    for master_task_id, src in rows:
        bucket = mapping.setdefault(master_task_id, [])
        if src not in bucket:
            bucket.append(src)
    return mapping


def _bulk_context_counts(db: Session) -> dict[str, int]:
    rows = (
        db.query(TaskContextLink.master_task_id, func.count(TaskContextLink.id))
        .group_by(TaskContextLink.master_task_id)
        .all()
    )
    return {tid: count for tid, count in rows}


def _source_platforms(db: Session, task_id: str) -> list[str]:
    rows = (
        db.query(SourceEvent.source)
        .join(TaskContextLink, TaskContextLink.source_event_id == SourceEvent.id)
        .filter(TaskContextLink.master_task_id == task_id)
        .distinct()
        .all()
    )
    return [r[0] for r in rows]


def _context_count(db: Session, task_id: str) -> int:
    return db.query(TaskContextLink).filter(TaskContextLink.master_task_id == task_id).count()


def _agent_summary(source_count: int | None, platforms: list[str]) -> str:
    hidden = any(p in ("slack", "email", "meeting") for p in platforms)
    source_text = ", ".join(platforms) if platforms else "manual"
    if source_count and source_count > 1:
        return f"TF-IDF & Entity Fusion merged {source_count} related signals from {source_text}."
    if hidden:
        return f"Rule-based NLP parser extracted hidden work from {source_text}."
    return f"Ingestion adapter normalized this explicit task from {source_text}."
