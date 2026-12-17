import json
import os
import re
from datetime import datetime, timedelta, timezone

from app.config import settings


ACTION_VERBS = (
    "can you", "could you", "please", "need to", "needs to", "need an",
    "should", "don't forget", "action", "blocked", "urgent", "asap", "eod",
    "review", "investigate", "fix", "patch", "deploy", "ship", "renew",
    "prepare", "update", "confirm", "follow up", "escalate", "migrate",
    "schedule", "send", "share", "verify", "document", "grant", "profile",
    "set up", "setup", "add ", "check ", "create ", "test ", "monitor",
)

FYI_BLOCK_PATTERNS = (
    r"\bno action items?\b",
    r"\bno follow[- ]?ups?\b",
    r"\bjust fyi\b",
    r"\bno action required\b",
)

CRITICAL_WORDS = (
    "p0", "sev1", "critical", "outage", "production down",
    "connection pool exhaustion", "oom killed", "remote code execution",
    "public exploit", "cvss 9.", "treating as p0",
)

HIGH_WORDS = (
    "p1", "urgent", "asap", "eod", "today", "immediately",
    "blocker", "blocked", "deadline", "xss", "ssl", "certificate",
    "cvss", "within 24 hours", "within 2 weeks", "expires", "expiration",
    "failing", "failed", "500 error",
)

LOW_WORDS = ("low priority", "nice to have", "minor", "cleanup", "whenever")

REPORTING_WORDS = (
    "management report", "summary", "retrospective", "roadmap review",
    "coordinate your demos", "feasibility assessment",
)

BASE_HOURS_BY_TYPE = {
    "review": 0.75,
    "documentation": 1.0,
    "request": 1.0,
    "technical_debt": 1.5,
    "bug": 1.5,
    "security": 2.0,
    "incident": 2.5,
    "feature": 3.0,
}


