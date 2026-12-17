import logging
import re

logger = logging.getLogger("taskpilot.task_validator")

NOISE_PATTERNS = (
    r"^untitled",
    r"^test$",
    r"^see above$",
    r"^follow up$",
    r"^check this$",
    r"^todo$",
    r"^fix this$",
    r"^update$",
    r"^misc$",
    r"^note$",
    r"^reminder$",
)

MIN_TITLE_LENGTH = 10
MAX_TITLE_LENGTH = 200
VALID_URGENCY = {"low", "medium", "high", "critical"}
VALID_STATUS = {"open", "in_progress", "blocked", "done"}


class TaskValidator:
    """Post-processing validation layer for extracted tasks."""

    def __init__(self):
        self._seen_titles: set[str] = set()
        self.stats = {"total": 0, "passed": 0, "filtered": 0, "reasons": {}}

    def reset(self):
        self._seen_titles.clear()
        self.stats = {"total": 0, "passed": 0, "filtered": 0, "reasons": {}}

    def validate(self, task: dict, source: str) -> dict | None:
        self.stats["total"] += 1
        title = (task.get("title") or "").strip()

        if len(title) < MIN_TITLE_LENGTH:
            self._record_filter("title_too_short")
            return None

        if len(title) > MAX_TITLE_LENGTH:
            title = title[:MAX_TITLE_LENGTH]
        task["title"] = title

        title_lower = title.lower()
        if any(re.match(p, title_lower) for p in NOISE_PATTERNS):
            self._record_filter("noise_pattern")
            return None

        cleaned = re.sub(r"[^a-zA-Z0-9]", "", title)
        if len(cleaned) < 5:
            self._record_filter("no_alphanumeric_content")
            return None

        title_key = re.sub(r"\W+", " ", title_lower).strip()
        if title_key in self._seen_titles:
            self._record_filter("duplicate_in_batch")
            return None
        self._seen_titles.add(title_key)

        urgency = (task.get("urgency") or "medium").lower().strip()
        task["urgency"] = urgency if urgency in VALID_URGENCY else "medium"

        status = (task.get("status") or "open").lower().strip()
        task["status"] = status if status in VALID_STATUS else "open"

        confidence = task.get("confidence")
        if confidence is None:
            confidence = 0.7
        try:
            confidence = float(confidence)
        except (ValueError, TypeError):
            confidence = 0.7
        task["confidence"] = max(0.0, min(1.0, confidence))

        estimated_hours = task.get("estimated_hours")
        try:
            estimated_hours = float(estimated_hours) if estimated_hours is not None else 1.0
        except (ValueError, TypeError):
            estimated_hours = 1.0
        task["estimated_hours"] = round(max(0.25, min(40.0, estimated_hours)), 2)

        if not task.get("description"):
            task["description"] = title

        assignee = task.get("assignee")
        if assignee and isinstance(assignee, str):
            assignee = assignee.strip()
            if assignee.lower() in ("none", "null", "unknown", ""):
                assignee = None
        task["assignee"] = assignee

        deadline = task.get("deadline")
        if deadline and isinstance(deadline, str):
            deadline = deadline.strip()
            if deadline.lower() in ("none", "null", "n/a", ""):
                deadline = None
        task["deadline"] = deadline

        refs = task.get("artifact_refs") or []
        task["artifact_refs"] = [str(r) for r in refs if r]

        self.stats["passed"] += 1
        return task

    def validate_batch(self, tasks: list[dict], source: str) -> list[dict]:
        validated = []
        for task in tasks:
            result = self.validate(task, source)
            if result is not None:
                validated.append(result)
        return validated

    def get_stats(self) -> dict:
        return self.stats.copy()

    def _record_filter(self, reason: str):
        self.stats["filtered"] += 1
        self.stats["reasons"][reason] = self.stats["reasons"].get(reason, 0) + 1
        logger.debug(f"Task filtered: {reason}")
