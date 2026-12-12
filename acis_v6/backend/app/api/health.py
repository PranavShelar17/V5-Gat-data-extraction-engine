"""Lightweight FastAPI health endpoint for Phase 3 database verification."""

from __future__ import annotations

from dataclasses import asdict
from fastapi import FastAPI, HTTPException

from app.database.health import check_database_health

app = FastAPI(title="ACIS V6 Database Foundation API", version="0.1.0")


@app.get("/health/db")
def db_health() -> dict:
    """Return PostgreSQL & PostGIS verification status without exposing credentials."""
    try:
        status = check_database_health()
        return asdict(status)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database health check failed: {type(exc).__name__}") from exc
