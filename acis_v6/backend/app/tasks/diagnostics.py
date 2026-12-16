"""Read-Only Background Diagnostic Tasks (ACIS V6 Subphase 6.6).

Guarantees:
- Never modifies RAW_BHUNAKSHA, V1, V2, or HUMAN_APPROVED geometry.
- Never executes review approvals, rejections, or rollbacks.
- Writes ONLY to `processing_jobs` and `audit_logs` (zero PII, sanitized errors).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import time
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.database.session import session_scope
from app.models.governance import AuditLog, ProcessingJob

ALLOWED_DIAGNOSTIC_JOB_TYPES = frozenset(
    {
        "GEOMETRY_VALIDITY_AUDIT",
        "TOPOLOGY_AND_ADJACENCY_AUDIT",
        "VILLAGE_SEAM_AUDIT",
        "GCP_DISTRIBUTION_AUDIT",
    }
)


def _run_readonly_diagnostic_query(
    db: Session,
    *,
    job_type: str,
    scope_type: str,
    village_id: int | None,
) -> dict:
    if job_type not in ALLOWED_DIAGNOSTIC_JOB_TYPES:
        raise ValueError(f"Unsupported diagnostic job_type: {job_type}")

    v_filter = "AND v.village_id = :vid" if scope_type == "VILLAGE" and village_id is not None else ""
    params = {"vid": int(village_id)} if village_id is not None else {}

    if job_type == "GEOMETRY_VALIDITY_AUDIT":
        row = db.execute(
            text(
                f"""
                SELECT
                    COUNT(1) AS total_versions,
                    COUNT(1) FILTER (WHERE g.is_valid_geom = FALSE) AS invalid_versions,
                    COUNT(1) FILTER (WHERE g.stage = 'RAW_BHUNAKSHA') AS raw_count,
                    COUNT(1) FILTER (WHERE g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 1) AS v1_count,
                    COUNT(1) FILTER (WHERE g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 2) AS v2_count,
                    COUNT(1) FILTER (WHERE g.stage = 'HUMAN_APPROVED') AS approved_count
                FROM parcel_geometry_versions g
                JOIN parcels p ON p.parcel_id = g.parcel_id
                JOIN villages v ON v.village_id = p.village_id
                WHERE p.is_active = TRUE {v_filter}
                """
            ),
            params,
        ).mappings().one()
        return {k: int(v) for k, v in row.items()}

    if job_type == "TOPOLOGY_AND_ADJACENCY_AUDIT":
        v_q = "WHERE village_id = :vid" if scope_type == "VILLAGE" and village_id is not None else ""
        v_adj = (
            "WHERE village_a_id = :vid OR village_b_id = :vid"
            if scope_type == "VILLAGE" and village_id is not None
            else ""
        )
        quality_cnt = int(db.execute(text(f"SELECT COUNT(1) FROM geometry_quality_issues {v_q}"), params).scalar_one())
        topo_cnt = int(db.execute(text(f"SELECT COUNT(1) FROM topology_issues {v_q}"), params).scalar_one())
        adj_cnt = int(db.execute(text(f"SELECT COUNT(1) FROM parcel_adjacencies {v_adj}"), params).scalar_one())
        return {
            "geometry_quality_issues": quality_cnt,
            "topology_issues": topo_cnt,
            "parcel_adjacencies": adj_cnt,
        }

    if job_type == "VILLAGE_SEAM_AUDIT":
        v_s = (
            "WHERE village_a_id = :vid OR village_b_id = :vid"
            if scope_type == "VILLAGE" and village_id is not None
            else ""
        )
        row = db.execute(
            text(
                f"""
                SELECT
                    COUNT(1) AS total_seams,
                    COUNT(1) FILTER (WHERE reconciliation_status = 'CONFLICT_FLAGGED') AS conflict_seams,
                    COUNT(1) FILTER (WHERE reconciliation_status = 'PENDING') AS pending_seams
                FROM village_seams
                {v_s}
                """
            ),
            params,
        ).mappings().one()
        return {k: int(v) for k, v in row.items()}

    # GCP_DISTRIBUTION_AUDIT
    v_g = "WHERE village_id = :vid" if scope_type == "VILLAGE" and village_id is not None else ""
    row = db.execute(
        text(
            f"""
            SELECT
                COUNT(1) AS total_gcps,
                COUNT(1) FILTER (WHERE source IN ('RTK_GNSS', 'SURVEY_RECORD')) AS rtk_survey_gcps,
                COUNT(1) FILTER (WHERE source NOT IN ('RTK_GNSS', 'SURVEY_RECORD')) AS visual_reference_gcps,
                COUNT(1) FILTER (WHERE split_role = 'FIT') AS fit_count,
                COUNT(1) FILTER (WHERE split_role = 'VALIDATE') AS validate_count,
                COUNT(1) FILTER (WHERE split_role = 'AUDIT') AS audit_count
            FROM ground_control_points
            {v_g}
            """
        ),
        params,
    ).mappings().one()
    res = {k: int(v) for k, v in row.items()}
    res["epistemic_status"] = "UNVERIFIED_NO_GCP" if res["rtk_survey_gcps"] == 0 else "SURVEY_CHECKPOINTS_AVAILABLE"
    return res


def execute_diagnostic_job_in_session(
    db: Session,
    *,
    job_id: uuid.UUID,
    job_type: str,
    scope_type: str,
    village_id: int | None,
    actor_user_id: int | None,
    retry_count: int = 0,
) -> dict:
    """Execute an allowlisted read-only diagnostic job inside an existing SQLAlchemy session."""
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise ValueError("ProcessingJob not found")
    if job.status == "CANCELLED":
        return {"status": "CANCELLED", "progress_pct": 0}

    t0 = time.perf_counter()
    job.status = "RUNNING"
    job.started_at = datetime.now(timezone.utc)
    db.flush()

    try:
        summary = _run_readonly_diagnostic_query(
            db, job_type=job_type, scope_type=scope_type, village_id=village_id
        )
        elapsed = round(time.perf_counter() - t0, 3)
        job.status = "SUCCEEDED"
        job.finished_at = datetime.now(timezone.utc)
        job.runtime_sec = Decimal(str(elapsed))
        job.error_log = None
        db.add(
            AuditLog(
                user_id=actor_user_id,
                action="JOB_SUCCEEDED",
                entity_type="processing_job",
                entity_id=str(job.job_id),
                metadata_json={
                    "job_type": job_type,
                    "scope_type": scope_type,
                    "scope_id": job.scope_id,
                    "progress_pct": 100,
                    "retry_count": retry_count,
                    "result_summary": summary,
                    "read_only_geometry": True,
                },
            )
        )
        db.flush()
        return summary
    except Exception as exc:
        elapsed = round(time.perf_counter() - t0, 3)
        safe_err = f"{type(exc).__name__}: Diagnostic execution failed"
        job.status = "FAILED"
        job.finished_at = datetime.now(timezone.utc)
        job.runtime_sec = Decimal(str(elapsed))
        job.error_log = safe_err
        db.add(
            AuditLog(
                user_id=actor_user_id,
                action="JOB_FAILED",
                entity_type="processing_job",
                entity_id=str(job.job_id),
                metadata_json={
                    "job_type": job_type,
                    "scope_type": scope_type,
                    "progress_pct": 0,
                    "retry_count": retry_count,
                    "sanitized_error": safe_err,
                },
            )
        )
        db.flush()
        raise


@celery_app.task(
    name="acis_v6.diagnostics.run_job",
    bind=True,
    max_retries=2,
    default_retry_delay=5,
)
def run_diagnostic_task(
    self,
    job_id_str: str,
    job_type: str,
    scope_type: str,
    village_id: int | None = None,
    actor_user_id: int | None = None,
) -> dict:
    """Celery worker task executing an allowlisted read-only diagnostic job."""
    job_uuid = uuid.UUID(job_id_str)
    retries = int(getattr(self.request, "retries", 0))
    with session_scope() as db:
        return execute_diagnostic_job_in_session(
            db,
            job_id=job_uuid,
            job_type=job_type,
            scope_type=scope_type,
            village_id=village_id,
            actor_user_id=actor_user_id,
            retry_count=retries,
        )
