"""FastAPI Routes for Survey Control Validation & Async Diagnostic Jobs (ACIS V6 Subphase 6.6)."""

from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import (
    ALL_ROLES,
    APPROVAL_ROLES,
    AUDIT_READ_ROLES,
    AuthenticatedReviewer,
    get_db,
    require_roles,
)
from app.core.config import get_settings
from app.models.admin_cadastral import Village
from app.models.governance import AuditLog, ProcessingJob
from app.schemas.survey_jobs import (
    DiagnosticJobListResponse,
    DiagnosticJobOut,
    DiagnosticJobSubmitRequest,
    SurveyImportValidationRequest,
    SurveyImportValidationResponse,
)
from app.services.survey_control import validate_survey_import_dry_run
from app.tasks.diagnostics import (
    ALLOWED_DIAGNOSTIC_JOB_TYPES,
    execute_diagnostic_job_in_session,
    run_diagnostic_task,
)

router = APIRouter(prefix="/api/v1", tags=["ACIS V6 Survey & Async Analysis"])


def _build_job_out(db: Session, job: ProcessingJob) -> DiagnosticJobOut:
    logs = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == "processing_job", AuditLog.entity_id == str(job.job_id))
            .order_by(AuditLog.audit_id.desc())
        )
        .scalars()
        .all()
    )
    req_uid = None
    progress = 100 if job.status == "SUCCEEDED" else (50 if job.status == "RUNNING" else 0)
    retry_cnt = 0
    summary = None
    for l in logs:
        meta = l.metadata_json or {}
        if req_uid is None and l.user_id is not None:
            req_uid = int(l.user_id)
        if summary is None and "result_summary" in meta:
            summary = meta["result_summary"]
        if "retry_count" in meta:
            retry_cnt = max(retry_cnt, int(meta["retry_count"]))
        if "progress_pct" in meta and l.action in ("JOB_SUCCEEDED", "JOB_FAILED", "JOB_CANCELLED"):
            progress = int(meta["progress_pct"])

    job_type = job.scope_id.split(":", 1)[0] if ":" in job.scope_id else "LEGACY_PIPELINE"
    return DiagnosticJobOut(
        job_id=str(job.job_id),
        job_type=job_type,
        scope_type=str(job.scope_type),
        scope_id=str(job.scope_id),
        status=str(job.status),
        celery_task_id=job.celery_task_id,
        requested_by_user_id=req_uid,
        progress_pct=progress,
        retry_count=retry_cnt,
        runtime_sec=float(job.runtime_sec) if job.runtime_sec is not None else None,
        sanitized_error=job.error_log,
        result_summary=summary,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


@router.post("/survey/validate-import", response_model=SurveyImportValidationResponse)
def validate_survey_import(
    payload: SurveyImportValidationRequest,
    actor: AuthenticatedReviewer = Depends(require_roles(*APPROVAL_ROLES)),
    db: Session = Depends(get_db),
) -> SurveyImportValidationResponse:
    """Dry-run validate & quarantine survey/RTK points without mutating geometry or GCPs."""
    res = validate_survey_import_dry_run(db, payload, actor)
    db.commit()
    return res


@router.post("/analysis/jobs", response_model=DiagnosticJobOut, status_code=status.HTTP_201_CREATED)
def submit_diagnostic_job(
    payload: DiagnosticJobSubmitRequest,
    actor: AuthenticatedReviewer = Depends(require_roles(*APPROVAL_ROLES)),
    db: Session = Depends(get_db),
) -> DiagnosticJobOut:
    """Enqueue an allowlisted read-only diagnostic job (Celery/Redis)."""
    if payload.job_type not in ALLOWED_DIAGNOSTIC_JOB_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported diagnostic job_type")

    target_label = "TALUKA"
    if payload.scope_type == "VILLAGE":
        if payload.village_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="village_id is required when scope_type='VILLAGE'",
            )
        vil = db.get(Village, int(payload.village_id))
        if vil is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Village not found")
        target_label = str(vil.village_code)

    scope_id = f"{payload.job_type}:{target_label}"[:120]

    # Idempotency: prevent duplicate active QUEUED/RUNNING job for the same scope
    active_dup = db.execute(
        select(ProcessingJob.job_id).where(
            ProcessingJob.scope_type == payload.scope_type,
            ProcessingJob.scope_id == scope_id,
            ProcessingJob.status.in_(("QUEUED", "RUNNING")),
        )
    ).scalar_one_or_none()
    if active_dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active diagnostic job for this scope is already queued or running",
        )

    job = ProcessingJob(
        scope_type=payload.scope_type,
        scope_id=scope_id,
        status="QUEUED",
    )
    db.add(job)
    db.flush()

    db.add(
        AuditLog(
            user_id=actor.user_id,
            action="JOB_SUBMITTED",
            entity_type="processing_job",
            entity_id=str(job.job_id),
            metadata_json={
                "job_type": payload.job_type,
                "scope_type": payload.scope_type,
                "scope_id": scope_id,
                "progress_pct": 0,
            },
        )
    )
    db.flush()

    settings = get_settings()
    eager = (
        os.environ.get("CELERY_TASK_ALWAYS_EAGER", "").strip().lower() in {"1", "true", "yes"}
        or bool(settings.celery_task_always_eager)
    )

    if eager:
        job.celery_task_id = f"eager-{job.job_id}"
        execute_diagnostic_job_in_session(
            db,
            job_id=job.job_id,
            job_type=payload.job_type,
            scope_type=payload.scope_type,
            village_id=payload.village_id,
            actor_user_id=actor.user_id,
        )
    else:
        try:
            async_res = run_diagnostic_task.delay(
                str(job.job_id),
                payload.job_type,
                payload.scope_type,
                payload.village_id,
                actor.user_id,
            )
            job.celery_task_id = str(async_res.id)
        except Exception as exc:
            job.status = "FAILED"
            job.error_log = f"{type(exc).__name__}: Task broker unavailable"
            db.add(
                AuditLog(
                    user_id=actor.user_id,
                    action="JOB_FAILED",
                    entity_type="processing_job",
                    entity_id=str(job.job_id),
                    metadata_json={"sanitized_error": job.error_log, "progress_pct": 0},
                )
            )

    db.commit()
    return _build_job_out(db, job)


