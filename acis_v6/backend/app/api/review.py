"""FastAPI Routes for Authentication, Human Review Dashboard, Comparison & Lifecycle Actions (Phase 5.8)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    ALL_ROLES,
    AuthenticatedReviewer,
    create_access_token,
    get_current_reviewer,
    get_db,
    require_roles,
    verify_password,
)
from app.models.governance import User
from app.schemas.review import (
    DashboardSummaryResponse,
    LoginRequest,
    LoginResponse,
    ParcelComparisonResponse,
    ReviewActionRequest,
    ReviewActionResponse,
    ReviewQueueResponse,
    RollbackRequest,
)
from app.services.review_workflow import (
    execute_review_action,
    get_parcel_comparison_detail,
    get_review_dashboard_summary,
    list_review_queue,
    rollback_human_approval,
)

router = APIRouter(prefix="/api/v1", tags=["ACIS V6 Human Review"])


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    """Authenticate an active reviewer and issue a signed HMAC bearer token."""
    user = db.execute(select(User).where(User.username == payload.username)).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    tok = create_access_token(int(user.user_id), str(user.username), str(user.role))
    return LoginResponse(access_token=tok, user_id=int(user.user_id), username=str(user.username), role=str(user.role))


@router.get("/auth/me")
def me(reviewer: AuthenticatedReviewer = Depends(get_current_reviewer)) -> dict:
    """Return current authenticated reviewer identity & role."""
    return {"user_id": reviewer.user_id, "username": reviewer.username, "role": reviewer.role}


@router.get("/review/dashboard", response_model=DashboardSummaryResponse)
def review_dashboard(
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return taluka and village-level review progress metrics (strictly PII-free)."""
    return get_review_dashboard_summary(db)


@router.get("/review/queue", response_model=ReviewQueueResponse)
def review_queue(
    village_code: str | None = Query(default=None, max_length=32),
    priority_tier: str | None = Query(default=None, pattern="^(P0_CRITICAL|P1_HIGH|P2_MEDIUM)$"),
    decision: str = Query(default="PENDING", pattern="^(PENDING|APPROVED|REJECTED|GCP_PINNED)$"),
    has_v2_only: bool = Query(default=False),
    gat_search: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> ReviewQueueResponse:
    """Return paginated review queue sorted by priority tier & score."""
    return list_review_queue(
        db,
        village_code=village_code,
        priority_tier=priority_tier,
        decision=decision,
        has_v2_only=has_v2_only,
        gat_search=gat_search,
        limit=limit,
        offset=offset,
    )


@router.get("/review/parcels/{parcel_id}", response_model=ParcelComparisonResponse)
def parcel_comparison(
    parcel_id: int,
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> ParcelComparisonResponse:
    """Return 3-way RAW vs v1 vs v2 GeoJSON, neighbor context, warnings, and audit trail."""
    return get_parcel_comparison_detail(db, parcel_id)


@router.post("/review/items/{review_id}/action", response_model=ReviewActionResponse)
def review_action(
    review_id: int,
    payload: ReviewActionRequest,
    reviewer: AuthenticatedReviewer = Depends(get_current_reviewer),
    db: Session = Depends(get_db),
) -> ReviewActionResponse:
    """Execute role-controlled APPROVE / REJECT / REQUEST_INVESTIGATION / PIN_GCP transition."""
    res = execute_review_action(db, review_id=review_id, req=payload, reviewer=reviewer)
    db.commit()
    return res


@router.post("/review/items/{review_id}/rollback", response_model=ReviewActionResponse)
def review_rollback(
    review_id: int,
    payload: RollbackRequest,
    reviewer: AuthenticatedReviewer = Depends(get_current_reviewer),
    db: Session = Depends(get_db),
) -> ReviewActionResponse:
    """Traceably roll back an APPROVED review & restore RAW_BHUNAKSHA as current."""
    res = rollback_human_approval(db, review_id=review_id, reason=payload.reason, reviewer=reviewer)
    db.commit()
    return res
