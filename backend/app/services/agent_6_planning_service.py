from collections import Counter
from datetime import datetime, timedelta
import json
import logging
import math
import os
import uuid

from agents.agent_6_planning_agent import PlanningAgent
from app.config import settings
from app.models.daily_plan import DailyPlan, TimeSlot
from app.models.priority_score import PriorityScore
from app.models.source_event import SourceEvent
from app.models.task import MasterTask

WORKING_HOURS_PER_DAY = 8.0
logger = logging.getLogger("taskpilot.planning_service")


class PlanningService:
    """Stage 6 service: deterministic daily & multi-day scheduling."""

    def __init__(self, db):
        self.db = db
        self.agent = PlanningAgent()

    def generate_plan(self, user_id, date, buffer_hours=1.0, commit: bool = True):
        logger.info(f"Generating daily plan for user={user_id} date={date} buffer_hours={buffer_hours}")
        meetings = self._meetings_for(date, user_id)
        ranked = self._ranked_tasks(exclude_date=date, user_id=user_id)
        blocked = self._blocked_tasks()

        result = self.agent.generate_plan(
            date,
            meetings,
            ranked,
            buffer_hours=buffer_hours,
            blocked_tasks=blocked,
        )

        # One plan per (user_id, plan_date): update in place on regeneration.
        plan = (
            self.db.query(DailyPlan)
            .filter(DailyPlan.user_id == user_id, DailyPlan.plan_date == date)
            .first()
        )
        if plan is not None:
            self.db.query(TimeSlot).filter(TimeSlot.daily_plan_id == plan.id).delete(synchronize_session=False)
            self.db.flush()
        else:
            plan = DailyPlan(id=str(uuid.uuid4()), user_id=user_id, plan_date=date)
            self.db.add(plan)

        plan.available_hours = result.get("available_hours", 0.0)
        plan.planned_hours = result.get("planned_hours", 0.0)
        plan.buffer_hours = result.get("buffer_hours", buffer_hours)
        plan.load_status = result.get("load_status", "healthy")
        plan.recommendations = result.get("recommendations", [])
        plan.overflow_tasks = result.get("overflow_tasks", [])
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
        logger.info(
            f"Daily plan committed for user={user_id} date={date} "
            f"planned={plan.planned_hours}h available={plan.available_hours}h"
        )
        return self._plan_out(plan)

    def get_plan(self, date, user_id: str = "user-001"):
        plan = (
            self.db.query(DailyPlan)
            .filter(DailyPlan.plan_date == date, DailyPlan.user_id == user_id)
            .first()
        )
        if not plan:
            return {
                "message": f"No plan found for date {date}",
                "time_slots": [],
                "plan_date": date,
                "not_found": True,
            }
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

    def get_day_details(self, date: str, user_id: str = "user-001") -> list:
        plan = (
            self.db.query(DailyPlan)
            .filter(DailyPlan.plan_date == date, DailyPlan.user_id == user_id)
            .first()
        )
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
    def schedule_unplanned_tasks(
        self,
        start_date: str,
        working_hours_per_day: float = WORKING_HOURS_PER_DAY,
        horizon_days: int | None = None,
    ) -> dict:
        if working_hours_per_day <= 0:
            return {}

        tasks = (
            self.db.query(MasterTask)
            .filter(MasterTask.status != "done")
            .all()
        )
        tasks = [task for task in tasks if (task.status or "").lower() != "blocked"]
        priorities = self._priority_map()

        def sort_key(task):
            deadline = self._normalize_date(task.deadline) or "9999-12-31"
            return (deadline, -priorities.get(task.id, 0.0), task.id or "")

        tasks.sort(key=sort_key)

        run_start_str = self._normalize_date(start_date) or datetime.utcnow().strftime("%Y-%m-%d")
        run_start = datetime.strptime(run_start_str, "%Y-%m-%d")

        total_hours = sum(max(0.25, float(task.estimated_hours or 1.0)) for task in tasks)
        if horizon_days is None:
            horizon_days = max(14, int(math.ceil(total_hours / working_hours_per_day)) + 7)
        horizon_end = run_start + timedelta(days=max(1, horizon_days) - 1)

        schedule: dict[str, list] = {}
        day_load: dict[str, float] = {}
        task_days: dict[str, set[str]] = {}

        for task in tasks:
            hours_remaining = round(max(0.25, float(task.estimated_hours or 1.0)), 2)
            deadline_str = self._normalize_date(task.deadline)
            if deadline_str:
                deadline_dt = datetime.strptime(deadline_str, "%Y-%m-%d")
                limit_dt = deadline_dt if deadline_dt >= run_start else run_start
            else:
                limit_dt = horizon_end

            cursor_date = run_start
            while hours_remaining > 1e-9 and cursor_date <= limit_dt:
                day_key = cursor_date.strftime("%Y-%m-%d")
                used = day_load.get(day_key, 0.0)
                available = round(working_hours_per_day - used, 2)
                if available > 0:
                    allocated = round(min(available, hours_remaining), 2)
                    allocated = min(allocated, available)
                    if allocated > 0:
                        schedule.setdefault(day_key, []).append(
                            {
                                "task_id": task.id,
                                "title": task.title,
                                "hours": allocated,
                            }
                        )
                        task_days.setdefault(task.id, set()).add(day_key)
                        day_load[day_key] = round(used + allocated, 2)
                        hours_remaining = round(hours_remaining - allocated, 2)
                cursor_date += timedelta(days=1)

            if hours_remaining > 1e-9:
                # Single overflow row on a day where this task has no allocation yet.
                overflow_cursor = max(limit_dt, run_start)
                while overflow_cursor.strftime("%Y-%m-%d") in task_days.get(task.id, set()):
                    overflow_cursor += timedelta(days=1)
                overflow_day = overflow_cursor.strftime("%Y-%m-%d")
                schedule.setdefault(overflow_day, []).append(
                    {
                        "task_id": task.id,
                        "title": task.title,
                        "hours": round(hours_remaining, 2),
                        "overflow": True,
                    }
                )
                task_days.setdefault(task.id, set()).add(overflow_day)

        return {day: schedule[day] for day in sorted(schedule.keys())}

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

    def _locked_task_ids(self, exclude_date, user_id=None):
        query = (
            self.db.query(TimeSlot.master_task_id)
            .join(DailyPlan, TimeSlot.daily_plan_id == DailyPlan.id)
            .filter(
                DailyPlan.plan_date != exclude_date,
                TimeSlot.slot_type == "task",
                TimeSlot.master_task_id.isnot(None),
            )
        )
        if user_id:
            query = query.filter(DailyPlan.user_id == user_id)
        rows = query.distinct().all()
        return {row[0] for row in rows}

    def _ranked_tasks(self, exclude_date=None, include_done: bool = False, user_id=None):
        locked = self._locked_task_ids(exclude_date, user_id) if exclude_date else set()
        query = self.db.query(MasterTask)
        if not include_done:
            query = query.filter(MasterTask.status != "done")
        tasks = {
            task.id: task
            for task in query.all()
            if task.id not in locked
            and (include_done or (task.status or "").lower() != "blocked")
        }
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

    def _blocked_tasks(self):
        scores = {p.master_task_id: p for p in self.db.query(PriorityScore).all()}
        blocked = []
        for task in self.db.query(MasterTask).all():
            if (task.status or "").lower() != "blocked":
                continue
            score = scores.get(task.id)
            blocked.append(
                {
                    "task_id": task.id,
                    "title": task.title,
                    "status": "blocked",
                    "estimated_hours": task.estimated_hours or 1.0,
                    "score": score.overall_score if score else 0.0,
                    "rank": score.rank if score else 10**6,
                }
            )
        blocked.sort(key=lambda item: (item["rank"], item["task_id"]))
        return blocked

    def _plan_out(self, plan):
        slots = (
            self.db.query(TimeSlot)
            .filter(TimeSlot.daily_plan_id == plan.id)
            .all()
        )
        slots.sort(key=lambda s: (s.start_time or "", s.end_time or ""))
        ranked_active = self._ranked_tasks(exclude_date=plan.plan_date, user_id=plan.user_id)
        all_ranked_map = {
            score.master_task_id: {"score": score.overall_score, "rank": score.rank}
            for score in self.db.query(PriorityScore).all()
        }

        overflow_items = plan.overflow_tasks or []
        overflow_ids = {str(item.get("task_id")) for item in overflow_items if item.get("task_id")}

        task_slot_counts = Counter(
            slot.master_task_id
            for slot in slots
            if slot.slot_type == "task" and slot.master_task_id
        )
        seen_parts: Counter = Counter()
        time_slots = []
        for slot in slots:
            part_index = None
            part_total = None
            if slot.slot_type == "task" and slot.master_task_id:
                seen_parts[slot.master_task_id] += 1
                part_total = task_slot_counts[slot.master_task_id]
                if part_total > 1:
                    part_index = seen_parts[slot.master_task_id]
            entry = {
                "start_time": slot.start_time,
                "end_time": slot.end_time,
                "slot_type": slot.slot_type,
                "priority_level": slot.priority_level,
                "title": slot.title,
                "task_id": slot.master_task_id,
                "agent_reason": self._slot_reason(slot, all_ranked_map, part_index, part_total),
            }
            if part_index is not None:
                entry["part_index"] = part_index
                entry["part_total"] = part_total
            time_slots.append(entry)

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
            if task["task_id"] not in scheduled_ids and task["task_id"] not in overflow_ids
        ][:12]

        return {
            "id": plan.id,
            "plan_date": plan.plan_date,
            "user_id": plan.user_id,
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
            "overflow_tasks": overflow_items,
        }

    def _slot_reason(self, slot, ranked_map: dict, part_index=None, part_total=None):
        if slot.slot_type == "meeting":
            return "Calendar constraint: fixed meeting block protected from task overlap."
        if slot.slot_type == "buffer":
            if "interrupt buffer" in (slot.title or "").lower():
                return "Protected capacity buffer reserved for interruptions, overruns, and follow-ups."
            return "Recovery break reserved between deep-focus sessions to limit context-switch fatigue."

        ranked = ranked_map.get(slot.master_task_id)
        duration_minutes = self._duration_minutes(slot.start_time, slot.end_time)
        part_note = ""
        if part_total and part_total > 1 and part_index:
            part_note = f" (part {part_index}/{part_total})"
        if ranked:
            return (
                f"Priority rank #{ranked['rank']} (score {ranked['score']}); "
                f"{duration_minutes}-minute focus session{part_note} in earliest available window."
            )
        return f"Scheduled into an available {duration_minutes}-minute focus block{part_note}."

    def _duration_minutes(self, start_time: str, end_time: str) -> int:
        try:
            start = datetime.strptime(start_time, "%H:%M")
            end = datetime.strptime(end_time, "%H:%M")
            return max(0, int((end - start).total_seconds() // 60))
        except (TypeError, ValueError):
            return 0
