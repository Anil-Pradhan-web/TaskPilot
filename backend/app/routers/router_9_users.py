import json
import logging
import os

from fastapi import APIRouter, HTTPException

from app.config import settings
from app.schemas.common import APIResponse

router = APIRouter(prefix="/api/v1", tags=["users"])
logger = logging.getLogger("taskpilot.api")


@router.get("/users", response_model=APIResponse)
async def get_users():
    """Return the workspace user directory used for assignee names and filters."""
    path = os.path.join(settings.DATA_DIR, "users.json")
    if not os.path.exists(path):
        return APIResponse(success=True, data=[], message="OK")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            users = json.load(handle)
        if not isinstance(users, list):
            users = []
        safe_users = [
            {
                "id": user.get("id"),
                "name": user.get("name"),
                "email": user.get("email"),
                "role": user.get("role"),
                "team": user.get("team"),
                "timezone": user.get("timezone"),
            }
            for user in users
            if isinstance(user, dict) and user.get("id")
        ]
        return APIResponse(success=True, data=safe_users, message="OK")
    except Exception as exc:
        logger.error(f"User directory fetch failed: {exc}")
        raise HTTPException(status_code=500, detail="Failed to fetch user directory")
