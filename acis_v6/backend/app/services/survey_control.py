"""Survey / RTK-GNSS Control & Dry-Run Import Validation Service (ACIS V6 Subphase 6.6).

Guarantees:
- Never modifies RAW_BHUNAKSHA, V1, V2, or HUMAN_APPROVED geometry.
- Never promotes visual references (BENCHMARK_KMZ, QGIS_PIN, IMAGERY_REFERENCE, OSM_INTERSECTION)
  to independent RTK/GNSS survey checkpoints.
- Enforces strict FIT / VALIDATE / AUDIT separation.
"""

from __future__ import annotations

import math
import statistics

from pyproj import Transformer
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedReviewer
from app.models.admin_cadastral import Village
from app.models.governance import AuditLog
from app.schemas.survey_jobs import (
    SurveyImportRowOutcome,
    SurveyImportValidationRequest,
    SurveyImportValidationResponse,
)

SURVEY_GRADE_SOURCES = frozenset({"RTK_GNSS", "SURVEY_RECORD"})
ALLOWED_IMPORT_CRS = frozenset({"EPSG:4326", "EPSG:32643"})
_WGS84_TO_UTM = Transformer.from_crs(4326, 32643, always_xy=True)
_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)

_MIN_LON, _MAX_LON = 72.0, 81.5
_MIN_LAT, _MAX_LAT = 15.5, 22.5
_DUPLICATE_DIST_M = 0.5


