import re


ACTION_VERB_STARTS = (
    "fix", "patch", "renew", "review", "add", "integrate", "investigate",
    "deploy", "share", "grant", "update", "test", "set up", "create",
    "escalate", "monitor", "merge", "resolve", "prepare", "draft", "check",
    "implement", "optimize", "profile", "verify", "secure", "enable",
)


class QualityAgent:
    """Stage 4: Deterministic 7-dimension static quality & actionability linter (zero LLM)."""

    def evaluate(
        self,
        title: str,
        description: str,
        task_type: str,
        assignee: str,
        deadline: str,
        urgency: str = "medium",
        status: str = "open",
    ) -> dict:
        title_str = (title or "").strip()
        desc_str = (description or "").strip()
        ttype = (task_type or "request").lower()
        lower = f"{title_str} {desc_str}".lower()
        is_defect = ttype in ("bug", "incident", "security")

        # 1. Clear Title (0-100)
        starts_with_verb = title_str.lower().startswith(ACTION_VERB_STARTS)
        if len(title_str) >= 24 and starts_with_verb and "this issue" not in lower:
            clear_title = 90.0
        elif len(title_str) >= 18 and "this issue" not in lower:
            clear_title = 75.0
        else:
            clear_title = 40.0

        # 2. Reproduction Steps / Scope Details (0-100)
        bullet_count = len(re.findall(r"(?:^|\n)\s*(?:[-*]|\d+\.)\s+", desc_str))
        if any(w in lower for w in ("steps to reproduce", "step 1", "repro", "root cause:", "timeline")):
            reproduction = 85.0
        elif bullet_count >= 2 or any(w in lower for w in ("location:", "changes:", "symptoms", "affected services", "endpoint")):
            reproduction = 72.0
        elif not is_defect and len(desc_str) >= 40:
            reproduction = 65.0
        else:
            reproduction = 30.0

        # 3. Error Logs / Diagnostics (0-100)
        if any(w in lower for w in ("stack trace", "stacktrace", "exception", "cvss", "connections:", "oom killed")):
            error_logs = 88.0
        elif any(w in lower for w in ("error", "logs", "alert", "validation failed", "500", "failing", "401", "503")):
            error_logs = 68.0
        elif not is_defect:
            error_logs = 65.0
        else:
            error_logs = 25.0

        # 4. Environment / Target System (0-100)
        if any(w in lower for w in (
            "production", "staging", "sandbox", "ios", "android", "mobile",
            "kubernetes", "safari", "browser", "ci/cd", "api gateway",
            "database", "cluster", "admin panel", "/profile",
        )):
            environment = 85.0
        else:
            environment = 35.0

        # 5. Expected Behavior / Acceptance Criteria (0-100)
        if any(w in lower for w in (
            "expected", "actual", "acceptance criteria", "required actions",
            "requirements:", "changes:", "endpoints added", "verify", "must ",
        )):
            expected = 85.0
        elif any(w in lower for w in ("should", "need to", "needs", "ensure")):
            expected = 62.0
        else:
            expected = 35.0

        # 6. Severity / Priority Clarity (0-100)
        urg = (urgency or "medium").lower()
        if urg == "critical" or any(w in lower for w in ("critical", "p0", "sev1", "outage", "cvss 9.")):
            severity = 92.0
        elif urg == "high" or any(w in lower for w in ("p1", "high", "urgent", "cvss")):
            severity = 78.0
        elif urg == "medium":
            severity = 60.0
        else:
            severity = 45.0

        # 7. Ownership / Assignee (0-100)
        assignee_score = 90.0 if (assignee and str(assignee).strip()) else 20.0

        scores = [clear_title, reproduction, error_logs, environment, expected, severity, assignee_score]
        overall = round(sum(scores) / len(scores), 1)

        missing = []
        if clear_title < 55:
            missing.append("specific title")
        if reproduction < 55 and is_defect:
            missing.append("reproduction steps or root cause")
        if error_logs < 55 and is_defect:
            missing.append("error logs or diagnostics")
        if environment < 55:
            missing.append("target environment")
        if expected < 55:
            missing.append("acceptance criteria")
        if not assignee:
            missing.append("owner")

        questions = self._build_questions(lower, is_defect, clear_title, reproduction, error_logs, environment, expected, assignee, missing)

        if (status or "").lower() == "blocked" or any(w in lower for w in ("blocked", "waiting on", "missing credentials")):
            actionability = "blocked"
        elif overall < 55.0:
            actionability = "needs_info"
        else:
            actionability = "actionable"

        return {
            "clear_title": clear_title,
            "reproduction_steps": reproduction,
            "error_logs": error_logs,
            "environment": environment,
            "expected_behavior": expected,
            "severity": severity,
            "assignee": assignee_score,
            "overall_score": overall,
            "missing_info": missing,
            "clarification_questions": questions[:3],
            "actionability": actionability,
        }

    def _build_questions(
        self,
        lower: str,
        is_defect: bool,
        clear_title: float,
        reproduction: float,
        error_logs: float,
        environment: float,
        expected: float,
        assignee: str,
        missing: list[str],
    ) -> list[str]:
        questions = []
        if not assignee:
            questions.append("No primary owner is assigned. Which engineer should take ownership of this task?")
        if clear_title < 55:
            questions.append("The title lacks specificity. Which service/component and concrete outcome are targeted?")
        if environment < 55:
            if "database" in lower or "timeout" in lower:
                questions.append("Is this database issue occurring in Production, Staging, or a specific cluster?")
            elif "ssl" in lower or "certificate" in lower:
                questions.append("Which exact hostnames or ingress endpoints require certificate renewal?")
            else:
                questions.append("Which target environment (Production, Staging, Mobile, or CI) is affected?")
        if reproduction < 55 and is_defect:
            if "login" in lower:
                questions.append("What client app version and auth flow payload reproduce the login failure?")
            else:
                questions.append("What are the exact reproduction steps or timeline leading to this defect?")
        if error_logs < 55 and is_defect:
            questions.append("Please attach relevant server logs, stack traces, or monitoring snapshots.")
        if expected < 55:
            questions.append("What explicit acceptance criteria define completion for this task?")
        if not questions and missing:
            questions = [f"Please provide clarified details for missing {item}." for item in missing[:3]]
        return questions
