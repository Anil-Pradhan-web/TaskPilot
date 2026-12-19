from collections import defaultdict, deque
import hmac
import logging
import os
import threading
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import check_db_connection, init_db
from app.routers import (
    router_0_orchestrator as orchestrator,
    router_1_ingest as ingest,
    router_2_extract as extract,
    router_3_fuse as fuse,
    router_4_quality as quality,
    router_5_prioritize as prioritize,
    router_6_planner as planner,
    router_7_tasks as tasks,
    router_8_chat as chat,
    router_9_users as users,
)


class SlidingWindowRateLimiter:
    """Thread-safe per-IP sliding-window rate limiter (60s window)."""

    def __init__(self, window_seconds: int = 60):
        self.window = window_seconds
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: tuple[str, str], limit: int) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(self.window - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self):
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter(window_seconds=60)

app = FastAPI(
    title="TaskPilot",
    description="Deterministic Zero-LLM Engineering Workflow Engine with Rule-Based Console",
    version="1.1.0",
)
app.state.rate_limiter = rate_limiter


@app.middleware("http")
async def security_and_telemetry_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:12]
    start = time.perf_counter()
    path = request.url.path

    # Optional API-key boundary for /api/v1/* (exempting /api/v1/health)
    if (
        settings.API_KEY
        and path.startswith("/api/v1/")
        and path != "/api/v1/health"
        and request.method != "OPTIONS"
    ):
        provided = request.headers.get("X-API-Key", "")
        if not provided or not hmac.compare_digest(provided, settings.API_KEY):
            return JSONResponse(
                status_code=401,
                content={"success": False, "message": "Invalid or missing API key.", "data": None},
                headers={"X-Request-ID": request_id},
            )

    # Sliding-window rate limiting on expensive POST endpoints
    if request.method == "POST":
        client_ip = request.client.host if request.client else "unknown"
        if path == "/api/v1/chat":
            allowed, retry_after = rate_limiter.allow(
                (client_ip, "chat"),
                settings.RATE_LIMIT_CHAT_PER_MIN,
            )
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"success": False, "message": "Rate limit exceeded for chat endpoint.", "data": None},
                    headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
                )
        elif path == "/api/v1/orchestrate/run":
            allowed, retry_after = rate_limiter.allow(
                (client_ip, "pipeline"),
                settings.RATE_LIMIT_PIPELINE_PER_MIN,
            )
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"success": False, "message": "Rate limit exceeded for pipeline runs.", "data": None},
                    headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
                )

    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    logging.getLogger("taskpilot.http").info(
        f"request_id={request_id} method={request.method} path={path} status={response.status_code} duration_ms={elapsed_ms}"
    )
    return response


# Register CORSMiddleware AFTER http middleware so CORS headers apply even on 401/429/500 responses
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key", "X-Request-ID"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger = logging.getLogger("taskpilot.api")
    logger.exception(f"Unhandled API error on {request.method} {request.url.path}: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "message": "Internal server error. Please check server logs.",
            "data": None,
        },
    )


# Include routers
app.include_router(ingest.router)
app.include_router(extract.router)
app.include_router(fuse.router)
app.include_router(quality.router)
app.include_router(prioritize.router)
app.include_router(planner.router)
app.include_router(orchestrator.router)
app.include_router(tasks.router)
app.include_router(chat.router)
app.include_router(users.router)


@app.on_event("startup")
async def startup():
    from app.logging_config import setup_logging

    setup_logging()
    init_db()

    if os.getenv("CLEAN_DB_ON_STARTUP") == "true":
        try:
            from app import database
            from app.models.daily_plan import DailyPlan, TimeSlot
            from app.models.priority_score import PriorityScore
            from app.models.quality_report import QualityReport
            from app.models.source_event import SourceEvent
            from app.models.task import MasterTask, TaskCandidate, TaskContextLink
            from app.models.workflow_run import WorkflowRun

            db = database.SessionLocal()
            try:
                db.query(TimeSlot).delete()
                db.query(DailyPlan).delete()
                db.query(PriorityScore).delete()
                db.query(QualityReport).delete()
                db.query(TaskContextLink).delete()
                db.query(MasterTask).delete()
                db.query(TaskCandidate).delete()
                db.query(SourceEvent).delete()
                db.query(WorkflowRun).delete()
                db.commit()
            finally:
                db.close()
            logging.getLogger("taskpilot.api").info("Cleared all database tables on startup (CLEAN_DB_ON_STARTUP=true).")
        except Exception as exc:
            logging.getLogger("taskpilot.api").error(f"Failed to clear database tables on startup: {exc}")


@app.get("/")
async def root():
    return {"message": "TaskPilot API", "version": "1.1.0"}


@app.get("/health")
@app.get("/api/health")
@app.get("/api/v1/health")
async def health():
    db_ok = check_db_connection()
    config_status = {
        "pipeline_mode": "deterministic",
        "llm_scope": "none",
        "zero_llm": True,
        "api_key_enabled": bool(settings.API_KEY),
    }

    payload = {
        "status": "healthy" if db_ok else "unhealthy",
        "database": "connected" if db_ok else "unreachable",
        "config": config_status,
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)
