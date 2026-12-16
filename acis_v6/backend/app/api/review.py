"""FastAPI Routes for Authentication, Human Review Dashboard, Comparison & Lifecycle Actions (Phase 5.8)."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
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
from app.core.config import get_settings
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

_DISABLED_DECISION_MSG = (
    "Review decisions are disabled in this environment. Implementation and validation are "
    "permitted only using isolated test data until separate production authorization is granted."
)


def _enforce_review_decisions_allowed(db: Session, review_id: int) -> None:
    """Block live/production review mutations unless explicitly enabled."""
    settings = get_settings()
    env_flag = os.environ.get("ACIS_REVIEW_DECISIONS_ENABLED")
    enabled = (
        env_flag.strip().lower() in {"1", "true", "yes"}
        if env_flag is not None
        else bool(settings.review_decisions_enabled)
    )
    if enabled:
        return

    env_name = (os.environ.get("ENVIRONMENT") or settings.environment or "local_dev").strip().lower()
    if env_name == "local_dev":
        v_name = db.execute(
            text(
                """
                SELECT v.village_name_en
                FROM human_reviews hr
                LEFT JOIN parcels p ON p.parcel_id = hr.parcel_id
                LEFT JOIN villages v ON v.village_id = p.village_id
                WHERE hr.review_id = :rid
                """
            ),
            {"rid": int(review_id)},
        ).scalar_one_or_none()
        if v_name in ("Phase58Vill", "Phase65TestVill"):
            return

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_DISABLED_DECISION_MSG)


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


@router.get("/review/config")
def review_config(_: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES))) -> dict:
    """Return read-only review execution guard status for the workbench UI."""
    settings = get_settings()
    env_flag = os.environ.get("ACIS_REVIEW_DECISIONS_ENABLED")
    enabled = (
        env_flag.strip().lower() in {"1", "true", "yes"}
        if env_flag is not None
        else bool(settings.review_decisions_enabled)
    )
    env_name = (os.environ.get("ENVIRONMENT") or settings.environment or "local_dev").strip()
    return {
        "review_decisions_enabled": enabled,
        "environment": env_name,
        "restriction_notice": _DISABLED_DECISION_MSG,
    }


@router.get("/review/gcp-summary")
def review_gcp_summary(
    village_id: int | None = Query(default=None, ge=1),
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Return read-only GCP breakdown separating FIT/VALIDATE/AUDIT and visual vs survey checkpoints."""
    where_sql = "WHERE g.village_id = :vid" if village_id is not None else ""
    params = {"vid": int(village_id)} if village_id is not None else {}
    rows = db.execute(
        text(
            f"""
            SELECT g.split_role, g.source, g.constraint_tier, COUNT(1) AS cnt,
                   MIN(g.horizontal_accuracy_m)::float8 AS min_acc_m,
                   MAX(g.horizontal_accuracy_m)::float8 AS max_acc_m
            FROM ground_control_points g
            {where_sql}
            GROUP BY 1, 2, 3
            ORDER BY 1, 2, 3
            """
        ),
        params,
    ).mappings().all()

    breakdown = [
        {
            "split_role": str(r["split_role"]),
            "source": str(r["source"]),
            "constraint_tier": str(r["constraint_tier"]),
            "count": int(r["cnt"]),
            "min_accuracy_m": float(r["min_acc_m"]) if r["min_acc_m"] is not None else None,
            "max_accuracy_m": float(r["max_acc_m"]) if r["max_acc_m"] is not None else None,
        }
        for r in rows
    ]
    rtk_cnt = sum(b["count"] for b in breakdown if b["source"] in ("RTK_GNSS", "SURVEY_RECORD"))
    visual_cnt = sum(b["count"] for b in breakdown if b["source"] not in ("RTK_GNSS", "SURVEY_RECORD"))
    eligible_validate = sum(
        b["count"]
        for b in breakdown
        if b["split_role"] == "VALIDATE" and b["source"] in ("RTK_GNSS", "SURVEY_RECORD")
    )
    return {
        "rtk_survey_count": rtk_cnt,
        "visual_reference_count": visual_cnt,
        "eligible_validate_count": eligible_validate,
        "rmse_m": None,
        "mean_error_m": None,
        "median_error_m": None,
        "p95_error_m": None,
        "max_error_m": None,
        "breakdown": breakdown,
        "epistemic_notice": (
            "Visual pins (QGIS_PIN / BENCHMARK_KMZ / OSM_INTERSECTION) and FIT points are NOT "
            "independent survey verification. Survey accuracy metrics remain unavailable until "
            "independent RTK_GNSS or SURVEY_RECORD VALIDATE checkpoints are ingested."
        ),
    }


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
    _enforce_review_decisions_allowed(db, review_id)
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
    _enforce_review_decisions_allowed(db, review_id)
    res = rollback_human_approval(db, review_id=review_id, reason=payload.reason, reviewer=reviewer)
    db.commit()
    return res
