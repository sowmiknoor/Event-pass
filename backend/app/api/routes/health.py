"""Environment / dependency health check."""
from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.config import settings

router = APIRouter(prefix="/api", tags=["Health"])


@router.get("/health")
def health(db: DbSession):
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:  # noqa: BLE001 - report any DB failure
        database = f"error: {exc.__class__.__name__}"
    return {
        "status": "ok" if database == "ok" else "degraded",
        "environment": settings.environment,
        "database": database,
        "integrations": {
            "google_maps": bool(settings.google_maps_api_key),
            "gemini": bool(settings.gemini_api_key),
            "sslcommerz": bool(settings.sslcommerz_store_id and settings.sslcommerz_store_password),
        },
    }
