import uuid

from agents.agent_4_quality_agent import QualityAgent
from app.models.quality_report import QualityReport
from app.models.task import MasterTask


class QualityService:
    """Stage 4 service: deterministic task quality linting & actionability audit."""

    def __init__(self, db):
        self.db = db
        self.agent = QualityAgent()

    def evaluate_all(self, commit: bool = True):
        self.db.query(QualityReport).delete(synchronize_session=False)
        self.db.flush()
        tasks = self.db.query(MasterTask).all()

        reports = []
        actionable = 0
        needs_info = 0
        blocked = 0
        total_score = 0.0

        for task in tasks:
            result = self.agent.evaluate(
                title=task.title,
                description=task.description or "",
                task_type=task.task_type or "",
                assignee=task.assignee or "",
                deadline=task.deadline or "",
                urgency=task.urgency or "medium",
                status=task.status or "open",
            )
            report = QualityReport(
                id=str(uuid.uuid4()),
                master_task_id=task.id,
                overall_score=result["overall_score"],
                clear_title_score=result["clear_title"],
                reproduction_steps_score=result["reproduction_steps"],
                error_logs_score=result["error_logs"],
                environment_score=result["environment"],
                expected_behavior_score=result["expected_behavior"],
                severity_score=result["severity"],
                assignee_score=result["assignee"],
                missing_info=result["missing_info"],
                clarification_questions=result["clarification_questions"],
                actionability=result["actionability"],
            )
            self.db.add(report)
            reports.append(self._report_out(report, task.title))
            if report.actionability == "actionable":
                actionable += 1
            elif report.actionability == "blocked":
                blocked += 1
            else:
                needs_info += 1
            total_score += report.overall_score

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return {
            "total_evaluated": len(tasks),
            "actionable": actionable,
            "needs_info": needs_info,
            "blocked": blocked,
            "avg_score": round(total_score / len(tasks), 1) if tasks else 0,
            "reports": reports,
        }

    def get_reports(self):
        tasks = {task.id: task.title for task in self.db.query(MasterTask).all()}
        reports = self.db.query(QualityReport).all()
        return [self._report_out(report, tasks.get(report.master_task_id, "")) for report in reports]

    def _report_out(self, report, task_title):
        return {
            "id": report.id,
            "master_task_id": report.master_task_id,
            "task_id": report.master_task_id,
            "task_title": task_title,
            "title": task_title,
            "overall_score": report.overall_score,
            "score": report.overall_score,
            "clear_title_score": report.clear_title_score,
            "reproduction_steps_score": report.reproduction_steps_score,
            "error_logs_score": report.error_logs_score,
            "environment_score": report.environment_score,
            "expected_behavior_score": report.expected_behavior_score,
            "severity_score": report.severity_score,
            "assignee_score": report.assignee_score,
            "missing_info": report.missing_info or [],
            "missing_fields": report.missing_info or [],
            "clarification_questions": report.clarification_questions or [],
            "actionability": report.actionability,
        }
