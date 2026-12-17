from datetime import datetime
import uuid

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from app.database import Base


class PriorityScore(Base):
    __tablename__ = "priority_scores"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    master_task_id = Column(String, ForeignKey("master_tasks.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    overall_score = Column(Float, nullable=False)
    severity_score = Column(Float)
    deadline_score = Column(Float)
    production_impact_score = Column(Float)
    customer_impact_score = Column(Float)
    dependency_score = Column(Float)
    blocker_score = Column(Float)
    business_impact_score = Column(Float)
    quality_factor_score = Column(Float)
    rank = Column(Integer, index=True)
    explanation = Column(Text)
    priority_reason = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)
