from pydantic import BaseModel, Field
from typing import List, Literal, Optional

TaskStatusLiteral = Literal["open", "in_progress", "blocked", "done"]
TaskUrgencyLiteral = Literal["low", "medium", "high", "critical"]


class TaskCandidateOut(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    task_type: Optional[str] = None
    status: str = "open"
    is_hidden: bool = False
    assignee: Optional[str] = None
    deadline: Optional[str] = None
    urgency: Optional[str] = None
    confidence: Optional[float] = None
    estimated_hours: Optional[float] = 1.0
    artifact_refs: List[str] = []
    source_event_id: Optional[str] = None


class MasterTaskOut(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    task_type: Optional[str] = None
    status: str = "open"
    assignee: Optional[str] = None
    deadline: Optional[str] = None
    urgency: Optional[str] = None
    source_count: int = 1
    estimated_hours: Optional[float] = None
    sources: List[str] = []


class TaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = ""
    task_type: str = "request"
    urgency: TaskUrgencyLiteral = "medium"
    status: TaskStatusLiteral = "open"
    assignee: Optional[str] = None
    deadline: Optional[str] = None
    estimated_hours: float = Field(default=1.5, ge=0.25, le=40.0)
    source: str = "manual"


class TaskUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=200)
    description: Optional[str] = None
    task_type: Optional[str] = None
    status: Optional[TaskStatusLiteral] = None
    urgency: Optional[TaskUrgencyLiteral] = None
    assignee: Optional[str] = None
    deadline: Optional[str] = None
    estimated_hours: Optional[float] = Field(default=None, ge=0.25, le=40.0)


class TaskStatusUpdate(BaseModel):
    status: TaskStatusLiteral = "done"


class ExtractRequest(BaseModel):
    include_hidden: bool = True
    min_confidence: float = 0.5


class ExtractResponse(BaseModel):
    total_tasks: int
    explicit_tasks: int
    hidden_tasks: int
    tasks: List[TaskCandidateOut]


class FuseResponse(BaseModel):
    input_candidates: int
    master_tasks: int
    duplicates_merged: int
