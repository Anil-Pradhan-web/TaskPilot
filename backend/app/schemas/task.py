from pydantic import BaseModel, Field
from typing import Literal, Optional

TaskStatusLiteral = Literal["open", "in_progress", "blocked", "done"]
TaskUrgencyLiteral = Literal["low", "medium", "high", "critical"]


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
