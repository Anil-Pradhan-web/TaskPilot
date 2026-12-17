from datetime import datetime
import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from app.database import Base


class TaskCandidate(Base):
    __tablename__ = "task_candidates"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String, nullable=False)
    description = Column(Text)
    source_event_id = Column(String, ForeignKey("source_events.id", ondelete="CASCADE"), index=True)
    task_type = Column(String)
    status = Column(String, default="open")
    is_hidden = Column(Boolean, default=False)
    assignee = Column(String)
    deadline = Column(String)
    urgency = Column(String)
    confidence = Column(Float)
    estimated_hours = Column(Float, default=1.0)
    artifact_refs = Column(JSON, default=list)
    extraction_run_id = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


class MasterTask(Base):
    __tablename__ = "master_tasks"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String, nullable=False)
    description = Column(Text)
    task_type = Column(String)
    status = Column(String, default="open", index=True)
    assignee = Column(String, index=True)
    deadline = Column(String, index=True)
    urgency = Column(String)
    source_count = Column(Integer, default=1)
    estimated_hours = Column(Float)
    is_duplicate_of = Column(String)
    fusion_run_id = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


class TaskContextLink(Base):
    __tablename__ = "task_context_links"
    __table_args__ = (
        UniqueConstraint("master_task_id", "source_event_id", name="uq_task_context_link"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    master_task_id = Column(String, ForeignKey("master_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    source_event_id = Column(String, ForeignKey("source_events.id", ondelete="CASCADE"), nullable=False, index=True)
    link_type = Column(String)
    similarity_score = Column(Float)
