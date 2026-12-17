import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import APIResponse
from app.schemas.ingestion import (
    ExternalEventsIngestRequest,
    GitHubIngestRequest,
    IngestRequest,
)
from app.services.agent_0_orchestrator_service import OrchestratorService
from app.services.agent_1_ingestion_service import IngestionService

router = APIRouter(prefix="/api/v1", tags=["ingestion"])
logger = logging.getLogger("taskpilot.api")


@router.post("/ingest", response_model=APIResponse)
async def ingest_data(request: IngestRequest, db: Session = Depends(get_db)):
    try:
        service = IngestionService(db)
        result = service.ingest_all(request.sources)
        return APIResponse(success=True, data=result, message="Ingestion completed")
    except Exception as exc:
        logger.error(f"Ingestion failed: {exc}")
        raise HTTPException(status_code=500, detail="Data ingestion failed")


@router.post("/ingest/events", response_model=APIResponse)
async def ingest_custom_events(request: ExternalEventsIngestRequest, db: Session = Depends(get_db)):
    try:
        service = IngestionService(db)
        events_dicts = [ev.model_dump() for ev in request.events]
        result = service.ingest_custom_events(events_dicts, clear=request.clear)
        if request.run_pipeline and result["new_events"] > 0:
            pipeline_res = OrchestratorService(db).run_full_pipeline(incremental=not request.clear)
            result["pipeline_status"] = pipeline_res.get("status")
        return APIResponse(success=True, data=result, message="Custom events ingested")
    except Exception as exc:
        logger.error(f"Custom event ingestion failed: {exc}")
        raise HTTPException(status_code=500, detail="Custom event ingestion failed")


@router.post("/ingest/github", response_model=APIResponse)
async def ingest_github_repo(request: GitHubIngestRequest, db: Session = Depends(get_db)):
    try:
        service = IngestionService(db)
        result = service.ingest_github_repo(
            repo=request.repo,
            state=request.state,
            limit=request.limit,
            clear=request.clear,
        )
        return APIResponse(success=True, data=result, message=f"Ingested GitHub issues/PRs from {request.repo}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except httpx.HTTPStatusError as exc:
        status = 404 if exc.response.status_code == 404 else 502
        raise HTTPException(status_code=status, detail=f"GitHub API returned HTTP {exc.response.status_code}")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Unable to reach GitHub API")
    except Exception as exc:
        logger.error(f"GitHub ingestion failed: {exc}")
        raise HTTPException(status_code=500, detail="GitHub ingestion failed")


@router.get("/ingest/status", response_model=APIResponse)
async def ingest_status(db: Session = Depends(get_db)):
    try:
        service = IngestionService(db)
        count = service.get_event_count()
        return APIResponse(success=True, data={"total_events": count}, message="OK")
    except Exception as exc:
        logger.error(f"Ingest status failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch ingest status")
