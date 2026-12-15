"""ACIS V6 FastAPI Application Entrypoint (Health, Human Review API & Interactive Workbench)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app.api.health import db_health
from app.api.review import router as review_router

_STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="ACIS V6 Autonomous Cadastral Intelligence API",
    version="0.5.8",
    description="PII-free Human Review, Multi-Version Comparison & Audit-Controlled Geometry Lifecycle API",
)

app.add_api_route("/health/db", db_health, methods=["GET"], tags=["Health"])
app.include_router(review_router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/review", response_class=HTMLResponse, include_in_schema=False)
def serve_review_workbench() -> HTMLResponse:
    """Serve the interactive Phase 5.8 Human Review & Map Comparison Workbench."""
    html_path = _STATIC_DIR / "review_ui.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
