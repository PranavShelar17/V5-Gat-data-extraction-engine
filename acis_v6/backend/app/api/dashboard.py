"""Read-Only Executive Dashboard FastAPI Router (ACIS V6 Subphase 6.2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import ALL_ROLES, AuthenticatedReviewer, get_db, require_roles
from app.schemas.dashboard import ExecutiveDashboardSummaryResponse
from app.services.dashboard_service import get_executive_dashboard_summary

router = APIRouter(prefix="/api/v1/dashboard", tags=["ACIS V6 Dashboard"])


@router.get("/summary", response_model=ExecutiveDashboardSummaryResponse)
def executive_dashboard_summary(
    district_id: int | None = Query(default=None, ge=1),
    taluka_id: int | None = Query(default=None, ge=1),
    village_id: int | None = Query(default=None, ge=1),
    status_filter: str | None = Query(default=None, pattern="^(HAS_PENDING|HAS_V2|HAS_SEAM_CONFLICT)$"),
    gat_search: str | None = Query(default=None, max_length=40),
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> ExecutiveDashboardSummaryResponse:
    """Return live database KPIs, epistemic status, and village-level progress (zero PII)."""
    return get_executive_dashboard_summary(
        db,
        district_id=district_id,
        taluka_id=taluka_id,
        village_id=village_id,
        status_filter=status_filter,
        gat_search=gat_search,
    )
