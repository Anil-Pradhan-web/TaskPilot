from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class IngestRequest(BaseModel):
    sources: List[str] = ["github", "slack", "email", "calendar", "meetings"]


class IngestResponse(BaseModel):
    total_events: int
    per_source: dict
    new_events: int


class ExternalEventIn(BaseModel):
    source: Literal["github", "jira", "slack", "email", "meeting", "calendar", "incident"] = "incident"
    source_id: Optional[str] = Field(default=None, max_length=120)
    title: str = Field(..., min_length=3, max_length=300)
    content: str = Field(default="", max_length=10000)
    author: Optional[str] = Field(default=None, max_length=120)
    timestamp: Optional[str] = None
    priority: Optional[str] = Field(default=None, max_length=30)
    status: Optional[str] = Field(default="open", max_length=30)
    assignee: Optional[str] = Field(default=None, max_length=120)
    deadline: Optional[str] = Field(default=None, max_length=40)
    labels: List[str] = Field(default_factory=list, max_length=25)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ExternalEventsIngestRequest(BaseModel):
    events: List[ExternalEventIn] = Field(..., min_length=1, max_length=200)
    clear: bool = False
    run_pipeline: bool = False


class GitHubIngestRequest(BaseModel):
    repo: str = Field(..., pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    state: Literal["open", "closed", "all"] = "open"
    limit: int = Field(default=20, ge=1, le=50)
    clear: bool = False
