from collections import Counter
from datetime import datetime
import logging
import re
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agents.agent_2_extraction_agent import ExtractionAgent
from agents.agent_3_fusion_agent import FusionAgent
from app.database import get_db
from app.models.daily_plan import DailyPlan, TimeSlot
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskContextLink
from app.schemas.common import APIResponse
from app.services.agent_0_orchestrator_service import OrchestratorService

router = APIRouter(prefix="/api/v1", tags=["chat"])
logger = logging.getLogger("taskpilot.chat")

INJECT_COMMAND_RE = re.compile(
    r"^(?:/inject\b|inject\s+(?:p[01]\s+)?(?:task|incident|defect)?\b|add\s+(?:p[01]\s+)?task\b|new\s+(?:p[01]\s+)?(?:defect|incident)\b)\s*[:\-]?\s*(.+)$",
    flags=re.I | re.S,
)

ALLOWED_INJECT_SOURCES = {"incident", "slack", "github", "email", "manual"}


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    user_id: Optional[str] = Field(default=None, max_length=64)
    mode: Optional[str] = Field(default=None, max_length=32)
    title: Optional[str] = Field(default=None, max_length=200)
    description: Optional[str] = Field(default=None, max_length=4000)
    source: Optional[str] = Field(default=None, max_length=32)
    priority: Optional[str] = Field(default=None, max_length=32)
    assignee: Optional[str] = Field(default=None, max_length=100)
    deadline: Optional[str] = Field(default=None, max_length=64)
    estimated_hours: Optional[float] = Field(default=None, ge=0.25, le=100.0)
    context: Optional[dict] = None


def _normalize_priority(raw_priority: Optional[str], combined_text: str) -> str:
    val = (raw_priority or "").strip().lower()
    if val in ("p0", "critical", "sev0", "sev-0"):
        return "critical"
    if val in ("p1", "high", "urgent", "sev1", "sev-1"):
        return "high"
    if val in ("p2", "medium", "normal"):
        return "medium"
    if val in ("p3", "low"):
        return "low"

    lower = combined_text.lower()
    if any(w in lower for w in ("p0", "p1", "critical", "outage", "down", "urgent", "failing", "500", "503", "production")):
        return "critical" if any(w in lower for w in ("p0", "critical", "outage", "down")) else "high"
    return "high"


def _build_injection_payload(payload: ChatRequest, raw_body: str) -> dict:
    """Build normalized deterministic incident/task fields from structured form input or `/inject` text."""
    text = raw_body.strip()

    source = (payload.source or "").strip().lower()
    if not source:
        source = "incident"
        src_match = re.search(r"\b(?:via|from|on)\s+(github|slack|email|incident|manual)\b", text, flags=re.I)
        if src_match:
            source = src_match.group(1).lower()
            text = re.sub(r"\b(?:via|from|on)\s+(github|slack|email|incident|manual)\b", "", text, flags=re.I).strip(" ,:-")
    if source not in ALLOWED_INJECT_SOURCES:
        source = "incident"

    raw_title = (payload.title or "").strip() or (text.splitlines()[0].strip()[:120] if text else "") or "Injected Urgent Incident"
    raw_desc = (payload.description or "").strip() or raw_body.strip() or raw_title
    priority = _normalize_priority(payload.priority, f"{raw_title} {raw_desc}")

    extractor = ExtractionAgent()
    extracted = extractor.extract_explicit_task(
        source,
        {
            "title": raw_title,
            "description": raw_desc,
            "priority": priority,
            "assignee": payload.assignee,
            "deadline": payload.deadline,
            "due_date": payload.deadline,
            "type": "Incident" if source in ("incident", "manual") else source,
            "status": "open",
        },
    )

    est_hours = payload.estimated_hours if payload.estimated_hours is not None else extracted.get("estimated_hours", 2.0)
    return {
        "title": extracted["title"],
        "description": extracted["description"],
        "source": source,
        "priority": priority,
        "assignee": payload.assignee.strip() if (payload.assignee and payload.assignee.strip()) else extracted.get("assignee"),
        "deadline": payload.deadline.strip() if (payload.deadline and payload.deadline.strip()) else extracted.get("deadline"),
        "estimated_hours": est_hours,
        "task_type": extracted.get("task_type") or "Incident",
    }