@router.get("/analysis/jobs", response_model=DiagnosticJobListResponse)
def list_diagnostic_jobs(
    status_filter: str | None = Query(
        default=None, pattern="^(QUEUED|RUNNING|SUCCEEDED|FAILED|CANCELLED)$"
    ),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> DiagnosticJobListResponse:
    """List diagnostic jobs (admins/qa_approvers see all; others see own submitted jobs)."""
    stmt = select(ProcessingJob).where(ProcessingJob.scope_id.contains(":"))
    cnt_stmt = select(func.count(ProcessingJob.job_id)).where(ProcessingJob.scope_id.contains(":"))

    if actor.role not in AUDIT_READ_ROLES:
        own_ids = select(AuditLog.entity_id).where(
            AuditLog.entity_type == "processing_job",
            AuditLog.action == "JOB_SUBMITTED",
            AuditLog.user_id == actor.user_id,
        )
        stmt = stmt.where(ProcessingJob.job_id.cast(str).in_(own_ids)) if False else stmt.where(
            func.cast(ProcessingJob.job_id, AuditLog.entity_id.type).in_(own_ids)
        )
        cnt_stmt = cnt_stmt.where(func.cast(ProcessingJob.job_id, AuditLog.entity_id.type).in_(own_ids))

    if status_filter is not None:
        stmt = stmt.where(ProcessingJob.status == status_filter)
        cnt_stmt = cnt_stmt.where(ProcessingJob.status == status_filter)

    total = int(db.execute(cnt_stmt).scalar_one())
    rows = (
        db.execute(stmt.order_by(ProcessingJob.created_at.desc()).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    return DiagnosticJobListResponse(
        total_matching=total,
        limit=limit,
        offset=offset,
        items=[_build_job_out(db, j) for j in rows],
    )


@router.get("/analysis/jobs/{job_id}", response_model=DiagnosticJobOut)
def get_diagnostic_job(
    job_id: uuid.UUID,
    actor: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> DiagnosticJobOut:
    """Retrieve diagnostic job status & sanitized summary (owner or qa_approver/admin)."""
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    out = _build_job_out(db, job)
    if actor.role not in AUDIT_READ_ROLES and out.requested_by_user_id != actor.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this job")
    return out


@router.post("/analysis/jobs/{job_id}/cancel", response_model=DiagnosticJobOut)
def cancel_diagnostic_job(
    job_id: uuid.UUID,
    actor: AuthenticatedReviewer = Depends(require_roles(*APPROVAL_ROLES)),
    db: Session = Depends(get_db),
) -> DiagnosticJobOut:
    """Safely cancel a QUEUED job."""
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status not in ("QUEUED", "RUNNING"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only QUEUED/RUNNING jobs can be cancelled")
    job.status = "CANCELLED"
    db.add(
        AuditLog(
            user_id=actor.user_id,
            action="JOB_CANCELLED",
            entity_type="processing_job",
            entity_id=str(job.job_id),
            metadata_json={"progress_pct": 0},
        )
    )
    db.commit()
    return _build_job_out(db, job)
