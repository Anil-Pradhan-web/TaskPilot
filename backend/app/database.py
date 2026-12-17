import logging
import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

logger = logging.getLogger("taskpilot.database")


def create_db_engine():
    url = settings.DATABASE_URL
    if "sqlite" in url and ":memory:" not in url:
        clean_path = url.replace("sqlite:////", "/").replace("sqlite:///", "")
        if not clean_path.startswith("/"):
            clean_path = "/" + clean_path
        db_dir = os.path.dirname(clean_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

    connect_args = {"check_same_thread": False, "timeout": 45} if "sqlite" in url else {}
    eng = create_engine(url, connect_args=connect_args)
    with eng.connect() as conn:
        conn.execute(text("SELECT 1"))
    return eng


engine = create_db_engine()


@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if "sqlite" not in str(engine.url):
        return
    try:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        if getattr(settings, "IS_SERVERLESS", False):
            cursor.execute("PRAGMA journal_mode=DELETE")
        else:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()
    except Exception:
        pass


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


_db_initialized = False


def _ensure_sqlite_columns(target_engine):
    """Idempotently add new columns to existing SQLite tables if upgrading in place."""
    if "sqlite" not in str(target_engine.url):
        return
    required = {
        "task_candidates": [
            ("status", "VARCHAR DEFAULT 'open'"),
            ("estimated_hours", "FLOAT DEFAULT 1.0"),
            ("artifact_refs", "JSON"),
        ],
    }
    try:
        with target_engine.begin() as conn:
            for table, columns in required.items():
                existing = {
                    row[1]
                    for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
                }
                if not existing:
                    continue
                for col_name, col_def in columns:
                    if col_name not in existing:
                        conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
    except Exception as exc:
        logger.warning(f"Schema column check skipped: {exc}")


def init_db():
    global _db_initialized
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns(engine)
    _db_initialized = True
    seed_if_empty()


def check_db_connection() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error(f"Database readiness probe failed: {exc}")
        return False


def seed_if_empty():
    auto_seed = os.getenv("TASKPILOT_AUTO_SEED")
    if auto_seed is None:
        auto_seed = "0" if settings.APP_ENV == "test" else "1"
    if auto_seed != "1":
        return

    try:
        from app.models.task import MasterTask
        from app.services.agent_0_orchestrator_service import OrchestratorService

        db = SessionLocal()
        try:
            if db.query(MasterTask).count() == 0:
                logger.info("Database is empty on startup. Auto-running deterministic pipeline with demo dataset...")
                OrchestratorService(db).run_full_pipeline()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Auto-seeding pipeline failed: {e}")


def get_db():
    global _db_initialized
    if not _db_initialized:
        init_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
