"""ACIS V6 FastAPI Application Entrypoint (Health, Human Review API & Interactive Workbench)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app.api.admin import router as admin_router
from app.api.dashboard import router as dashboard_router
from app.api.explorer import router as explorer_router
from app.api.health import db_health
from app.api.review import router as review_router
from app.api.survey_jobs import router as survey_jobs_router
from app.api.tiles import router as tiles_router
from app.core.auth import validate_startup_auth_config

_STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def _lifespan(_: FastAPI):
    validate_startup_auth_config()
    yield


app = FastAPI(
    title="ACIS V6 Autonomous Cadastral Intelligence API",
    version="0.6.6",
    description="PII-free Survey Control, Async Diagnostics, Human Review, Explorer, Vector Tiles & RBAC API",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.add_api_route("/health/db", db_health, methods=["GET"], tags=["Health"])
app.include_router(review_router)
app.include_router(admin_router)
app.include_router(dashboard_router)
app.include_router(tiles_router)
app.include_router(explorer_router)
app.include_router(survey_jobs_router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/review", response_class=HTMLResponse, include_in_schema=False)
def serve_review_workbench() -> HTMLResponse:
    """Serve the interactive Phase 5.8 Human Review & Map Comparison Workbench."""
    html_path = _STATIC_DIR / "review_ui.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
