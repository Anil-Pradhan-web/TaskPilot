from datetime import datetime, timedelta
import logging

logger = logging.getLogger("taskpilot.planning_agent")


class PlanningAgent:
    """Stage 6: Deterministic constraint-based interval & bin-packing scheduler (zero LLM)."""

    def generate_plan(
        self,
        date: str,
        available_hours: float,
        meetings: list[dict],
        ranked_tasks: list[dict],
        buffer_hours: float = 1.0,
    ) -> dict:
        slots = []
        busy: list[tuple[str, str]] = []

        for meeting in meetings:
            ms = meeting.get("start_time")
            me = meeting.get("end_time")
            if not self._valid_time_pair(ms, me):
                continue
            busy.append((ms, me))
            slots.append(
                {
                    "start_time": ms,
                    "end_time": me,
                    "slot_type": "meeting",
                    "priority_level": "neutral",
                    "title": meeting.get("title", "Scheduled Meeting"),
                    "task_id": None,
                    "agent_reason": "Fixed calendar commitment; protected from task scheduling overlap.",
                }
            )

        cursor = datetime.strptime("09:00", "%H:%M")
        day_end = datetime.strptime("18:00", "%H:%M")
        planned = 0.0
        overflow = []
        rest_breaks_count = 0

        for task in ranked_tasks:
            est_hours = float(task.get("estimated_hours") or 1.0)
            score_val = float(task.get("score") or task.get("overall_score") or 0.0)
            # Allocate up to 2.0h focus block per day per task (minimum 0.75h)
            duration = round(min(2.0, max(0.75, est_hours)), 2)

            if round(planned + duration, 2) > round(available_hours, 2):
                # Allow fitting a remaining chunk >= 0.75h if task is high priority and capacity remains
                remaining_cap = round(available_hours - planned, 2)
                if remaining_cap >= 0.75 and score_val >= 7.5:
                    duration = remaining_cap
                else:
                    overflow.append(
                        {
                            "task_id": task.get("task_id") or task.get("id"),
                            "title": task.get("title"),
                            "reason": "Insufficient focus capacity remaining today",
                        }
                    )
                    continue

            slot = self._find_free_slot(cursor, day_end, duration, busy)
            if slot is None:
                overflow.append(
                    {
                        "task_id": task.get("task_id") or task.get("id"),
                        "title": task.get("title"),
                        "reason": "No contiguous free block available between meetings",
                    }
                )
                continue

            start, end = slot
            title_lower = (task.get("title") or "").lower()
            block_note = (
                f" (allocated {duration}h deep-work block of {est_hours}h est.)"
                if est_hours > duration
                else f" ({duration}h block)"
            )

            if score_val >= 9.0:
                reason = (
                    f"Critical priority ({round(score_val, 1)}/10) scheduled in earliest focus slot"
                    f"{block_note} to mitigate operational risk."
                )
            elif any(w in title_lower for w in ("incident", "outage", "error", "pool", "oom")):
                reason = f"High-severity incident scheduled early{block_note} to stabilize production."
            elif any(w in title_lower for w in ("ssl", "certificate", "xss", "patch", "cve")):
                reason = f"Security remediation prioritized{block_note} before compliance/expiry deadlines."
            else:
                reason = f"Scheduled by priority rank ({round(score_val, 1)}/10){block_note} into free focus window."

            slots.append(
                {
                    "start_time": start.strftime("%H:%M"),
                    "end_time": end.strftime("%H:%M"),
                    "slot_type": "task",
                    "priority_level": "critical" if score_val >= 8.0 else "normal",
                    "title": task.get("title"),
                    "task_id": task.get("task_id") or task.get("id"),
                    "agent_reason": reason,
                }
            )
            busy.append((start.strftime("%H:%M"), end.strftime("%H:%M")))
            planned = round(planned + duration, 2)

            if rest_breaks_count < 2:
                break_end = end + timedelta(minutes=15)
                if break_end <= day_end and not self._overlaps_busy(end, break_end, busy):
                    break_title = (
                        "Mid-Morning Coffee Break"
                        if rest_breaks_count == 0
                        else "Afternoon Decompression Break"
                    )
                    break_reason = (
                        "15-minute recovery buffer inserted after deep focus block to limit context-switch fatigue."
                    )
                    slots.append(
                        {
                            "start_time": end.strftime("%H:%M"),
                            "end_time": break_end.strftime("%H:%M"),
                            "slot_type": "buffer",
                            "priority_level": "neutral",
                            "title": break_title,
                            "task_id": None,
                            "agent_reason": break_reason,
                        }
                    )
                    busy.append((end.strftime("%H:%M"), break_end.strftime("%H:%M")))
                    cursor = break_end
                    rest_breaks_count += 1
                else:
                    cursor = end
            else:
                cursor = end

        slots.sort(key=lambda s: s["start_time"])
        load_status = "healthy"
        if overflow:
            load_status = "overloaded"
        elif available_hours > 0 and planned > available_hours * 0.75:
            load_status = "moderate"

        return {
            "available_hours": round(available_hours, 2),
            "planned_hours": round(planned, 2),
            "buffer_hours": round(buffer_hours, 2),
            "load_status": load_status,
            "time_slots": slots,
            "recommendations": self._build_recommendations(slots, overflow, ranked_tasks),
            "overflow_tasks": overflow,
        }

    def _build_recommendations(self, slots: list[dict], overflow: list[dict], ranked_tasks: list[dict]) -> list[str]:
        critical = [s for s in slots if s["slot_type"] == "task" and s["priority_level"] == "critical"]
        blocked = [t for t in ranked_tasks if (t.get("status") or "").lower() == "blocked"]
        recs = []
        if critical:
            recs.append(
                f"Lead with '{critical[0]['title']}' — highest-ranked critical block; protect it from interrupts."
            )
        else:
            recs.append("No critical-priority tasks queued today; use available blocks to clear standard backlog.")
        if blocked:
            recs.append(
                f"{len(blocked)} blocked task(s) detected (e.g., '{blocked[0]['title']}'); follow up on external dependencies."
            )
        if overflow:
            names = ", ".join(t["title"] for t in overflow[:2] if t.get("title"))
            recs.append(
                f"{len(overflow)} task(s) overflowed ({names}); defer to next sprint day or delegate."
            )
        else:
            recs.append("All active ranked work fits within capacity while preserving interrupt buffer.")
        return recs

    def _valid_time_pair(self, start_str: str | None, end_str: str | None) -> bool:
        if not start_str or not end_str:
            return False
        try:
            s = datetime.strptime(start_str, "%H:%M")
            e = datetime.strptime(end_str, "%H:%M")
            return e > s
        except ValueError:
            return False

    def _find_free_slot(self, cursor: datetime, day_end: datetime, duration_hours: float, busy: list[tuple[str, str]]):
        duration = timedelta(minutes=int(round(duration_hours * 60)))
        step = timedelta(minutes=15)
        candidate = cursor
        while candidate + duration <= day_end:
            end = candidate + duration
            if not self._overlaps_busy(candidate, end, busy):
                return candidate, end
            candidate += step
        return None

    def _overlaps_busy(self, start_dt: datetime, end_dt: datetime, busy: list[tuple[str, str]]) -> bool:
        for start, end in busy:
            try:
                busy_start = datetime.strptime(start, "%H:%M")
                busy_end = datetime.strptime(end, "%H:%M")
            except ValueError:
                continue
            if start_dt < busy_end and end_dt > busy_start:
                return True
        return False
