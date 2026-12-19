from datetime import datetime
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.daily_plan import DailyPlan
from app.schemas.common import APIResponse
from app.schemas.plan import DailyPlanRequest
from app.services.agent_6_planning_service import PlanningService

router = APIRouter(prefix="/api/v1", tags=["planning"])
logger = logging.getLogger("taskpilot.api")


def _validate_iso_date(date_str: str) -> str:
    try:
        datetime.strptime(date_str.strip(), "%Y-%m-%d")
        return date_str.strip()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Expected YYYY-MM-DD.")


@router.post("/daily-plan", response_model=APIResponse)
async def generate_plan(request: DailyPlanRequest, db: Session = Depends(get_db)):
    clean_date = _validate_iso_date(request.date)
    try:
        service = PlanningService(db)
        result = service.generate_plan(request.user_id, clean_date, request.buffer_hours)
        return APIResponse(success=True, data=result, message="Daily plan generated")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Plan generation failed: {exc}")
        raise HTTPException(status_code=500, detail="Daily plan generation failed")


@router.get("/daily-plan/{date}", response_model=APIResponse)
async def get_plan(
    date: str,
    user_id: str = Query("user-001", description="Workspace user whose plan should be fetched"),
    db: Session = Depends(get_db),
):
    clean_date = _validate_iso_date(date)
    try:
        service = PlanningService(db)
        result = service.get_plan(clean_date, user_id=user_id)
        return APIResponse(success=True, data=result, message="OK")
    except Exception as exc:
        logger.error(f"Plan fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch daily plan")


@router.get("/daily-plans", response_model=APIResponse)
async def list_plans(
    user_id: str = Query("user-001", description="Workspace user whose planned dates should be listed"),
    db: Session = Depends(get_db),
):
    try:
        plans = (
            db.query(DailyPlan)
            .filter(DailyPlan.user_id == user_id)
            .order_by(DailyPlan.plan_date.asc())
            .all()
        )
        dates = sorted({p.plan_date for p in plans})
        return APIResponse(success=True, data=dates, message="OK")
    except Exception as exc:
        logger.error(f"Plans list failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to list daily plans")


@router.get("/planner/calendar", response_model=APIResponse)
async def get_calendar(db: Session = Depends(get_db)):
    try:
        service = PlanningService(db)
        result = service.get_calendar()
        return APIResponse(success=True, data=result, message="OK")
    except Exception as exc:
        logger.error(f"Calendar fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch calendar")


@router.get("/planner/day/{date}", response_model=APIResponse)
async def get_day(
    date: str,
    user_id: str = Query("user-001", description="Workspace user whose day details should be fetched"),
    db: Session = Depends(get_db),
):
    clean_date = _validate_iso_date(date)
    try:
        service = PlanningService(db)
        result = service.get_day_details(clean_date, user_id=user_id)
        return APIResponse(success=True, data=result, message="OK")
    except Exception as exc:
        logger.error(f"Day detail fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch day details")


@router.post("/planner/schedule", response_model=APIResponse)
async def schedule_tasks(
    start_date: str = Query(..., description="YYYY-MM-DD, scheduling window start"),
    db: Session = Depends(get_db),
):
    clean_date = _validate_iso_date(start_date)
    try:
        service = PlanningService(db)
        result = service.schedule_unplanned_tasks(clean_date)
        return APIResponse(success=True, data=result, message="Schedule generated")
    except Exception as exc:
        logger.error(f"Scheduling failed: {exc}")
        raise HTTPException(status_code=500, detail="Multi-day schedule generation failed")
