from datetime import datetime, timezone
import re


FACTOR_RULES = [
    ("severity_score", 8.0, lambda v: f"High severity ({v}/10)"),
    ("production_impact_score", 8.0, lambda v: f"Critical production impact ({v}/10)"),
    ("customer_impact_score", 8.0, lambda v: f"High customer impact ({v}/10)"),
    ("blocker_score", 8.0, lambda v: f"Contains blockers ({v}/10)"),
    ("deadline_score", 8.0, lambda v: f"Deadline urgency ({v}/10)"),
    ("dependency_score", 7.0, lambda v: f"High dependency/complexity ({v}/10)"),
    ("business_impact_score", 8.0, lambda v: f"High business impact ({v}/10)"),
]

BLOCKER_KEYWORDS = ("blocker", "blocked", "blocking", "blocks", "dependent on", "waiting on", "missing credentials")
REPORTING_PHRASES = (
    "management report",
    "summary by",
    "sprint retrospective",
    "roadmap review",
    "coordinate your demos",
    "feasibility assessment",
)
VAGUE_TITLE_PREFIXES = (
    "misc", "todo", "update", "check this", "see above", "fix this", "follow up",
)


def build_priority_reasons(scores: dict, task: dict, blocker_boost: bool = False) -> list[str]:
    if (task.get("status") or "").lower() == "done":
        return ["Completed/merged task (deprioritized for audit history)"]

    reasons: list[str] = []
    if blocker_boost:
        reasons.append("Blocker boost applied (+2.0)")
    if task.get("task_type") in ("incident", "security"):
        reasons.append(f"Classified as {task.get('task_type')} (elevated priority)")

    for key, threshold, label_fn in FACTOR_RULES:
        value = scores.get(key)
        if value is not None and value >= threshold:
            reasons.append(label_fn(round(value, 1)))

    source_count = task.get("source_count") or 1
    if source_count > 1:
        reasons.append(f"Reported by {source_count} merged signals")

    if task.get("deadline"):
        reasons.append(f"Deadline: {task.get('deadline')}")

    if not reasons:
        reasons.append("Standard backlog priority; no critical signals detected")
    return reasons


def build_explanation_paragraph(
    scores: dict,
    task: dict,
    overall: float,
    title_quality_multiplier: float,
    is_reporting_work: bool,
    blocker_boost: bool = False,
) -> str:
    if (task.get("status") or "").lower() == "done":
        return (
            f"This task holds a score of {overall}/10 because it is already merged or completed "
            "and requires no immediate execution capacity."
        )

    explanation_reasons = []
    if blocker_boost:
        explanation_reasons.append("an active blocker boost requiring immediate unblocking")
    if task.get("task_type") in ("incident", "security"):
        explanation_reasons.append(f"being classified as a critical {task.get('task_type')} issue")

    for key, threshold, _ in FACTOR_RULES:
        value = scores.get(key)
        if value is not None and value >= threshold:
            if key == "severity_score":
                explanation_reasons.append(f"its elevated technical severity ({round(value, 1)}/10)")
            elif key == "production_impact_score":
                explanation_reasons.append("high risk of production outage or infrastructure degradation")
            elif key == "customer_impact_score":
                explanation_reasons.append("direct customer-facing impact and user escalations")
            elif key == "blocker_score":
                explanation_reasons.append("blocking critical team workflows or dependencies")
            elif key == "deadline_score":
                explanation_reasons.append("an urgent approaching deadline")
            elif key == "dependency_score":
                explanation_reasons.append("cross-system integration and multi-signal dependencies")
            elif key == "business_impact_score":
                explanation_reasons.append("significant business operations and SLA delivery impact")

    source_count = task.get("source_count") or 1
    if source_count > 1:
        explanation_reasons.append(f"correlating {source_count} distinct source signals")

    demotions = []
    if title_quality_multiplier < 1.0:
        demotions.append("vague title formatting")
    if is_reporting_work and task.get("task_type") == "request":
        demotions.append("administrative/reporting task classification")

    if not explanation_reasons:
        explanation_reasons.append("standard backlog triage parameters")

    if len(explanation_reasons) > 1:
        reasons_phrasing = ", ".join(explanation_reasons[:-1]) + f", and {explanation_reasons[-1]}"
    else:
        reasons_phrasing = explanation_reasons[0]

    paragraph = f"This task is prioritized with a score of {overall}/10 due to {reasons_phrasing}."
    if demotions:
        paragraph += f" Note that priority was adjusted downward due to {' and '.join(demotions)}."
    else:
        paragraph += " Resolving this promptly mitigates operational risk and unblocks delivery."
    return paragraph


