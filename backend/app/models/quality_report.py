from datetime import datetime
import uuid

from sqlalchemy import Column, DateTime, Float, ForeignKey, JSON, String
from app.database import Base


class QualityReport(Base):
    __tablename__ = "quality_reports"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    master_task_id = Column(String, ForeignKey("master_tasks.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    overall_score = Column(Float, nullable=False)
    clear_title_score = Column(Float)
    reproduction_steps_score = Column(Float)
    error_logs_score = Column(Float)
    environment_score = Column(Float)
    expected_behavior_score = Column(Float)
    severity_score = Column(Float)
    assignee_score = Column(Float)
    missing_info = Column(JSON)
    clarification_questions = Column(JSON)
    actionability = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