class ExtractionAgent:
    """Stage 2: Pure deterministic NLP & rule-based task extractor (zero LLM)."""

    def __init__(self, batch_size: int = 5):
        self.batch_size = batch_size
        self._user_lookup, self._unique_first_names = self._load_user_directory()

    def _load_user_directory(self) -> tuple[dict[str, str], dict[str, str]]:
        lookup: dict[str, str] = {}
        first_name_counts: dict[str, list[str]] = {}
        path = os.path.join(settings.DATA_DIR, "users.json")
        if not os.path.exists(path):
            return lookup, {}
        try:
            with open(path, "r", encoding="utf-8") as handle:
                users = json.load(handle)
            for user in users:
                uid = user.get("id")
                if not uid:
                    continue
                lookup[uid.lower()] = uid
                email = (user.get("email") or "").strip().lower()
                if email:
                    lookup[email] = uid
                    handle_part = email.split("@", 1)[0]
                    lookup[handle_part] = uid
                name = (user.get("name") or "").strip().lower()
                if name:
                    lookup[name] = uid
                    lookup[name.replace(" ", ".")] = uid
                    first = name.split()[0]
                    first_name_counts.setdefault(first, []).append(uid)
            unique_firsts = {
                fname: ids[0]
                for fname, ids in first_name_counts.items()
                if len(ids) == 1
            }
            return lookup, unique_firsts
        except Exception:
            return {}, {}

    def _resolve_user(self, raw_value: str | None) -> str | None:
        if not raw_value or not isinstance(raw_value, str):
            return None
        cleaned = raw_value.strip().lstrip("@").rstrip(".,:;!?").lower()
        if not cleaned or cleaned in ("none", "null", "unknown", ""):
            return None
        if cleaned in self._user_lookup:
            return self._user_lookup[cleaned]
        if cleaned in self._unique_first_names:
            return self._unique_first_names[cleaned]
        return raw_value.strip().lstrip("@")

    # ------------------------------------------------------------------ #
    # Explicit Structured Extraction (GitHub, Jira, Incident)
    # ------------------------------------------------------------------ #
    def extract_explicit_task(self, source_type: str, item: dict) -> dict:
        title = item.get("title") or item.get("subject") or item.get("key") or "Untitled task"
        description = item.get("description") or item.get("body") or title
        labels = [str(lb).lower() for lb in (item.get("labels") or [])]
        raw_status = (item.get("status") or "").strip().lower()

        if item.get("merged_at") or raw_status in ("merged", "closed", "done", "resolved"):
            status = "done"
        elif "blocked" in labels or "blocked by" in description.lower():
            status = "blocked"
        elif raw_status in ("in_progress", "in-progress"):
            status = "in_progress"
        else:
            status = "open"

        task_type = self._normalize_type((item.get("type") or source_type or "request").lower(), item)
        combined = f"{title} {description} {' '.join(labels)}"
        urgency = self._infer_urgency(
            combined,
            explicit_priority=item.get("priority") or item.get("severity"),
            labels=labels,
            ci_status=item.get("ci_status"),
        )
        if status == "done" and urgency in ("high", "critical"):
            urgency = "low"

        assignee = self._resolve_user(item.get("assignee"))
        if not assignee and item.get("review_requested"):
            assignee = self._resolve_user(item["review_requested"][0])

        deadline = item.get("due_date") or item.get("deadline") or self._find_deadline(description)
        artifact_refs = self._extract_artifact_refs(combined, item)
        estimated_hours = self._estimate_hours(task_type, urgency, description)

        return {
            "title": title.strip(),
            "description": description.strip(),
            "assignee": assignee,
            "deadline": deadline,
            "urgency": urgency,
            "task_type": task_type,
            "status": status,
            "confidence": 1.0,
            "estimated_hours": estimated_hours,
            "artifact_refs": artifact_refs,
        }

    # ------------------------------------------------------------------ #
    # Hidden Unstructured Extraction (Meeting, Email, Slack)
    # ------------------------------------------------------------------ #
    def extract_hidden_tasks(self, source_type: str, item: dict) -> list[dict]:
        if source_type == "meeting":
            return self._extract_from_meeting(item)
        if source_type == "email":
            return self._extract_from_email(item)
        if source_type == "slack":
            return self._extract_from_slack(item)
        return self._extract_generic_hidden(source_type, item)

    def _extract_from_meeting(self, item: dict) -> list[dict]:
        action_items = item.get("action_items") or []
        if not action_items:
            return []

        discussion = " ".join(item.get("discussion_points") or []).lower()
        meeting_title = item.get("title", "")
        meeting_date = item.get("date")
        linked_refs = self._extract_artifact_refs(
            f"{meeting_title} {discussion}",
            item,
        )

        tasks = []
        for action in action_items:
            description = (action.get("description") or "").strip()
            if not description:
                continue
            title = description.rstrip(".")[:90]
            raw_status = (action.get("status") or "open").strip().lower()
            status = "done" if raw_status in ("done", "completed", "closed") else "open"

            # Inherit blocker context if any blocked discussion point shares meaningful domain words
            action_lower = description.lower()
            meeting_stop = {"with", "from", "that", "this", "before", "after", "need", "needs", "should", "for"}
            action_words_set = {w for w in re.findall(r"[a-z]{4,}", action_lower) if w not in meeting_stop}
            blocker_context = any(
                "blocked" in dp.lower()
                and bool(action_words_set & set(re.findall(r"[a-z]{4,}", dp.lower())))
                for dp in (item.get("discussion_points") or [])
            )
            urgency = self._infer_urgency(description)
            if blocker_context and urgency == "medium":
                urgency = "high"
            if any(w in action_lower for w in ("xss", "ssl", "security", "production", "escalate", "deploy", "regression")):
                if urgency == "medium":
                    urgency = "high"

            assignee = self._resolve_user(action.get("assignee"))
            deadline = action.get("due_date") or meeting_date
            task_type = self._normalize_type("meeting_action", {"title": title, "description": description})
            refs = list(dict.fromkeys(self._extract_artifact_refs(description, item) + linked_refs))

            tasks.append(
                {
                    "title": title,
                    "description": f"{description} (From meeting: {meeting_title})".strip(),
                    "assignee": assignee,
                    "deadline": deadline,
                    "urgency": urgency,
                    "task_type": task_type,
                    "status": status,
                    "confidence": 0.9,
                    "estimated_hours": self._estimate_hours(task_type, urgency, description),
                    "artifact_refs": refs,
                }
            )
        return tasks

    def _extract_from_email(self, item: dict) -> list[dict]:
        subject = (item.get("subject") or "").strip()
        body = (item.get("body") or "").strip()
        labels = [str(lb).lower() for lb in (item.get("labels") or [])]
        full_text = f"{subject}\n{body}".strip()
        lower = full_text.lower()

        if self._is_fyi_only(lower):
            return []

        explicit_pri = (item.get("priority") or "").strip().lower()
        has_action_signal = (
            any(w in lower for w in ACTION_VERBS)
            or any(w in lower for w in CRITICAL_WORDS)
            or explicit_pri in ("p0", "p1", "critical", "high")
            or any(
                lb in ("customer-escalation", "security", "alert", "critical", "blocked", "ssl", "sso", "p0", "sev-1")
                for lb in labels
            )
        )
        if not has_action_signal:
            return []

        title = self._derive_email_title(subject, body, labels)
        if self._is_vague_title(title):
            return []

        urgency = self._infer_urgency(
            full_text,
            explicit_priority=item.get("priority"),
            labels=labels,
        )
        assignee = self._find_assignee(item, body)
        deadline = self._find_deadline(full_text, ref_date=item.get("timestamp") or item.get("date"))
        task_type = self._normalize_type("email", {"title": title, "description": body, "labels": " ".join(labels)})
        status = "blocked" if "blocked" in labels or "currently under review" in lower else "open"
        refs = self._extract_artifact_refs(full_text, item)

        confidence = self._calibrated_confidence(
            source_type="email",
            has_assignee=bool(assignee),
            has_deadline=bool(deadline),
            has_urgency_signal=urgency in ("critical", "high"),
            text_length=len(body),
            has_context=bool(subject),
        )
        if any(lb in ("p0", "critical", "security", "customer-escalation") for lb in labels):
            confidence = max(confidence, 0.85)

        return [
            {
                "title": title,
                "description": f"{subject}: {body}".strip()[:900],
                "assignee": assignee,
                "deadline": deadline,
                "urgency": urgency,
                "task_type": task_type,
                "status": status,
                "confidence": confidence,
                "estimated_hours": self._estimate_hours(task_type, urgency, body),
                "artifact_refs": refs,
            }
        ]

    def _extract_from_slack(self, item: dict) -> list[dict]:
        content = (item.get("content") or "").strip()
        if not content or self._is_fyi_only(content.lower()):
            return []

        channel = (item.get("channel") or "").lower()
        ref_ts = item.get("timestamp")
        sentences = self._split_sentences(content)
        context_prefix = self._slack_context_lead(sentences)

        candidates = []
        seen_keys: set[str] = set()

        for idx, sentence in enumerate(sentences):
            sent_lower = sentence.lower()
            if self._is_ack_only(sent_lower):
                continue
            if self._is_calendar_fyi(sent_lower):
                continue
            if not any(marker in sent_lower for marker in ACTION_VERBS):
                continue

            # Enrich short/pronoun-dependent sentences with the message's lead context
            needs_context = (
                len(sentence) < 55
                or bool(re.search(r"\b(it|them|this|that)\b", sent_lower))
            )
            effective_text = (
                f"{context_prefix} — {sentence}"
                if (needs_context and context_prefix and idx > 0 and context_prefix.lower() not in sent_lower)
                else sentence
            )

            title = self._title_from_text(sentence)
            if self._is_vague_slack_title(title) and context_prefix:
                title = self._combine_context_and_action(context_prefix, title)
            if self._is_vague_title(title) or self._is_vague_slack_title(title):
                continue

            title_key = re.sub(r"\W+", " ", title.lower()).strip()
            if title_key in seen_keys:
                continue
            seen_keys.add(title_key)

            assignee = self._find_sentence_assignee(sentence, item, allow_list_fallback=(len(sentences) == 1))
            if not assignee and idx == len(sentences) - 1 and not candidates:
                assignee = self._find_assignee(item, content)
            deadline = self._find_deadline(sentence, ref_date=ref_ts) or self._find_deadline(content, ref_date=ref_ts)

            urgency = self._infer_urgency(f"{channel} {effective_text} {content if '#incidents' in channel else ''}")
            if "#incidents" in channel and urgency == "medium":
                urgency = "high"

            task_type = self._normalize_type("slack", {"title": title, "description": effective_text, "labels": channel})
            status = "blocked" if "blocked" in effective_text.lower() or "blocking" in effective_text.lower() else "open"
            refs = self._extract_artifact_refs(f"{content if idx == 0 else effective_text}", item)

            candidates.append(
                {
                    "title": title[:90],
                    "description": effective_text[:800],
                    "assignee": assignee,
                    "deadline": deadline,
                    "urgency": urgency,
                    "task_type": task_type,
                    "status": status,
                    "confidence": self._calibrated_confidence(
                        source_type="slack",
                        has_assignee=bool(assignee),
                        has_deadline=bool(deadline),
                        has_urgency_signal=urgency in ("critical", "high"),
                        text_length=len(effective_text),
                        has_context=bool(channel),
                    ),
                    "estimated_hours": self._estimate_hours(task_type, urgency, effective_text),
                    "artifact_refs": refs,
                }
            )

        if not candidates and any(marker in content.lower() for marker in ACTION_VERBS):
            title = self._title_from_text(context_prefix or content)
            if not self._is_vague_title(title) and not self._is_vague_slack_title(title):
                assignee = self._find_assignee(item, content)
                deadline = self._find_deadline(content, ref_date=ref_ts)
                urgency = self._infer_urgency(f"{channel} {content}")
                task_type = self._normalize_type("slack", {"title": title, "description": content, "labels": channel})
                candidates.append(
                    {
                        "title": title[:90],
                        "description": content[:800],
                        "assignee": assignee,
                        "deadline": deadline,
                        "urgency": urgency,
                        "task_type": task_type,
                        "status": "blocked" if "blocked" in content.lower() else "open",
                        "confidence": self._calibrated_confidence(
                            source_type="slack",
                            has_assignee=bool(assignee),
                            has_deadline=bool(deadline),
                            has_urgency_signal=urgency in ("critical", "high"),
                            text_length=len(content),
                            has_context=bool(channel),
                        ),
                        "estimated_hours": self._estimate_hours(task_type, urgency, content),
                        "artifact_refs": self._extract_artifact_refs(content, item),
                    }
                )
        return candidates

    def _extract_generic_hidden(self, source_type: str, item: dict) -> list[dict]:
        text = " ".join(
            str(item.get(key, ""))
            for key in ("content", "body", "summary", "description", "subject", "title")
        ).strip()
        if not text or self._is_fyi_only(text.lower()) or not any(w in text.lower() for w in ACTION_VERBS):
            return []
        title = self._title_from_text(text)
        if self._is_vague_title(title):
            return []
        urgency = self._infer_urgency(text, explicit_priority=item.get("priority"))
        assignee = self._find_assignee(item, text)
        deadline = self._find_deadline(text)
        task_type = self._normalize_type(source_type, {"title": title, "description": text})
        return [
            {
                "title": title,
                "description": text[:800],
                "assignee": assignee,
                "deadline": deadline,
                "urgency": urgency,
                "task_type": task_type,
                "status": "open",
                "confidence": self._calibrated_confidence(
                    source_type=source_type,
                    has_assignee=bool(assignee),
                    has_deadline=bool(deadline),
                    has_urgency_signal=urgency in ("critical", "high"),
                    text_length=len(text),
                    has_context=bool(item.get("subject")),
                ),
                "estimated_hours": self._estimate_hours(task_type, urgency, text),
                "artifact_refs": self._extract_artifact_refs(text, item),
            }
        ]

    # ------------------------------------------------------------------ #
    # Shared NLP & Deterministic Normalization Helpers
    # ------------------------------------------------------------------ #
    def _is_fyi_only(self, lower: str) -> bool:
        return any(re.search(pat, lower) for pat in FYI_BLOCK_PATTERNS)

    def _is_calendar_fyi(self, sent_lower: str) -> bool:
        return bool(re.search(r"\bis scheduled for\b", sent_lower))

    def _is_vague_slack_title(self, title: str) -> bool:
        t = title.strip().lower()
        if len(t) < 16:
            return True
        # Pronoun-only or incomplete directive fragments lacking a concrete object
        if re.match(r"^(?:this|that|it|they|she|he)\s+(?:is|are|needs?|should|will)\b", t):
            return True
        if re.search(r"\b(?:fix|patch|renew|check|update|review|escalate)\s+(?:it|them|this|that)\b", t):
            return True
        if re.match(r"^(?:investigate|verify|check|escalate)\s+(?:immediately|asap|today|now)\b", t):
            return True
        if re.match(r"^at least\b", t):
            return True
        return False

    def _slack_context_lead(self, sentences: list[str]) -> str:
        for sent in sentences:
            cleaned = re.sub(r"^(?:🚨|⚠️|🔒|ALERT:|Hey team,?\s*quick heads up\s*[—-]?)\s*", "", sent, flags=re.I).strip()
            cleaned = re.sub(r"@[a-zA-Z0-9_.-]+", "", cleaned).strip(" ,—-")
            if len(cleaned) >= 18:
                return cleaned[:90]
        return ""

    def _combine_context_and_action(self, context_lead: str, action_title: str) -> str:
        lead = re.sub(r"[.?!]+$", "", context_lead).strip()
        act = action_title.strip().rstrip(".")
        if act.lower().startswith(("investigate", "patch", "fix", "renew", "escalate")):
            verb = act.split()[0].capitalize()
            return f"{verb}: {lead}"[:90]
        return f"{lead} — {act}"[:90]

    def _is_ack_only(self, sent_lower: str) -> bool:
        stripped = re.sub(r"@[a-zA-Z0-9_.-]+", "", sent_lower).strip(" ,.!?")
        ack_prefixes = ("got it", "sure", "thanks", "thank you", "noted", "sounds good")
        if len(stripped) < 18 and any(stripped.startswith(p) for p in ack_prefixes):
            return True
        if stripped.startswith("sure") and "i'll review it" in stripped:
            return True
        return False

    def _split_sentences(self, text: str) -> list[str]:
        # Split on newlines, list bullets, or sentence-ending punctuation followed by whitespace & capitalized/mention start
        raw_lines = re.split(r"[\n\r]+|(?=\s[-*•]\s)|(?<=[.!?])\s+(?=[A-Z@🚨⚠️🔒])", text)
        lines = [re.sub(r"^[\s\-*•\d\.\)\]]+", "", ln).strip() for ln in raw_lines]
        return [ln for ln in lines if len(ln) > 10]

    def _derive_email_title(self, subject: str, body: str, labels: list[str]) -> str:
        clean_subj = re.sub(r"^(?:re|fwd|urgent|critical|alert)\s*:\s*", "", subject, flags=re.I)
        clean_subj = re.sub(r"^\[[^\]]+\]\s*", "", clean_subj)
        clean_subj = re.sub(r"^(?:urgent|critical|alert)\s*:\s*", "", clean_subj, flags=re.I).strip()
        subj_lower = clean_subj.lower()
        body_lower = body.lower()

        # If subject already leads with a concrete action verb, use it directly
        if any(subj_lower.startswith(v) for v in ("fix ", "patch ", "renew ", "review ", "investigate ", "share ", "update ", "deploy ", "add ", "resolve ")):
            return clean_subj[:90]

        if ("cve" in body_lower or "vulnerability" in subj_lower or "security" in subj_lower) and "patch" in body_lower:
            return f"Patch {clean_subj}"[:90]
        if any(w in subj_lower for w in ("ssl", "certificate", "cert", "tls")) and any(w in body_lower for w in ("expir", "renew")):
            return f"Renew {clean_subj}"[:90]
        if any(w in subj_lower for w in ("xss", "failure", "error", "crash", "leak", "broken", "bug")):
            return f"Fix {clean_subj}"[:90]
        if any(w in subj_lower for w in ("exhaustion", "outage", "latency", "timeout", "degradation")):
            return f"Investigate {clean_subj}"[:90]

        # Extract concrete direct question/request from body when subject is purely a topic noun
        req_match = re.search(r"\b(?:can you|could you|please)\s+([^?.!\n]{10,75})", body, flags=re.I)
        if req_match and clean_subj:
            action = req_match.group(1).strip(" ,:-")
            action = action[0].upper() + action[1:]
            return f"{action} ({clean_subj})"[:90]
        return (clean_subj or self._title_from_text(body))[:90]

    def _title_from_text(self, text: str) -> str:
        cleaned = re.sub(r"^[🚨⚠️🔒\s]+", "", text)
        cleaned = re.sub(r"@[a-zA-Z0-9_.-]+", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,:-")
        for pattern in (
            r"can you (?:also\s+)?([^.?!]+)",
            r"could you ([^.?!]+)",
            r"please ([^.?!]+)",
            r"need to ([^.?!]+)",
            r"i'll ([^.?!]+)",
            r"should ([^.?!]+)",
        ):
            match = re.search(pattern, cleaned, flags=re.I)
            if match:
                candidate = match.group(1).strip(" ,:-")
                if len(candidate) >= 8:
                    return candidate[0].upper() + candidate[1:90]
        return cleaned[:90] or "Follow up on action item"

    def _is_vague_title(self, title: str) -> bool:
        normalized = title.strip().lower()
        vague_prefixes = (
            "include:", "join as well", "help with that", "be a quick fix",
            "be indexed", "consider for your roadmap", "ensure these are tracked",
        )
        return len(normalized) < 8 or normalized.startswith(vague_prefixes)

    def _infer_urgency(
        self,
        text: str,
        explicit_priority: str | None = None,
        labels: list[str] | None = None,
        ci_status: str | None = None,
    ) -> str:
        lower = text.lower()
        ep = (explicit_priority or "").strip().lower()
        lbls = {lb.lower() for lb in (labels or [])}

        if ep in ("p0", "critical", "sev1") or "p0" in lbls or "critical" in lbls:
            return "critical"
        if any(w in lower for w in CRITICAL_WORDS):
            return "critical"
        if ep in ("p1", "high") or "hotfix" in lbls or "security" in lbls or "blocked" in lbls:
            return "high"
        if (ci_status or "").lower() == "failing":
            return "high"
        if any(w in lower for w in HIGH_WORDS):
            return "high"
        if ep == "low" or any(w in lower for w in LOW_WORDS):
            return "low"
        return "medium"

    def _normalize_type(self, task_type: str, item: dict) -> str:
        text = " ".join(
            str(item.get(key, "")) for key in ("title", "description", "labels", "type")
        ).lower()
        if any(w in text for w in ("security", "xss", "ssl", "certificate", "cve", "dependabot", "pci")):
            return "security"
        if "incident" in task_type or item.get("key", "").startswith("INC") or "#incidents" in text or "outage" in text or "pool exhaustion" in text:
            return "incident"
        if "bug" in task_type or any(w in text for w in ("broken", "fix ", "leak", "failing", "failures", "regression", "oom")):
            return "bug"
        if "debt" in task_type or "refactor" in text or "optimization" in text:
            return "technical_debt"
        if "doc" in task_type or "api docs" in text:
            return "documentation"
        if "feature" in task_type or "integrate" in text or "integration" in text or "sso" in text or "management api" in text or "schema" in text:
            return "feature"
        if "pull request" in task_type or "review" in text or re.search(r"\bpr\s*#\d+", text):
            return "review"
        return "request"

    def _find_sentence_assignee(self, sentence: str, item: dict, allow_list_fallback: bool) -> str | None:
        match = re.search(r"@([a-zA-Z0-9_.-]+)", sentence)
        if match:
            resolved = self._resolve_user(match.group(1))
            if resolved:
                return resolved
        if allow_list_fallback:
            mentions = item.get("mentions") or []
            if len(mentions) == 1:
                return self._resolve_user(mentions[0])
        return None

    def _find_assignee(self, item: dict, text: str) -> str | None:
        match = re.search(r"@([a-zA-Z0-9_.-]+)", text)
        if match:
            resolved = self._resolve_user(match.group(1))
            if resolved:
                return resolved
        mentions = item.get("mentions") or []
        if mentions:
            return self._resolve_user(mentions[0])
        if item.get("assignee"):
            return self._resolve_user(item.get("assignee"))
        # For direct company emails, try matching the `to` address in user directory
        to_addr = item.get("to")
        if isinstance(to_addr, str):
            resolved_to = self._resolve_user(to_addr)
            if resolved_to and resolved_to.startswith("user-"):
                return resolved_to
        return None

    def _find_deadline(self, text: str, ref_date: str | None = None) -> str | None:
        iso_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
        if iso_match:
            return iso_match.group(1)

        base_dt = self._parse_ref_date(ref_date)

        # Month Day, Year (e.g. June 20, 2026)
        month_match = re.search(
            r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:,\s*(20\d{2}))?\b",
            text,
            flags=re.I,
        )
        if month_match:
            month_str, day_str, year_str = month_match.groups()
            year = int(year_str) if year_str else (base_dt.year if base_dt else datetime.now(timezone.utc).year)
            try:
                parsed = datetime.strptime(f"{month_str} {int(day_str)} {year}", "%B %d %Y")
                return parsed.strftime("%Y-%m-%d")
            except ValueError:
                pass
        lower = text.lower()
        if any(w in lower for w in ("today", "eod", "within 24 hours", "immediately")):
            return base_dt.strftime("%Y-%m-%d") if base_dt else "today"
        if "tomorrow" in lower:
            return (base_dt + timedelta(days=1)).strftime("%Y-%m-%d") if base_dt else "tomorrow"
        if "within 2 weeks" in lower:
            return (base_dt + timedelta(days=14)).strftime("%Y-%m-%d") if base_dt else "2 weeks"
        for word in ("friday", "thursday", "tuesday", "monday", "wednesday"):
            if word in lower:
                return word
        return None

    def _parse_ref_date(self, value: str | None) -> datetime | None:
        if not value or not isinstance(value, str):
            return None
        try:
            return datetime.fromisoformat(value.strip()[:10])
        except ValueError:
            return None

    def _extract_artifact_refs(self, text: str, item: dict) -> list[str]:
        refs: list[str] = []
        for match in re.findall(r"\b(?:PR\s*#?\d+|PROJ-\d+|INC-\d+|CVE-\d{4}-\d+)\b", text, flags=re.I):
            refs.append(re.sub(r"\s+", "", match.upper()))
        for num_match in re.findall(r"#(\d{2,5})\b", text):
            refs.append(f"PR#{num_match}")
        for key in ("linked_jira", "linked_incidents"):
            for val in item.get(key) or []:
                refs.append(str(val).upper())
        if item.get("number"):
            refs.append(f"PR#{item['number']}")
        # Deduplicate preserving order
        return list(dict.fromkeys(refs))

    def _estimate_hours(self, task_type: str, urgency: str, description: str) -> float:
        hours = BASE_HOURS_BY_TYPE.get(task_type, 1.5)
        if urgency == "critical":
            hours += 0.5
        elif urgency == "low":
            hours = max(0.5, hours - 0.5)
        lower = (description or "").lower()
        if any(w in lower for w in ("migration", "multi-tenant", "architecture", "sso", "saml")):
            hours += 1.0
        if len(re.findall(r"^\s*[-*\d+\.]", description or "", flags=re.M)) >= 4:
            hours += 0.5
        return round(min(6.0, max(0.5, hours)), 2)

    def _calibrated_confidence(
        self,
        source_type: str,
        has_assignee: bool,
        has_deadline: bool,
        has_urgency_signal: bool,
        text_length: int,
        has_context: bool,
    ) -> float:
        source_scores = {"meeting": 0.70, "email": 0.65, "slack": 0.58}
        base = source_scores.get(source_type, 0.60)
        boost = 0.0
        if has_assignee:
            boost += 0.12
        if has_deadline:
            boost += 0.10
        if has_urgency_signal:
            boost += 0.08
        if text_length > 100:
            boost += 0.03
        if has_context:
            boost += 0.02
        return round(max(0.45, min(0.95, base + boost)), 2)