class PrioritizationAgent:
    """Stage 5: Deterministic multi-factor prioritization matrix (zero LLM)."""

    def score_batch(
        self,
        tasks: list[dict],
        quality_scores: dict,
        reference_date: str | None = None,
    ) -> dict[str, dict]:
        ref_date = reference_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return {
            t["id"]: self.score_task(t, quality_scores.get(t["id"], 50.0), reference_date=ref_date)
            for t in tasks
            if t.get("id")
        }

    def score_task(self, task: dict, quality_score: float, reference_date: str | None = None) -> dict:
        ref_date = reference_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        title = task.get("title", "") or ""
        desc = task.get("description", "") or ""
        text = f"{title} {desc}".lower()
        status = (task.get("status") or "open").lower()

        if status == "done":
            scores = {
                "overall_score": 1.0,
                "severity_score": 1.0,
                "deadline_score": 1.0,
                "production_impact_score": 1.0,
                "customer_impact_score": 1.0,
                "dependency_score": 2.0,
                "blocker_score": 1.0,
                "business_impact_score": 1.0,
                "quality_factor_score": round(max(1.0, min(10.0, float(quality_score) / 10.0)), 1),
            }
            scores["priority_reason"] = build_priority_reasons(scores, task)
            scores["explanation"] = build_explanation_paragraph(scores, task, 1.0, 1.0, False)
            return scores

        urgency_map = {"critical": 9.6, "high": 8.2, "medium": 5.4, "low": 2.8}
        severity = urgency_map.get((task.get("urgency") or "").lower(), 5.0)
        if task.get("task_type") in ("incident", "security"):
            severity = max(severity, 8.8)
        if re.search(r"\b(?:p0|sev[- ]?[01]|critical|outage|broken|oom\s+killed|public\s+exploit)\b", text):
            severity = max(severity, 9.4)
        elif re.search(r"\b(?:p1|sev[- ]?2|certificate|expir|vulnerability)\b", text):
            severity = max(severity, 8.6)
        cvss_match = re.search(r"\bcvss\s*:?\s*(\d+(?:\.\d+)?)\b", text)
        if cvss_match:
            try:
                cvss_val = float(cvss_match.group(1))
                if cvss_val >= 9.0:
                    severity = max(severity, 9.7)
                elif cvss_val >= 7.0:
                    severity = max(severity, 8.9)
            except ValueError:
                pass

        is_reporting_work = any(w in text for w in REPORTING_PHRASES)

        production = (
            9.8
            if re.search(
                r"\b(?:outage|down|broken|critical\s+error|500\s+error|502|503|service\s+unavailable|"
                r"api\s+down|production\s+error|server\s+error|connection\s+pool|pool\s+exhaustion|"
                r"oom\s+killed|ssl|cve|failover|timeout)\b",
                text,
            )
            else (
                8.2
                if re.search(r"\b(?:production|prod|staging|checkout|payment|failing|latency)\b", text)
                else 4.0
            )
        )

        # Quantitative affected-user extraction + general business impact signals
        customer = 3.8
        affected_match = re.search(r"\b(\d+)\s+(?:users?|customers?|accounts?|clients?|tenants?|seats?)\b", text)
        if affected_match:
            affected_count = int(affected_match.group(1))
            customer = 9.4 if affected_count >= 20 else (8.8 if affected_count >= 5 else 8.2)
        elif re.search(r"\b(?:all\s+(?:users|customers)|enterprise|contract|customer\s+escalation|sla)\b", text):
            customer = 9.2
        elif re.search(r"\b(?:customer|client|users?|login|checkout|payment|browser|mobile)\b", text):
            customer = 8.2

        if is_reporting_work and task.get("task_type") == "request":
            production = min(production, 4.8)
            customer = min(customer, 4.8)
            severity = min(severity, 5.5)

        blocker = (
            9.2
            if any(w in text for w in ("blocker", "blocked", "blocking", "blocks"))
            else (
                7.8
                if any(w in text for w in ("credentials", "certificate", "expired", "pipeline", "waiting on", "stuck", "production access"))
                else 3.0
            )
        )

        deadline = self._deadline_score(task.get("deadline"), text, ref_date)
        if (task.get("urgency") or "").lower() == "critical" or task.get("task_type") == "incident":
            deadline = max(deadline, 7.8)
        source_count = int(task.get("source_count") or 1)
        ref_count = len(re.findall(r"\b(?:PR\s*#?\d+|PROJ-\d+|INC-\d+)\b", text, flags=re.I))
        dependency = min(10.0, 3.0 + source_count * 0.9 + min(3, ref_count) * 0.6)

        business = round(max(customer, production) * 0.95 + 0.4, 1)
        quality_factor = max(1.0, min(10.0, float(quality_score) / 10.0))

        title_quality_multiplier = 0.55 if self._is_vague_title(title) else 1.0
        work_type_multiplier = 0.72 if (is_reporting_work and task.get("task_type") == "request") else 1.0

        overall = round(
            (
                severity * 0.24
                + production * 0.18
                + customer * 0.16
                + deadline * 0.12
                + blocker * 0.10
                + business * 0.10
                + quality_factor * 0.10
            )
            * title_quality_multiplier
            * work_type_multiplier,
            1,
        )

        # Apply blocker boost BEFORE generating reasons & explanation so text never drifts from score
        is_blocker = status == "blocked" or any(kw in text for kw in BLOCKER_KEYWORDS)
        if is_blocker:
            overall = round(min(10.0, overall + 1.5), 1)
            blocker = 10.0

        scores = {
            "overall_score": overall,
            "severity_score": round(severity, 1),
            "deadline_score": round(deadline, 1),
            "production_impact_score": round(production, 1),
            "customer_impact_score": round(customer, 1),
            "dependency_score": round(dependency, 1),
            "blocker_score": round(blocker, 1),
            "business_impact_score": round(business, 1),
            "quality_factor_score": round(quality_factor, 1),
        }
        scores["priority_reason"] = build_priority_reasons(scores, task, blocker_boost=is_blocker)
        scores["explanation"] = build_explanation_paragraph(
            scores,
            task,
            overall,
            title_quality_multiplier,
            is_reporting_work,
            blocker_boost=is_blocker,
        )
        return scores

    def _deadline_score(self, deadline_val: str | None, text: str, reference_date: str) -> float:
        score = 8.0 if deadline_val else 4.0
        if any(w in text for w in ("today", "eod", "expires", "due date", "within 24 hours", "immediately")):
            score = max(score, 9.6)
        elif any(w in text for w in ("tomorrow", "next day")):
            score = max(score, 8.8)
        elif any(w in text for w in ("this week", "friday", "end of week")):
            score = max(score, 7.5)

        if deadline_val and re.match(r"^20\d{2}-\d{2}-\d{2}$", str(deadline_val).strip()):
            try:
                dl_dt = datetime.strptime(str(deadline_val).strip(), "%Y-%m-%d")
                ref_dt = datetime.strptime(reference_date, "%Y-%m-%d")
                delta = (dl_dt - ref_dt).days
                if delta <= 0:
                    score = max(score, 9.6)
                elif delta == 1:
                    score = max(score, 9.0)
                elif delta <= 3:
                    score = max(score, 8.4)
                elif delta <= 7:
                    score = max(score, 7.4)
                else:
                    score = max(score, 6.0)
            except ValueError:
                pass
        return min(10.0, score)

    def _is_vague_title(self, title: str) -> bool:
        normalized = title.strip().lower()
        return len(normalized) < 12 or normalized.startswith(VAGUE_TITLE_PREFIXES)