def validate_survey_import_dry_run(
    db: Session,
    req: SurveyImportValidationRequest,
    actor: AuthenticatedReviewer,
) -> SurveyImportValidationResponse:
    """Validate and quarantine survey control points without mutating cadastral geometry or GCPs."""
    village_codes = {
        str(r[0])
        for r in db.execute(select(Village.village_code)).all()
    }

    seen_ids: dict[str, str] = {}
    seen_utm: list[tuple[float, float, str, str]] = []
    outcomes: list[SurveyImportRowOutcome] = []

    validated_cnt = 0
    quarantined_cnt = 0
    survey_valid_cnt = 0
    visual_valid_cnt = 0

    for idx, pt in enumerate(req.points):
        reasons: list[str] = []
        is_survey_grade = pt.source_type in SURVEY_GRADE_SOURCES

        if not (math.isfinite(pt.x) and math.isfinite(pt.y)):
            reasons.append("Non-finite coordinate values")

        crs_norm = pt.crs.strip().upper()
        if crs_norm not in ALLOWED_IMPORT_CRS:
            reasons.append(f"Unsupported CRS {pt.crs!r}; allowed: EPSG:4326, EPSG:32643")

        if is_survey_grade:
            if not pt.instrument_or_method or not pt.instrument_or_method.strip():
                reasons.append("Survey-grade source requires instrument_or_method metadata")
            if not pt.survey_date or not pt.survey_date.strip():
                reasons.append("Survey-grade source requires survey_date metadata")
            if pt.stated_accuracy_m > 2.0:
                reasons.append("Stated accuracy exceeds 2.0 m threshold for RTK_GNSS/SURVEY_RECORD")

        if pt.village_code and pt.village_code not in village_codes:
            reasons.append(f"Unknown village_code {pt.village_code!r}")

        lon_wgs: float | None = None
        lat_wgs: float | None = None
        easting: float | None = None
        northing: float | None = None

        if not reasons or ("Non-finite coordinate values" not in reasons and f"Unsupported CRS {pt.crs!r}; allowed: EPSG:4326, EPSG:32643" not in reasons):
            if crs_norm == "EPSG:4326":
                lon_wgs, lat_wgs = float(pt.x), float(pt.y)
                if not (_MIN_LON <= lon_wgs <= _MAX_LON and _MIN_LAT <= lat_wgs <= _MAX_LAT):
                    reasons.append("WGS84 coordinates outside plausible Maharashtra extent")
                else:
                    easting, northing = _WGS84_TO_UTM.transform(lon_wgs, lat_wgs)
            else:
                easting, northing = float(pt.x), float(pt.y)
                if not (150000.0 <= easting <= 900000.0 and 1700000.0 <= northing <= 2500000.0):
                    reasons.append("EPSG:32643 coordinates outside plausible UTM 43N extent")
                else:
                    lon_wgs, lat_wgs = _UTM_TO_WGS84.transform(easting, northing)

        pid_key = pt.point_id.strip()
        if pid_key in seen_ids:
            prev_role = seen_ids[pid_key]
            if prev_role != pt.split_role:
                reasons.append(
                    f"FIT/VALIDATE/AUDIT role conflict: point_id {pid_key!r} already used as {prev_role}"
                )
            else:
                reasons.append(f"Duplicate point_id {pid_key!r} in batch")
        else:
            seen_ids[pid_key] = pt.split_role

        if easting is not None and northing is not None:
            for pe, pn, pr, ppid in seen_utm:
                if math.hypot(easting - pe, northing - pn) < _DUPLICATE_DIST_M:
                    if pr != pt.split_role:
                        reasons.append(
                            f"Spatial FIT/VALIDATE/AUDIT conflict (<0.5 m from {ppid} [{pr}])"
                        )
                    else:
                        reasons.append(f"Suspiciously close duplicate (<0.5 m from {ppid})")
                    break
            seen_utm.append((easting, northing, pt.split_role, pid_key))

        if reasons:
            quarantined_cnt += 1
            status_str = "QUARANTINED"
        else:
            validated_cnt += 1
            status_str = "VALIDATED_DRY_RUN"
            if is_survey_grade:
                survey_valid_cnt += 1
            else:
                visual_valid_cnt += 1

        outcomes.append(
            SurveyImportRowOutcome(
                row_index=idx,
                point_id=pid_key,
                source_type=pt.source_type,
                split_role=pt.split_role,
                survey_grade_eligible=is_survey_grade,
                status=status_str,
                reasons=reasons,
                lon_wgs84=round(lon_wgs, 7) if lon_wgs is not None else None,
                lat_wgs84=round(lat_wgs, 7) if lat_wgs is not None else None,
            )
        )

    audit = AuditLog(
        user_id=actor.user_id,
        action="SURVEY_IMPORT_VALIDATED",
        entity_type="survey_import_batch",
        entity_id=req.batch_label[:80],
        metadata_json={
            "source_filename": req.source_filename[:160],
            "total_submitted": len(req.points),
            "validated_count": validated_cnt,
            "quarantined_count": quarantined_cnt,
            "survey_grade_validated_count": survey_valid_cnt,
            "visual_reference_validated_count": visual_valid_cnt,
            "dry_run_only": True,
        },
    )
    db.add(audit)
    db.flush()

    return SurveyImportValidationResponse(
        batch_label=req.batch_label,
        source_filename=req.source_filename,
        total_submitted=len(req.points),
        validated_count=validated_cnt,
        quarantined_count=quarantined_cnt,
        survey_grade_validated_count=survey_valid_cnt,
        visual_reference_validated_count=visual_valid_cnt,
        audit_log_id=int(audit.audit_id),
        rows=outcomes,
    )


def compute_independent_validation_metrics(residuals_m: list[float]) -> dict[str, float | int | None]:
    """Compute RMSE, mean, median, P95, and max error ONLY when eligible VALIDATE residuals exist."""
    if not residuals_m:
        return {
            "eligible_validate_count": 0,
            "rmse_m": None,
            "mean_error_m": None,
            "median_error_m": None,
            "p95_error_m": None,
            "max_error_m": None,
        }
    ordered = sorted(float(r) for r in residuals_m)
    n = len(ordered)
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    rmse = math.sqrt(sum(r * r for r in ordered) / n)
    return {
        "eligible_validate_count": n,
        "rmse_m": round(rmse, 4),
        "mean_error_m": round(statistics.fmean(ordered), 4),
        "median_error_m": round(statistics.median(ordered), 4),
        "p95_error_m": round(ordered[p95_idx], 4),
        "max_error_m": round(ordered[-1], 4),
    }
