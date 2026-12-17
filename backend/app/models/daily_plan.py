from datetime import datetime
import uuid

from sqlalchemy import Column, DateTime, Float, ForeignKey, JSON, String, UniqueConstraint
from app.database import Base


class DailyPlan(Base):
    __tablename__ = "daily_plans"
    __table_args__ = (
        UniqueConstraint("user_id", "plan_date", name="uq_user_plan_date"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, index=True)
    plan_date = Column(String, nullable=False, index=True)
    available_hours = Column(Float)
    planned_hours = Column(Float)
    buffer_hours = Column(Float)
    load_status = Column(String)
    recommendations = Column(JSON)
    overflow_tasks = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)


class TimeSlot(Base):
    __tablename__ = "time_slots"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    daily_plan_id = Column(String, ForeignKey("daily_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    master_task_id = Column(String, ForeignKey("master_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    start_time = Column(String, nullable=False)
    end_time = Column(String, nullable=False)
    slot_type = Column(String)
    priority_level = Column(String)
    title = Column(String)
