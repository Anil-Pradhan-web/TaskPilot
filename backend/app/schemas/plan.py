from pydantic import BaseModel


class DailyPlanRequest(BaseModel):
    user_id: str = "user-001"
    date: str = "2026-07-14"
    buffer_hours: float = 1.0
