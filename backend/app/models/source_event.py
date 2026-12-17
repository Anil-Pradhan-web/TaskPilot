from datetime import datetime
import uuid

from sqlalchemy import Column, DateTime, JSON, String, Text, UniqueConstraint
from app.database import Base


class SourceEvent(Base):
    __tablename__ = "source_events"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_source_event_identity"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    source = Column(String, nullable=False, index=True)
    source_id = Column(String)
    event_type = Column(String, nullable=False)
    title = Column(String)
    content = Column(Text)
    author = Column(String)
    timestamp = Column(DateTime, index=True)
    metadata_json = Column(JSON)
    ingestion_run_id = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
