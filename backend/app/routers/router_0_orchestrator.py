from datetime import datetime, timedelta
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app import database
from app.models.workflow_run import WorkflowRun
from app.schemas.common import APIResponse
from app.services.agent_0_orchestrator_service import OrchestratorService

router = APIRouter(prefix="/api/v1", tags=["orchestrator"])
logger = logging.getLogger("taskpilot.api")


def run_pipeline_task(run_id: str):
    db = database.SessionLocal()
    try:
        service = OrchestratorService(db)
        service.run_full_pipeline(existing_run_id=run_id)
    except Exception as exc:
        logger.error(f"Background pipeline run failed: {exc}")
    finally:
        db.close()


@router.post("/orchestrate/run", response_model=APIResponse)
def run_pipeline(background_tasks: BackgroundTasks, db: Session = Depends(database.get_db)):
    try:
        active_run = db.query(WorkflowRun).filter(WorkflowRun.status == "running").first()
        if active_run:
            if datetime.utcnow() - active_run.started_at < timedelta(minutes=5):
                raise HTTPException(
                    status_code=409,
                    detail="Another pipeline run is currently active. Please wait for completion.",
                )
            logger.warning(f"Marking stale pipeline run {active_run.id} as failed due to timeout.")
            active_run.status = "failed"
            active_run.completed_at = datetime.utcnow()
            active_run.error_log = "Run timed out / preempted by new execution."
            db.commit()

        run_id = str(uuid.uuid4())
        run = WorkflowRun(id=run_id, status="running", current_agent="ingestion")
        db.add(run)
        db.commit()

        background_tasks.add_task(run_pipeline_task, run_id)

        result = {
            "run_id": run_id,
            "status": "running",
            "completed_agents": [],
        }
        return APIResponse(success=True, data=result, message="Pipeline started in background")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Pipeline run dispatch failed: {exc}")
        raise HTTPException(status_code=500, detail="Pipeline orchestration failed")


@router.get("/orchestrate/status/{run_id}", response_model=APIResponse)
async def pipeline_status(run_id: str, db: Session = Depends(database.get_db)):
    try:
        service = OrchestratorService(db)
        result = service.get_status(run_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Workflow run not found")
        return APIResponse(success=True, data=result, message="OK")
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Pipeline status fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch pipeline status")


@router.get("/orchestrate/latest", response_model=APIResponse)
async def get_latest_pipeline_run(db: Session = Depends(database.get_db)):
    try:
        service = OrchestratorService(db)
        result = service.get_latest_run()
        return APIResponse(
            success=True,
            data=result,
            message="OK",
        )
    except Exception as exc:
        logger.error(f"Latest pipeline fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch latest pipeline run")