def _generate_deterministic_telemetry_reply(user_query: str, tasks, qualities, priorities, plans, plan_slots=None) -> str:
    query_lower = user_query.lower().strip()
    task_map = {t.id: t for t in tasks}

    if query_lower in ("help", "/help", "commands", "?"):
        return (
            "### Quick Commands\n\n"
            "* **Report Urgent Task**: Use the form above or type `/inject Payment webhook timeout 503 via slack`\n"
            "* **Priority Queue**: `top priorities` or `show P1 tasks`\n"
            "* **Task Health**: `show deficient quality tasks`\n"
            "* **Daily Schedule**: `what is today's schedule?`\n"
            "* **Workspace Overview**: `task statistics` or `team workload`\n"
            "* **Task Search**: Type keywords from any task title"
        )

    if any(phrase in query_lower for phrase in ("deficient", "quality", "missing info", "needs info", "audit", "lint")):
        deficient = [q for q in qualities if q.actionability != "actionable" or q.overall_score < 55]
        if not deficient:
            return "### Task Health Summary\n\nAll tasks currently have clear actionability details."
        lines = []
        for q in sorted(deficient, key=lambda x: x.overall_score)[:6]:
            t = task_map.get(q.master_task_id)
            title = t.title if t else q.master_task_id
            missing = ", ".join(q.missing_info or []) or "unspecified details"
            lines.append(f"* **{title}** — Health: `{q.overall_score}%` (`{q.actionability}`), Missing: *{missing}*")
        return (
            f"### Tasks Needing Details ({len(deficient)} found)\n\n"
            + "\n".join(lines)
        )

    if any(phrase in query_lower for phrase in ("how many", "total task", "task count", "number of task", "statistics", "overview", "workload", "assignee")):
        open_count = sum(1 for t in tasks if (t.status or "").lower() in ("open", "pending", "in_progress"))
        blocked_count = sum(1 for t in tasks if (t.status or "").lower() == "blocked")
        closed_count = sum(1 for t in tasks if (t.status or "").lower() in ("completed", "closed", "done"))
        assignee_counts = Counter(
            (t.assignee or "Unassigned")
            for t in tasks
            if (t.status or "").lower() not in ("completed", "closed", "done")
        )
        load_lines = "\n".join(
            f"* **{owner}**: {cnt} active task(s)"
            for owner, cnt in assignee_counts.most_common(5)
        )
        return (
            f"### Workspace Overview\n\n"
            f"* **Total Tasks**: **{len(tasks)}**\n"
            f"* **Open / In Progress**: **{open_count}**\n"
            f"* **Blocked**: **{blocked_count}**\n"
            f"* **Done / Closed**: **{closed_count}**\n"
            f"* **Ranked Tasks**: **{len(priorities)}**\n\n"
            f"**Active Workload Distribution**:\n{load_lines or '* None'}"
        )

    if any(phrase in query_lower for phrase in ("blocked", "blocker")):
        blocked = [t for t in tasks if (t.status or "").lower() == "blocked"]
        if not blocked:
            return "### Blocked Tasks\n\nZero blocked tasks right now."
        lines = "\n".join(
            f"* **{t.title}** — Assignee: `{t.assignee or 'Unassigned'}` | Est: `{t.estimated_hours or 1.0}h`"
            for t in blocked[:8]
        )
        return f"### Blocked Tasks ({len(blocked)} found)\n\n{lines}"

    if any(phrase in query_lower for phrase in ("priority", "priorities", "top task", "leaderboard", "highest", "rank", "important", "p1", "p0", "urgent")):
        lines = []
        for p in priorities[:6]:
            t_item = task_map.get(p.master_task_id)
            t_title = t_item.title if t_item else "Unknown Task"
            t_status = (t_item.status or "open").upper() if t_item else "OPEN"
            lines.append(f"{p.rank}. **{t_title}** — Score: `{p.overall_score}/10` (`{t_status}`)")
        top_block = "\n".join(lines) if lines else "No priorities calculated yet. Sync tasks to rank items."
        return f"### Top Ranked Priorities\n\n{top_block}"

    if any(phrase in query_lower for phrase in ("plan", "schedule", "today", "daily", "calendar", "agenda")):
        if plans:
            task_slots = [s for s in (plan_slots or []) if s.slot_type == "task"]
            return (
                f"### Daily Schedule ({plans.plan_date})\n\n"
                f"* **Workload**: `{plans.load_status.upper()}`\n"
                f"* **Available Focus Hours**: `{plans.available_hours} hrs`\n"
                f"* **Planned Hours**: `{plans.planned_hours} hrs` across **{len(task_slots)}** scheduled blocks\n\n"
                f"Open **Daily Planner** to inspect time blocks and upcoming items."
            )
        return "### Daily Schedule\n\nNo daily plan generated yet. Sync tasks to build your schedule."

    # Rank matching tasks across workspace
    task_docs = [
        {"id": t.id, "title": t.title or "", "description": t.description or ""}
        for t in tasks
    ]
    fusion = FusionAgent()
    matches = fusion.search_tasks(user_query, task_docs, top_k=3)

    if matches:
        best_doc, match_score = matches[0]
        best_task = task_map.get(best_doc["id"])
        if best_task:
            p_item = next((p for p in priorities if p.master_task_id == best_task.id), None)
            q_item = next((q for q in qualities if q.master_task_id == best_task.id), None)
            rank_info = f"Rank **#{p_item.rank}** (Score: **{p_item.overall_score}/10**)" if p_item else "Unranked"
            quality_info = f"{q_item.overall_score}% (`{q_item.actionability}`)" if q_item else "N/A"
            explanation = f"\n\n**Rationale**: {p_item.explanation}" if p_item and p_item.explanation else ""
            desc_info = f"\n\n**Description**: {best_task.description}" if best_task.description else ""
            other_matches = ""
            if len(matches) > 1:
                alts = [f"`{m[0]['title']}` ({int(m[1] * 100)}%)" for m in matches[1:]]
                other_matches = f"\n\n**Related Tasks**: {', '.join(alts)}"
            return (
                f"### Task Match\n\n"
                f"* **Title**: {best_task.title}\n"
                f"* **Status**: `{(best_task.status or 'open').upper()}` | **Assignee**: `{best_task.assignee or 'Unassigned'}`\n"
                f"* **Priority**: {rank_info} | **Health**: {quality_info}\n"
                f"* **Type**: `{best_task.task_type}` | **Est. Hours**: `{best_task.estimated_hours or 1.0}h`"
                f"{desc_info}"
                f"{explanation}"
                f"{other_matches}"
            )

    top_summary = "\n".join(
        f"* **Rank #{p.rank}**: {task_map[p.master_task_id].title if p.master_task_id in task_map else 'Unknown'} (`{p.overall_score}/10`)"
        for p in priorities[:3]
    )
    return (
        f"### Workspace Assistant\n\n"
        f"Tracking **{len(tasks)} tasks**.\n\n"
        f"**Top Priorities**:\n{top_summary or '* None'}\n\n"
        f"**Try asking**:\n"
        f"* *\"top priorities\"*, *\"show deficient quality tasks\"*, *\"blocked tasks\"*, *\"today's schedule\"*, or *\"task statistics\"*.\n"
        f"* Or use the **Report Urgent Task** form above to add an incident."
    )


