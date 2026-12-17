import os
import shutil
from dotenv import load_dotenv

BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))
BASE_DIR = os.path.dirname(BACKEND_DIR)

# Prefer backend-local env file
load_dotenv(os.path.join(BACKEND_DIR, ".env"))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)

IS_SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))

db_env = os.getenv("DATABASE_URL", "")
if IS_SERVERLESS:
    # On Vercel, force SQLite to /tmp/taskpilot.db to prevent read-only directory errors
    if not db_env or "sqlite" in db_env:
        DATABASE_URL = "sqlite:////tmp/taskpilot.db"
    else:
        DATABASE_URL = db_env
    DATA_DIR = os.getenv("DATA_DIR", "/tmp/data")
else:
    DATABASE_URL = db_env or "sqlite:///./taskpilot.db"
    DATA_DIR = os.getenv("DATA_DIR", os.path.join(BASE_DIR, "data"))


def _parse_cors_origins() -> list[str]:
    raw = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://127.0.0.1:3000",
    ).strip()
    if raw == "*":
        return ["*"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


class Settings:
    APP_ENV: str = os.getenv("APP_ENV", "development").strip().lower()
    IS_SERVERLESS: bool = IS_SERVERLESS

    # Security & Rate Limits
    CORS_ORIGINS: list[str] = _parse_cors_origins()
    API_KEY: str = os.getenv("TASKPILOT_API_KEY", "").strip()
    RATE_LIMIT_CHAT_PER_MIN: int = int(os.getenv("RATE_LIMIT_CHAT_PER_MIN", "30"))
    RATE_LIMIT_PIPELINE_PER_MIN: int = int(os.getenv("RATE_LIMIT_PIPELINE_PER_MIN", "10"))

    DATABASE_URL: str = DATABASE_URL
    DATA_DIR: str = DATA_DIR


settings = Settings()


def ensure_data_seeded():
    source_dir = os.path.join(BASE_DIR, "data")
    target_dir = settings.DATA_DIR
    if os.path.abspath(source_dir) != os.path.abspath(target_dir) and os.path.exists(source_dir):
        try:
            os.makedirs(target_dir, exist_ok=True)
            for fname in os.listdir(source_dir):
                if fname.endswith(".json"):
                    src_file = os.path.join(source_dir, fname)
                    dst_file = os.path.join(target_dir, fname)
                    if not os.path.exists(dst_file) and os.path.isfile(src_file):
                        shutil.copy2(src_file, dst_file)
        except Exception:
            pass


ensure_data_seeded()
