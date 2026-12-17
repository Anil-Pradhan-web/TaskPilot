import json
import logging
import os
import uuid
from datetime import datetime, timedelta

from agents.agent_6_planning_agent import PlanningAgent
from app.config import settings
from app.models.daily_plan import DailyPlan, TimeSlot
from app.models.priority_score import PriorityScore
from app.models.source_event import SourceEvent
from app.models.task import MasterTask

WORKING_HOURS_PER_DAY = 8.0
logger = logging.getLogger("taskpilot.planning_service")


class PlanningService:
    """Stage 6 service: constraint-based daily & multi-day scheduling."""

    def __init__(self, db):
        self.db = db
        self.agent = PlanningAgent()

    def generate_plan(self, user_id, date, buffer_hours=1.0, commit: bool = True):
        logger.info(f"Generating daily plan for user={user_id} date={date} buffer_hours={buffer_hours}")
        old_plan_ids = [
            plan.id
            for plan in self.db.query(DailyPlan)
            .filter(DailyPlan.user_id == user_id, DailyPlan.plan_date == date)
            .all()
        ]
        if old_plan_ids:
            self.db.query(TimeSlot).filter(TimeSlot.daily_plan_id.in_(old_plan_ids)).delete(synchronize_session=False)
            self.db.query(DailyPlan).filter(DailyPlan.id.in_(old_plan_ids)).delete(synchronize_session=False)
            self.db.flush()

        meetings = self._meetings_for(date, user_id)
        available = max(0.0, WORKING_HOURS_PER_DAY - self._meeting_hours(meetings) - float(buffer_hours))
        ranked = self._ranked_tasks(exclude_date=date)

        result = self.agent.generate_plan(date, available, meetings, ranked, buffer_hours)

        plan = DailyPlan(
            id=str(uuid.uuid4()),
            user_id=user_id,
            plan_date=date,
            available_hours=result.get("available_hours", available),
            planned_hours=result.get("planned_hours", 0.0),
            buffer_hours=buffer_hours,
            load_status=result.get("load_status", "healthy"),
            recommendations=result.get("recommendations", []),
            overflow_tasks=result.get("overflow_tasks", []),
        )
        self.db.add(plan)
        self.db.flush()

        for slot in result.get("time_slots", []):
            self.db.add(
                TimeSlot(
                    id=str(uuid.uuid4()),
                    daily_plan_id=plan.id,
                    master_task_id=slot.get("task_id"),
                    start_time=slot.get("start_time", ""),
                    end_time=slot.get("end_time", ""),
                    slot_type=slot.get("slot_type", "task"),
                    priority_level=slot.get("priority_level", "normal"),
                    title=slot.get("title", ""),
                )
            )

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        logger.info(f"Daily plan committed successfully for date={date}")
        return self._plan_out(plan)

    def get_plan(self, date):
        plan = self.db.query(DailyPlan).filter(DailyPlan.plan_date == date).first()
        if not plan:
            return {"message": f"No plan found for date {date}", "time_slots": [], "plan_date": date, "not_found": True}
        return self._plan_out(plan)

    # ------------------------------------------------------------------ #
    # Calendar & Day Details
    # ------------------------------------------------------------------ #
    def get_calendar(self) -> dict:
        tasks = self.db.query(MasterTask).filter(MasterTask.deadline.isnot(None)).all()
        priorities = self._priority_map()

        calendar: dict[str, list] = {}
        for task in tasks:
            date_key = self._normalize_date(task.deadline)
            if not date_key:
                continue
            calendar.setdefault(date_key, []).append(
                {
                    "id": task.id,
                    "title": task.title,
                    "priority": priorities.get(task.id),
                    "deadline": task.deadline,
                    "status": task.status,
                }
            )

        for date_key in calendar:
            calendar[date_key].sort(key=lambda t: t["priority"] or 0, reverse=True)
        return calendar

    def get_day_details(self, date: str) -> list:
        plan = self.db.query(DailyPlan).filter(DailyPlan.plan_date == date).first()
        priorities = self._priority_map()

        if not plan:
            tasks = self.db.query(MasterTask).all()
            day_tasks = [
                {"title": t.title, "priority": priorities.get(t.id, 0.0)}
                for t in tasks
                if self._normalize_date(t.deadline) == date
            ]
            day_tasks.sort(key=lambda t: t["priority"] or 0, reverse=True)
            return day_tasks

        slots = self.db.query(TimeSlot).filter(TimeSlot.daily_plan_id == plan.id, TimeSlot.slot_type == "task").all()
        day_tasks = [
            {"title": slot.title, "priority": priorities.get(slot.master_task_id, 0.0)}
            for slot in slots
        ]
        day_tasks.sort(key=lambda t: t["priority"] or 0, reverse=True)
        return day_tasks

    # ------------------------------------------------------------------ #
    # Multi-Day Deadline-Aware Bin Packing
    # ------------------------------------------------------------------ #
    def schedule_unplanned_tasks(self, start_date: str, working_hours_per_day: float = WORKING_HOURS_PER_DAY) -> dict:
        tasks = (
            self.db.query(MasterTask)
            .filter(MasterTask.status != "done")
            .all()
        )
        priorities = self._priority_map()

        def sort_key(task):
            deadline = self._normalize_date(task.deadline) or "9999-12-31"
            priority = priorities.get(task.id, 0.0)
            return (deadline, -priority)

        tasks.sort(key=sort_key)

        schedule: dict[str, list] = {}
        day_load: dict[str, float] = {}
        run_start = self._normalize_date(start_date) or datetime.utcnow().strftime("%Y-%m-%d")

        for task in tasks:
            hours_remaining = float(task.estimated_hours or 1.0)
            deadline = self._normalize_date(task.deadline) or run_start
            cursor_date = datetime.strptime(run_start, "%Y-%m-%d")
            deadline_date = datetime.strptime(deadline, "%Y-%m-%d")
            if deadline_date < cursor_date:
                deadline_date = cursor_date

            while hours_remaining > 0 and cursor_date <= deadline_date:
                day_key = cursor_date.strftime("%Y-%m-%d")
                used = day_load.get(day_key, 0.0)
                available = working_hours_per_day - used
                if available > 0:
                    allocated = round(min(available, hours_remaining), 2)
                    schedule.setdefault(day_key, []).append(
                        {
                            "task_id": task.id,
                            "title": task.title,
                            "hours": allocated,
                        }
                    )
                    day_load[day_key] = used + allocated
                    hours_remaining = round(hours_remaining - allocated, 2)
                cursor_date += timedelta(days=1)

            if hours_remaining > 0:
                overflow_day = max(run_start, deadline_date.strftime("%Y-%m-%d"))
                schedule.setdefault(overflow_day, []).append(
                    {
                        "task_id": task.id,
                        "title": task.title,
                        "hours": hours_remaining,
                        "overflow": True,
                    }
                )

        return schedule

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _priority_map(self) -> dict[str, float]:
        return {p.master_task_id: p.overall_score for p in self.db.query(PriorityScore).all()}

    def _normalize_date(self, value) -> str | None:
        if not value or not isinstance(value, str):
            return None
        candidate = value.strip()[:10]
        try:
            datetime.strptime(candidate, "%Y-%m-%d")
            return candidate
        except ValueError:
            return None

    def _meetings_for(self, date, user_id):
        # Primary source: ingested calendar SourceEvents in SQLite
        cal_events = (
            self.db.query(SourceEvent)
            .filter(SourceEvent.source == "calendar")
            .all()
        )
        events = [e.metadata_json for e in cal_events if isinstance(e.metadata_json, dict)]

        # Fallback to disk only if calendar has not been ingested yet
        if not events:
            path = os.path.join(settings.DATA_DIR, "calendar.json")
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as handle:
                    events = json.load(handle)

        meetings = []
        for event in events:
            if event.get("date") != date:
                continue
            attendees = event.get("attendees") or []
            if user_id not in attendees:
                continue
            start_time = event.get("start_time")
            end_time = event.get("end_time")
            if not start_time or not end_time:
                continue
            meetings.append(
                {
                    "title": event.get("title", "Meeting"),
                    "start_time": start_time,
                    "end_time": end_time,
                }
            )
        return meetings

    def _meeting_hours(self, meetings):
        total = 0.0
        for meeting in meetings:
            try:
                start = datetime.strptime(meeting["start_time"], "%H:%M")
                end = datetime.strptime(meeting["end_time"], "%H:%M")
                if end > start:
                    total += (end - start).seconds / 3600.0
            except (KeyError, ValueError, TypeError):
                continue
        return total

    def _locked_task_ids(self, exclude_date):
        rows = (
            self.db.query(TimeSlot.master_task_id)
            .join(DailyPlan, TimeSlot.daily_plan_id == DailyPlan.id)
            .filter(
                DailyPlan.plan_date != exclude_date,
                TimeSlot.slot_type == "task",
                TimeSlot.master_task_id.isnot(None),
            )
            .distinct()
            .all()
        )
        return {row[0] for row in rows}

    def _ranked_tasks(self, exclude_date=None, include_done: bool = False):
        locked = self._locked_task_ids(exclude_date) if exclude_date else set()
        query = self.db.query(MasterTask)
        if not include_done:
            query = query.filter(MasterTask.status != "done")
        tasks = {task.id: task for task in query.all() if task.id not in locked}
        scores = self.db.query(PriorityScore).order_by(PriorityScore.rank).all()
        return [
            {
                "task_id": score.master_task_id,
                "title": tasks[score.master_task_id].title,
                "description": tasks[score.master_task_id].description,
                "status": tasks[score.master_task_id].status or "open",
                "urgency": tasks[score.master_task_id].urgency,
                "deadline": tasks[score.master_task_id].deadline,
                "estimated_hours": tasks[score.master_task_id].estimated_hours or 1.0,
                "score": score.overall_score,
                "rank": score.rank,
            }
            for score in scores
            if score.master_task_id in tasks
        ]

    def _plan_out(self, plan):
        slots = self.db.query(TimeSlot).filter(TimeSlot.daily_plan_id == plan.id).all()
        ranked_active = self._ranked_tasks(exclude_date=plan.plan_date, include_done=False)
        all_ranked_map = {
            score.master_task_id: {"score": score.overall_score, "rank": score.rank}
            for score in self.db.query(PriorityScore).all()
        }

        time_slots = [
            {
                "start_time": slot.start_time,
                "end_time": slot.end_time,
                "slot_type": slot.slot_type,
                "priority_level": slot.priority_level,
                "title": slot.title,
                "task_id": slot.master_task_id,
                "agent_reason": self._slot_reason(slot, all_ranked_map),
            }
            for slot in slots
        ]
        time_slots.sort(key=lambda x: x.get("start_time", ""))

        scheduled_tasks = []
        scheduled_ids = set()
        for slot in time_slots:
            tid = slot.get("task_id")
            if tid and tid not in scheduled_ids:
                scheduled_ids.add(tid)
                rank_info = all_ranked_map.get(tid)
                if rank_info:
                    scheduled_tasks.append(
                        {
                            "id": tid,
                            "title": slot["title"],
                            "priority_score": rank_info["score"],
                            "rank": rank_info["rank"],
                        }
                    )

        scheduled_tasks.sort(key=lambda x: x["rank"])
        top_tasks = scheduled_tasks[:3]

        remaining_tasks = [
            {
                "id": task["task_id"],
                "title": task["title"],
                "priority_score": task["score"],
                "rank": task["rank"],
            }
            for task in ranked_active
            if task["task_id"] not in scheduled_ids
        ][:12]

        return {
            "id": plan.id,
            "plan_date": plan.plan_date,
            "available_hours": plan.available_hours,
            "planned_hours": plan.planned_hours,
            "buffer_hours": plan.buffer_hours,
            "load_status": plan.load_status,
            "time_slots": time_slots,
            "time_blocks": time_slots,
            "schedule": time_slots,
            "top_priority_tasks": top_tasks,
            "remaining_tasks": remaining_tasks,
            "recommendations": plan.recommendations or [],
            "overflow_tasks": plan.overflow_tasks or [],
        }

    def _slot_reason(self, slot, ranked_map: dict):
        if slot.slot_type == "meeting":
            return "Calendar constraint: fixed meeting block protected from task overlap."
        if slot.slot_type == "buffer":
            return "Capacity buffer: scheduled recovery interval between deep-work blocks."

        ranked = ranked_map.get(slot.master_task_id)
        if ranked:
            return (
                f"Priority rank #{ranked['rank']} (score {ranked['score']}); "
                "packed into earliest non-overlapping focus window."
            )
        return "Scheduled into an available focus block after fixed calendar commitments."