@router.post("/chat", response_model=APIResponse)
def chat_message(payload: ChatRequest, db: Session = Depends(get_db)):
    user_query = payload.message.strip()
    inject_match = INJECT_COMMAND_RE.match(user_query)
    is_inject = (payload.mode or "").strip().lower() == "inject" or bool(inject_match)

    # 1. Deterministic Incident / P1 Task Injection (Zero LLM)
    if is_inject:
        try:
            raw_body = (
                inject_match.group(1).strip()
                if inject_match
                else (payload.description or payload.title or user_query)
            )
            parsed = _build_injection_payload(payload, raw_body)
            event_id = str(uuid.uuid4())
            now = datetime.utcnow()

            new_event = SourceEvent(
                id=event_id,
                source=parsed["source"],
                source_id=f"inject-{event_id[:8]}",
                event_type="incident" if parsed["source"] in ("incident", "manual") else parsed["source"],
                title=parsed["title"],
                content=parsed["description"],
                author=parsed["assignee"] or (payload.user_id or "").strip() or "user-001",
                timestamp=now,
                metadata_json={
                    "id": f"inject-{event_id[:8]}",
                    "title": parsed["title"],
                    "subject": parsed["title"],
                    "body": parsed["description"],
                    "description": parsed["description"],
                    "content": parsed["description"],
                    "priority": parsed["priority"],
                    "severity": "P0" if parsed["priority"] == "critical" else ("P1" if parsed["priority"] == "high" else "P2"),
                    "assignee": parsed["assignee"],
                    "due_date": parsed["deadline"],
                    "deadline": parsed["deadline"],
                    "estimated_hours": parsed["estimated_hours"],
                    "type": parsed["task_type"],
                    "status": "open",
                    "explicit": True,
                },
                ingestion_run_id="chat-inject",
            )
            db.add(new_event)
            db.commit()

            orchestrator = OrchestratorService(db)
            run_res = orchestrator.run_full_pipeline(incremental=True)
            if run_res.get("status") != "completed":
                raise RuntimeError("Incremental pipeline failed during injection")

            link = db.query(TaskContextLink).filter(TaskContextLink.source_event_id == event_id).first()
            score_item = None
            priority_info = ""
            if link:
                score_item = db.query(PriorityScore).filter(PriorityScore.master_task_id == link.master_task_id).first()
                if score_item:
                    priority_info = (
                        f" Prioritized at **{score_item.overall_score}/10** "
                        f"and ranked **#{score_item.rank}** on the leaderboard."
                    )

            assignee_txt = f" | **Assignee**: `{parsed['assignee']}`" if parsed.get("assignee") else ""
            reply = (
                f"**Urgent Task Added**\n\n"
                f"* **Title**: {parsed['title']}\n"
                f"* **Source**: `{parsed['source'].upper()}` | **Priority**: `{parsed['priority'].upper()}`"
                f"{assignee_txt}\n\n"
                f"Backlog priorities and daily schedule have been updated.{priority_info}"
            )
            return APIResponse(
                success=True,
                data={
                    "reply": reply,
                    "mode": "inject",
                    "injected": True,
                    "task_id": link.master_task_id if link else None,
                    "title": parsed["title"],
                    "source": parsed["source"],
                    "priority": parsed["priority"],
                    "rank": score_item.rank if score_item else None,
                    "overall_score": score_item.overall_score if score_item else None,
                    "engine": "deterministic_pipeline",
                },
                message="Event injected and pipeline re-run",
            )
        except Exception as err:
            db.rollback()
            logger.error(f"Deterministic incident injection failed: {err}")
            raise HTTPException(status_code=500, detail="Failed to inject incident event")

    # 2. Deterministic Workspace Telemetry & TF-IDF Lookup (Zero LLM)
    try:
        tasks = db.query(MasterTask).all()
        qualities = db.query(QualityReport).all()
        priorities = db.query(PriorityScore).order_by(PriorityScore.rank).all()
        plans = db.query(DailyPlan).order_by(DailyPlan.plan_date.desc()).first()
        plan_slots = (
            db.query(TimeSlot).filter(TimeSlot.daily_plan_id == plans.id).all()
            if plans
            else []
        )

        reply = _generate_deterministic_telemetry_reply(
            user_query, tasks, qualities, priorities, plans, plan_slots=plan_slots
        )
        return APIResponse(
            success=True,
            data={
                "reply": reply,
                "mode": "telemetry",
                "injected": False,
                "engine": "deterministic_tfidf_telemetry",
            },
            message="Response generated from deterministic telemetry",
        )
    except Exception as err:
        logger.error(f"Error handling telemetry query: {err}")
        raise HTTPException(status_code=500, detail="Failed to process telemetry request")
