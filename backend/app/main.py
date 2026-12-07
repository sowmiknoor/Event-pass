"""EventPass API entry point.

Run from backend/:   uvicorn app.main:app --reload --port 1269
Schema changes go through Alembic (alembic upgrade head), not create_all().

Adding a feature: create app/api/routes/featureN_<name>.py that defines `router =
APIRouter(...)`. It is picked up automatically (no edit to this file, so parallel
feature branches do not conflict here). Guard endpoints with require_permission(...)
and subscribe to app.core.events for cross-feature reactions.
"""
import importlib
import logging
import pkgutil

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.api.routes as routes_pkg
from app.core.config import settings
from app.services import notifications as _notification_subscribers  # noqa: F401 - registers handlers

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")

app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    description="EventPass - event experience, crowd & venue navigation, and organizer intelligence.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every module in app/api/routes with a `router` is mounted. The public catalog goes last so
# its /api/sessions/{id} pattern can never shadow a feature's fixed path (e.g. /sessions/discover).
LAST = ("catalog",)
ROUTER_MODULES = sorted((m.name for m in pkgutil.iter_modules(routes_pkg.__path__)),
                        key=lambda name: (name in LAST, name))
for name in ROUTER_MODULES:
    module = importlib.import_module(f"{routes_pkg.__name__}.{name}")
    if hasattr(module, "router"):
        app.include_router(module.router)


@app.get("/", include_in_schema=False)
def root():
    return {"project": "EventPass", "docs": "/docs", "health": "/api/health"}
