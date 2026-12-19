from collections import defaultdict
import logging

logger = logging.getLogger("taskpilot.planning_agent")


class PlanningAgent:
    """Stage 6: Deterministic interval-based daily scheduler (zero LLM).

    Scheduling rules:
    - Work window is 09:00-18:00 in 15-minute increments.
    - Fixed meetings are protected and never overlap focus/buffer slots.
    - The requested interrupt buffer is reserved as explicit protected slot(s).
    - Only open tasks are scheduled; done and blocked tasks are excluded.
    - Tasks are packed by priority rank across free intervals, max 2h per focus
      session, with 15-minute recovery breaks between heavy sessions.
    - Long tasks can span multiple sessions in the same day (labelled Part x/y),
      but only fully scheduled tasks appear in the day's agenda.
    """

    WORKDAY_START_MINUTES = 9 * 60
    WORKDAY_END_MINUTES = 18 * 60
    MAX_FOCUS_MINUTES = 120
    MIN_CHUNK_MINUTES = 30
    BREAK_MINUTES = 15
    GRID_MINUTES = 15

    def generate_plan(
        self,
        date: str,
        meetings: list[dict],
        ranked_tasks: list[dict],
        buffer_hours: float = 1.0,
        blocked_tasks: list[dict] | None = None,
    ) -> dict:
        buffer_hours = max(0.0, float(buffer_hours or 0.0))
        blocked_tasks = blocked_tasks or []

        # 1. Parse, dedupe, and clip meetings to the workday.
        meeting_slots, meeting_intervals = self._parse_meetings(meetings)

        # 2. Free workday intervals after removing meetings.
        free_segments = self._subtract_intervals(
            [(self.WORKDAY_START_MINUTES, self.WORKDAY_END_MINUTES)],
            self._merge_intervals(meeting_intervals),
        )

        # 3. Reserve the interrupt buffer from the end of the free time.
        buffer_minutes = min(
            int(round(buffer_hours * 60)),
            sum(max(0, end - start) for start, end in free_segments),
        )
        buffer_intervals, focus_segments = self._reserve_buffer(free_segments, buffer_minutes)
        buffer_intervals = self._merge_intervals(buffer_intervals)

        available_minutes = sum(max(0, end - start) for start, end in focus_segments)

        # 4. Build schedulable task state in priority order (dedupe task IDs).
        tasks_state = []
        seen_task_ids = set()
        for task in ranked_tasks:
            status = (task.get("status") or "open").lower()
            if status in ("done", "blocked"):
                continue
            task_id = task.get("task_id") or task.get("id")
            if not task_id or task_id in seen_task_ids:
                continue
            seen_task_ids.add(task_id)
            est_minutes = self._round_to_grid(
                max(self.GRID_MINUTES, float(task.get("estimated_hours") or 1.0) * 60)
            )
            tasks_state.append(
                {
                    "task_id": task_id,
                    "title": task.get("title") or "Untitled task",
                    "score": float(task.get("score") or task.get("overall_score") or 0.0),
                    "rank": task.get("rank"),
                    "estimated_hours": round(est_minutes / 60.0, 2),
                    "total_minutes": est_minutes,
                    "remaining_minutes": est_minutes,
                    "scheduled_minutes": 0,
                    "started": False,
                    "slots": [],
                }
            )

        # 5. Allocate tasks into chronological focus segments.
        task_slots = []
        break_slots = []
        for seg_index, (seg_start, seg_end) in enumerate(focus_segments):
            cursor = seg_start
            while cursor + self.GRID_MINUTES <= seg_end:
                capacity = self._remaining_capacity_estimate(focus_segments, seg_index, cursor)
                state = self._pick_task(tasks_state, capacity)
                if state is None:
                    break

                available = seg_end - cursor
                if available < self.GRID_MINUTES:
                    break

                chunk = self._choose_chunk(state["remaining_minutes"], available)
                if chunk is None:
                    # The current segment is too small for a valid chunk; try later segment.
                    break

                start, end = cursor, cursor + chunk
                is_first_chunk = not state["started"]
                state["started"] = True
                state["remaining_minutes"] -= chunk
                state["scheduled_minutes"] += chunk

                slot = {
                    "start_time": self._format_minutes(start),
                    "end_time": self._format_minutes(end),
                    "slot_type": "task",
                    "priority_level": "critical" if state["score"] >= 8.0 else "normal",
                    "title": state["title"],
                    "task_id": state["task_id"],
                    "_state": state,
                    "_minutes": chunk,
                    "_is_first": is_first_chunk,
                }
                state["slots"].append(slot)
                task_slots.append(slot)
                cursor = end

                more_work = any(t["remaining_minutes"] > 0 for t in tasks_state)
                if (
                    more_work
                    and chunk >= 60
                    and (seg_end - cursor) >= (self.BREAK_MINUTES + self.MIN_CHUNK_MINUTES)
                ):
                    break_start, break_end = cursor, cursor + self.BREAK_MINUTES
                    break_slots.append(
                        {
                            "start_time": self._format_minutes(break_start),
                            "end_time": self._format_minutes(break_end),
                            "slot_type": "buffer",
                            "priority_level": "neutral",
                            "title": self._break_title(break_start),
                            "task_id": None,
                            "agent_reason": (
                                "Recovery break inserted after a deep-focus session to limit "
                                "context-switch fatigue."
                            ),
                            "_after_task_id": state["task_id"],
                        }
                    )
                    cursor = break_end

        # Safety fallback: never leave a partially scheduled task in both agenda and overflow.
        for state in tasks_state:
            if state["scheduled_minutes"] > 0 and state["remaining_minutes"] > 0:
                logger.warning(
                    "Rolling back partial schedule for task=%s to preserve disjoint agenda/overflow",
                    state["task_id"],
                )
                task_slots = [slot for slot in task_slots if slot["_state"] is not state]
                state["scheduled_minutes"] = 0
                state["remaining_minutes"] = state["total_minutes"]
                state["started"] = False
                state["slots"] = []
                # Drop an orphaned break that immediately followed a rolled-back chunk.
                break_slots = [
                    slot for slot in break_slots if slot.get("_after_task_id") != state["task_id"]
                ]

        # 6. Annotate sessions with part numbers and human-readable reasons.
        slots_by_task = defaultdict(list)
        for slot in task_slots:
            slots_by_task[slot["task_id"]].append(slot)
        for task_id, slots in slots_by_task.items():
            slots.sort(key=lambda s: s["start_time"])
            total_parts = len(slots)
            for idx, slot in enumerate(slots, start=1):
                state = slot["_state"]
                slot["part_index"] = idx if total_parts > 1 else None
                slot["part_total"] = total_parts if total_parts > 1 else None
                slot["agent_reason"] = self._task_reason(
                    state, slot["_minutes"], idx, total_parts, slot["_is_first"]
                )

        # 7. Build final slot list (meetings + buffer + tasks + breaks).
        meeting_slot_dicts = []
        for meeting in meeting_slots:
            meeting_slot_dicts.append(
                {
                    "start_time": self._format_minutes(meeting["start_minutes"]),
                    "end_time": self._format_minutes(meeting["end_minutes"]),
                    "slot_type": "meeting",
                    "priority_level": "neutral",
                    "title": meeting["title"],
                    "task_id": None,
                    "agent_reason": "Fixed calendar commitment; protected from task scheduling overlap.",
                }
            )

        buffer_slot_dicts = []
        for start, end in buffer_intervals:
            buffer_slot_dicts.append(
                {
                    "start_time": self._format_minutes(start),
                    "end_time": self._format_minutes(end),
                    "slot_type": "buffer",
                    "priority_level": "neutral",
                    "title": "Protected Interrupt Buffer",
                    "task_id": None,
                    "agent_reason": (
                        "Protected capacity buffer reserved for interruptions, overruns, and follow-ups."
                    ),
                }
            )

        clean_task_slots = [self._strip_internal(slot) for slot in task_slots]
        clean_break_slots = [self._strip_internal(slot) for slot in break_slots]
        all_slots = meeting_slot_dicts + buffer_slot_dicts + clean_task_slots + clean_break_slots
        all_slots.sort(key=lambda s: (s["start_time"], s["end_time"]))

        planned_minutes = sum(slot["scheduled_minutes"] for slot in tasks_state)
        overflow = self._build_overflow(tasks_state, blocked_tasks)
        open_deferred = sum(
            1
            for t in tasks_state
            if t["scheduled_minutes"] == 0 and t["remaining_minutes"] > 0
        )
        recommendations = self._build_recommendations(
            clean_task_slots, blocked_tasks, open_deferred, tasks_state
        )

        if open_deferred > 0:
            load_status = "overloaded"
        elif available_minutes > 0 and planned_minutes >= available_minutes * 0.75:
            load_status = "moderate"
        else:
            load_status = "healthy"

        return {
            "available_hours": round(available_minutes / 60.0, 2),
            "planned_hours": round(planned_minutes / 60.0, 2),
            "buffer_hours": round(buffer_minutes / 60.0, 2),
            "load_status": load_status,
            "time_slots": all_slots,
            "recommendations": recommendations,
            "overflow_tasks": overflow,
        }

    # ------------------------------------------------------------------ #
    # Task packing helpers
    # ------------------------------------------------------------------ #
    def _pick_task(self, tasks_state: list[dict], capacity_estimate: int):
        """Pick the highest-priority task that can be fully scheduled or resumed."""
        for state in tasks_state:
            if state["remaining_minutes"] <= 0:
                continue
            if state["started"] or state["remaining_minutes"] <= capacity_estimate:
                return state
        return None

    def _choose_chunk(self, remaining: int, available: int) -> int | None:
        """Choose a 15-minute-aligned chunk, avoiding tiny tail fragments when possible."""
        if available < self.GRID_MINUTES:
            return None
        chunk = min(remaining, self.MAX_FOCUS_MINUTES, available)
        if chunk <= 0:
            return None
        if chunk < remaining:
            remainder = remaining - chunk
            if 0 < remainder < self.MIN_CHUNK_MINUTES:
                reduced = remaining - self.MIN_CHUNK_MINUTES
                if reduced >= self.MIN_CHUNK_MINUTES:
                    chunk = min(reduced, available)
            if chunk < self.MIN_CHUNK_MINUTES:
                return None
        elif chunk < self.GRID_MINUTES:
            return None
        return int(chunk)

    def _remaining_capacity_estimate(self, focus_segments, seg_index: int, cursor: int) -> int:
        raw = max(0, focus_segments[seg_index][1] - cursor)
        raw += sum(max(0, end - start) for start, end in focus_segments[seg_index + 1 :])
        # Conservatively account for one 15-minute break per ~2h15m of focus time.
        breaks = self.BREAK_MINUTES * (raw // (self.MAX_FOCUS_MINUTES + self.BREAK_MINUTES))
        return max(0, raw - breaks)

    def _task_reason(self, state: dict, minutes: int, part: int, total_parts: int, is_first: bool) -> str:
        score = round(state["score"], 1)
        duration_text = f"{minutes} min" if minutes < 60 else f"{round(minutes / 60.0, 2):g} h"
        if total_parts > 1:
            session_text = f" (part {part}/{total_parts}{' - starts task' if is_first else ' - continues task'})"
        else:
            session_text = ""
        if state["score"] >= 9.0:
            lead = f"Critical priority rank (score {score}/10) scheduled in earliest available focus window"
        elif state["score"] >= 8.0:
            lead = f"High priority rank (score {score}/10) scheduled in earliest available focus window"
        else:
            lead = f"Priority-ranked work (score {score}/10) placed in earliest available focus window"
        return f"{lead}: {duration_text} focus session{session_text}."

    # ------------------------------------------------------------------ #
    # Overflow and recommendations
    # ------------------------------------------------------------------ #
    def _build_overflow(self, tasks_state: list[dict], blocked_tasks: list[dict]) -> list[dict]:
        overflow = []
        for state in tasks_state:
            if state["remaining_minutes"] <= 0:
                continue
            reason = (
                "Insufficient focus capacity remaining today after meetings, protected buffer, "
                "and higher-priority work; defer to the next workday."
            )
            overflow.append(
                {
                    "task_id": state["task_id"],
                    "title": state["title"],
                    "reason": reason,
                    "remaining_hours": round(state["remaining_minutes"] / 60.0, 2),
                    "blocked": False,
                    "rank": state["rank"],
                }
            )
        for task in blocked_tasks:
            overflow.append(
                {
                    "task_id": task.get("task_id") or task.get("id"),
                    "title": task.get("title") or "Untitled task",
                    "reason": "Blocked by an external dependency; resolve the blocker before scheduling.",
                    "remaining_hours": task.get("estimated_hours"),
                    "blocked": True,
                    "rank": task.get("rank"),
                }
            )
        overflow.sort(
            key=lambda item: (
                item["rank"] if item.get("rank") is not None else 10**9,
                item.get("task_id") or "",
            )
        )
        return overflow

    def _build_recommendations(
        self,
        task_slots: list[dict],
        blocked_tasks: list[dict],
        open_deferred: int,
        tasks_state: list[dict],
    ) -> list[str]:
        recs = []
        if task_slots:
            first = sorted(task_slots, key=lambda s: (s["start_time"], s["end_time"]))[0]
            recs.append(
                f"Lead with '{first['title']}' — highest-priority scheduled focus block; protect it from interrupts."
            )
        else:
            recs.append("No schedulable open tasks fit today's focus capacity; use the buffer for follow-ups.")

        if blocked_tasks:
            first_blocked = blocked_tasks[0].get("title") or "blocked task"
            recs.append(
                f"{len(blocked_tasks)} blocked task(s) detected (e.g., '{first_blocked}'); "
                "resolve external dependencies before scheduling."
            )

        deferred_titles = [
            t["title"]
            for t in tasks_state
            if t["scheduled_minutes"] == 0 and t["remaining_minutes"] > 0
        ][:2]
        if open_deferred:
            names = ", ".join(f"'{title}'" for title in deferred_titles if title)
            suffix = f" ({names})" if names else ""
            recs.append(
                f"{open_deferred} open task(s) deferred beyond today's focus capacity{suffix}; "
                "move them to the next workday or rebalance owners."
            )
        elif not blocked_tasks:
            recs.append("All active ranked work fits within today's focus capacity while preserving the interrupt buffer.")

        return recs

    # ------------------------------------------------------------------ #
    # Time interval helpers
    # ------------------------------------------------------------------ #
    def _parse_meetings(self, meetings: list[dict]):
        meeting_slots = []
        intervals = []
        seen = set()
        for meeting in meetings or []:
            start_raw = meeting.get("start_time")
            end_raw = meeting.get("end_time")
            start = self._parse_minutes(start_raw)
            end = self._parse_minutes(end_raw)
            if start is None or end is None or end <= start:
                continue
            start = max(start, self.WORKDAY_START_MINUTES)
            end = min(end, self.WORKDAY_END_MINUTES)
            if end <= start:
                continue
            title = meeting.get("title") or "Scheduled Meeting"
            key = (start, end, title)
            if key in seen:
                continue
            seen.add(key)
            meeting_slots.append({"start_minutes": start, "end_minutes": end, "title": title})
            intervals.append((start, end))
        meeting_slots.sort(key=lambda m: (m["start_minutes"], m["end_minutes"], m["title"]))
        return meeting_slots, intervals

    def _reserve_buffer(self, free_segments: list[tuple[int, int]], buffer_minutes: int):
        focus_segments = list(free_segments)
        buffer_intervals = []
        remaining = buffer_minutes
        while remaining > 0 and focus_segments:
            start, end = focus_segments[-1]
            segment_length = end - start
            take = min(remaining, segment_length)
            buffer_intervals.append((end - take, end))
            if take >= segment_length:
                focus_segments.pop()
            else:
                focus_segments[-1] = (start, end - take)
            remaining -= take
        buffer_intervals.sort()
        return buffer_intervals, focus_segments

    def _merge_intervals(self, intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
        cleaned = sorted((max(self.WORKDAY_START_MINUTES, s), min(self.WORKDAY_END_MINUTES, e))
                         for s, e in intervals if e > s)
        merged = []
        for start, end in cleaned:
            if end <= start:
                continue
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged

    def _subtract_intervals(self, base_intervals, blocked_intervals):
        result = []
        for base_start, base_end in base_intervals:
            cursor = base_start
            for block_start, block_end in blocked_intervals:
                if block_end <= cursor:
                    continue
                if block_start >= base_end:
                    break
                if block_start > cursor:
                    result.append((cursor, min(block_start, base_end)))
                cursor = max(cursor, block_end)
                if cursor >= base_end:
                    break
            if cursor < base_end:
                result.append((cursor, base_end))
        return [(start, end) for start, end in result if end > start]

    def _parse_minutes(self, value) -> int | None:
        if not isinstance(value, str):
            return None
        text = value.strip()
        if not text:
            return None
        parts = text.split(":")
        if len(parts) != 2:
            return None
        try:
            hour = int(parts[0])
            minute = int(parts[1])
        except ValueError:
            return None
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        return hour * 60 + minute

    def _format_minutes(self, minutes: int) -> str:
        minutes = max(0, min(24 * 60, int(minutes)))
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    def _round_to_grid(self, minutes: float) -> int:
        grid = self.GRID_MINUTES
        return max(grid, int(round(minutes / grid)) * grid)

    def _break_title(self, start_minutes: int) -> str:
        if start_minutes < 12 * 60:
            return "Mid-Morning Recovery Break"
        if start_minutes < 15 * 60:
            return "Midday Recovery Break"
        return "Afternoon Recovery Break"

    def _strip_internal(self, slot: dict) -> dict:
        return {key: value for key, value in slot.items() if not key.startswith("_")}
