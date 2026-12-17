import hashlib
import json
import os
import re
import uuid
from datetime import datetime

import httpx

from app.config import settings
from app.models.daily_plan import DailyPlan, TimeSlot
from app.models.priority_score import PriorityScore
from app.models.quality_report import QualityReport
from app.models.source_event import SourceEvent
from app.models.task import MasterTask, TaskCandidate, TaskContextLink


SOURCE_FILES = {
    "github": "github_data.json",
    "slack": "slack_data.json",
    "email": "emails.json",
    "calendar": "calendar.json",
    "meetings": "meeting_notes.json",
    "meeting": "meeting_notes.json",
}

GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class IngestionService:
    """Stage 1: Multi-source deterministic ingestion (demo JSON, custom events, live GitHub)."""

    def __init__(self, db):
        self.db = db

    def ingest_all(self, sources, clear=True, commit: bool = True):
        selected_sources = sources or ["github", "slack", "email", "calendar", "meetings"]
        if clear:
            self._clear_pipeline_data()
            self.db.flush()

        existing_keys = self._existing_event_keys() if not clear else set()
        per_source = {}
        total = 0
        skipped = 0
        seen_files = set()

        for source in selected_sources:
            filename = SOURCE_FILES.get(source)
            if not filename or filename in seen_files:
                continue
            seen_files.add(filename)

            path = os.path.join(settings.DATA_DIR, filename)
            if not os.path.exists(path):
                continue

            with open(path, "r", encoding="utf-8") as handle:
                items = json.load(handle)

            normalized_source = "meeting" if source == "meetings" else source
            added = 0
            for item in items:
                raw_id = item.get("id") or item.get("key") or item.get("number")
                if raw_id is None:
                    raw_id = self._stable_hash(normalized_source, item)
                event_key = (normalized_source, str(raw_id))
                if event_key in existing_keys:
                    skipped += 1
                    continue
                existing_keys.add(event_key)
                self.db.add(self._to_event(normalized_source, item, str(raw_id), run_id="demo"))
                added += 1

            per_source[normalized_source] = added
            total += added

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return {
            "total_events": total,
            "per_source": per_source,
            "new_events": total,
            "skipped_existing": skipped,
            "incremental": not clear,
        }

    def ingest_custom_events(self, events: list[dict], clear: bool = False, commit: bool = True) -> dict:
        """Ingest validated external events pushed via REST API/webhooks."""
        if clear:
            self._clear_pipeline_data()
            self.db.flush()

        existing_keys = self._existing_event_keys() if not clear else set()
        per_source: dict[str, int] = {}
        added = 0
        skipped = 0

        for ev in events:
            source = (ev.get("source") or "incident").strip().lower()
            if source == "meetings":
                source = "meeting"

            item_payload = {
                **dict(ev.get("metadata") or {}),
                "title": ev["title"],
                "subject": ev["title"],
                "body": ev.get("content") or ev["title"],
                "description": ev.get("content") or ev["title"],
                "content": ev.get("content") or ev["title"],
                "author": ev.get("author"),
                "timestamp": ev.get("timestamp"),
                "priority": ev.get("priority"),
                "status": ev.get("status") or "open",
                "assignee": ev.get("assignee"),
                "due_date": ev.get("deadline"),
                "labels": ev.get("labels") or [],
            }
            raw_id = ev.get("source_id") or self._stable_hash(source, item_payload)
            event_key = (source, str(raw_id))
            if event_key in existing_keys:
                skipped += 1
                continue
            existing_keys.add(event_key)

            self.db.add(self._to_event(source, item_payload, str(raw_id), run_id="api-ingest"))
            per_source[source] = per_source.get(source, 0) + 1
            added += 1

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return {
            "total_events": added,
            "per_source": per_source,
            "new_events": added,
            "skipped_existing": skipped,
            "incremental": not clear,
        }

    def ingest_github_repo(
        self,
        repo: str,
        state: str = "open",
        limit: int = 20,
        clear: bool = False,
        commit: bool = True,
    ) -> dict:
        """Live connector: fetch real issues & PRs from GitHub REST API v3."""
        if not GITHUB_REPO_RE.match(repo):
            raise ValueError("Invalid GitHub repository format. Expected 'owner/repo'.")

        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "TaskPilot-SWE-Engine/1.0",
        }
        github_token = os.getenv("GITHUB_TOKEN", "").strip()
        if github_token:
            headers["Authorization"] = f"Bearer {github_token}"

        url = f"https://api.github.com/repos/{repo}/issues"
        with httpx.Client(timeout=15.0) as client:
            response = client.get(url, params={"state": state, "per_page": limit}, headers=headers)
            response.raise_for_status()
            items = response.json()

        if clear:
            self._clear_pipeline_data()
            self.db.flush()

        existing_keys = self._existing_event_keys() if not clear else set()
        added = 0
        skipped = 0

        for gh in items:
            if not isinstance(gh, dict) or not gh.get("number"):
                continue
            number = gh["number"]
            source_id = f"{repo}#{number}"
            if ("github", source_id) in existing_keys:
                skipped += 1
                continue
            existing_keys.add(("github", source_id))

            labels = [lb.get("name", "") for lb in (gh.get("labels") or []) if isinstance(lb, dict) and lb.get("name")]
            assignee_obj = gh.get("assignee")
            assignee = assignee_obj.get("login") if isinstance(assignee_obj, dict) else None
            author_obj = gh.get("user")
            author = author_obj.get("login") if isinstance(author_obj, dict) else None

            normalized = {
                "id": source_id,
                "number": number,
                "repository": repo,
                "type": "Pull Request" if "pull_request" in gh else "Issue",
                "title": gh.get("title") or f"GitHub #{number}",
                "description": gh.get("body") or gh.get("title") or "",
                "assignee": assignee,
                "author": author,
                "labels": labels,
                "status": gh.get("state") or "open",
                "created_at": gh.get("created_at"),
                "updated_at": gh.get("updated_at"),
                "merged_at": (gh.get("pull_request") or {}).get("merged_at") if isinstance(gh.get("pull_request"), dict) else None,
            }
            self.db.add(self._to_event("github", normalized, source_id, run_id=f"github:{repo}"))
            added += 1

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return {
            "repo": repo,
            "total_events": added,
            "per_source": {"github": added},
            "new_events": added,
            "skipped_existing": skipped,
            "incremental": not clear,
        }

    def get_event_count(self):
        return self.db.query(SourceEvent).count()

    def _existing_event_keys(self) -> set[tuple[str, str]]:
        return {
            (src, str(sid))
            for src, sid in self.db.query(SourceEvent.source, SourceEvent.source_id).all()
        }

    def _clear_pipeline_data(self):
        self.db.query(TimeSlot).delete(synchronize_session=False)
        self.db.query(DailyPlan).delete(synchronize_session=False)
        self.db.query(PriorityScore).delete(synchronize_session=False)
        self.db.query(QualityReport).delete(synchronize_session=False)
        self.db.query(TaskContextLink).delete(synchronize_session=False)
        self.db.query(MasterTask).delete(synchronize_session=False)
        self.db.query(TaskCandidate).delete(synchronize_session=False)
        self.db.query(SourceEvent).delete(synchronize_session=False)

    def _stable_hash(self, source: str, item: dict) -> str:
        payload = json.dumps({"source": source, "item": item}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def _to_event(self, source: str, item: dict, source_id: str, run_id: str = "deterministic") -> SourceEvent:
        timestamp = (
            item.get("timestamp")
            or item.get("updated_at")
            or item.get("created_at")
            or item.get("date")
        )
        return SourceEvent(
            id=str(uuid.uuid4()),
            source=source,
            source_id=source_id,
            event_type=self._event_type(source, item),
            title=item.get("title") or item.get("subject") or item.get("key"),
            content=self._content_for(source, item),
            author=(
                item.get("author")
                or item.get("user")
                or item.get("reporter")
                or item.get("from")
                or item.get("organizer")
            ),
            timestamp=self._parse_timestamp(timestamp),
            metadata_json=item,
            ingestion_run_id=run_id,
        )

    def _event_type(self, source, item):
        if source == "github":
            return "pull_request" if item.get("type") == "Pull Request" else "issue"
        if source == "jira":
            return "ticket"
        if source == "slack":
            return "message"
        if source == "email":
            return "email"
        return source

    def _content_for(self, source, item):
        if source == "slack":
            return item.get("content", "")
        if source == "email":
            return f"{item.get('subject', '')}\n\n{item.get('body', '')}"
        if source == "meeting":
            return json.dumps(
                {
                    "summary": item.get("summary"),
                    "discussion_points": item.get("discussion_points"),
                    "action_items": item.get("action_items"),
                    "decisions": item.get("decisions"),
                },
                ensure_ascii=False,
            )
        if source == "incident":
            return (
                f"{item.get('title', '')}\n{item.get('description', '')}\n"
                f"Root cause: {item.get('root_cause', '')}\nResolution: {item.get('resolution', '')}"
            )
        return item.get("description") or item.get("body") or json.dumps(item, ensure_ascii=False)

    def _parse_timestamp(self, value):
        if not value or not isinstance(value, str):
            return None
        clean = value.strip()
        if len(clean) == 10:
            clean = f"{clean}T00:00:00"
        try:
            return datetime.fromisoformat(clean.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
