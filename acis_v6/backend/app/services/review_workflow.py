"""Audit-Controlled Human Review & Geometry Lifecycle Service (ACIS V6 Phase 5.8).

Guarantees:
- Never modifies `RAW_BHUNAKSHA` (`version_no = 1`) or historical `CANDIDATE_ALIGNED` rows.
- Never auto-promotes geometry; `HUMAN_APPROVED` is created ONLY inside `APPROVE` after
  verifying an active authorized reviewer (`gis_engineer`, `qa_approver`, `admin`).
- Prevents duplicate approval/rejection transitions (409 Conflict unless rolled back first).
- Never exposes landholder PII (`holder_name`, `khata_no`) in any query or response.
- Never labels visual/manual pins as `VERIFIED_RTK_SURVEY`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

from fastapi import HTTPException, status
from geoalchemy2.shape import to_shape
from pyproj import Transformer
import shapely
from shapely.geometry import MultiPolygon
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import APPROVAL_ROLES, TRIAGE_ROLES, AuthenticatedReviewer
from app.models.evidence_gcp import GroundControlPoint
from app.models.geometry_topology import ParcelGeometryVersion
from app.models.governance import AuditLog, HumanReview
from app.schemas.review import (
    DashboardSummaryResponse,
    ParcelComparisonResponse,
    ReviewActionRequest,
    ReviewActionResponse,
    ReviewQueueItem,
    ReviewQueueResponse,
    VersionGeometryInfo,
    VillageProgressItem,
)
from app.services.geometry_versions import create_geometry_version

_EPISTEMIC_BANNER = (
    "Visual/evidence alignments and manual QGIS pins are NOT independent RTK/GNSS survey verification. "
    "VERIFIED status requires independent RTK_GNSS or SURVEY_RECORD AUDIT checkpoints."
)
_TO_UTM = Transformer.from_crs(4326, 32643, always_xy=True)


def get_review_dashboard_summary(db: Session) -> DashboardSummaryResponse:
    """Aggregate live review queue progress across all 117 Baramati villages (zero PII)."""
    totals = db.execute(
        text(
            """
            SELECT
                (SELECT COUNT(*) FROM villages) AS total_villages,
                (SELECT COUNT(*) FROM parcels WHERE is_active = TRUE AND parcel_kind = 'SQLITE_GAT') AS total_parcels,
                (SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'CANDIDATE_ALIGNED' AND version_no = 2) AS total_v2,
                (SELECT COUNT(*) FROM human_reviews WHERE decision = 'PENDING') AS pending_total,
                (SELECT COUNT(*) FROM human_reviews WHERE decision = 'PENDING' AND parcel_id IS NOT NULL) AS pending_parcels,
                (SELECT COUNT(*) FROM human_reviews WHERE decision = 'PENDING' AND seam_id IS NOT NULL) AS pending_seams,
                (SELECT COUNT(*) FROM human_reviews WHERE decision = 'APPROVED') AS approved_cnt,
                (SELECT COUNT(*) FROM human_reviews WHERE decision = 'REJECTED') AS rejected_cnt,
                (SELECT COUNT(*) FROM human_reviews WHERE decision = 'GCP_PINNED') AS gcp_pinned_cnt,
                (SELECT COUNT(*) FROM validation_results WHERE parcel_id IS NOT NULL AND validation_status = 'UNRESOLVED') AS unresolved_cnt,
                (SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'HUMAN_APPROVED' AND is_current = TRUE) AS human_approved_cnt,
                (SELECT COUNT(*) FROM validation_results WHERE parcel_id IS NOT NULL AND validation_status = 'VERIFIED') AS verified_cnt
            """
        )
    ).mappings().one()

    tier_rows = db.execute(
        text(
            """
            SELECT COALESCE(NULLIF(reviewer_notes, '')::jsonb->>'priority_tier', 'UNKNOWN') AS tier, COUNT(*) AS cnt
            FROM human_reviews
            WHERE decision = 'PENDING'
            GROUP BY 1
            """
        )
    ).all()
    tiers = {str(t): int(c) for t, c in tier_rows}

    v_rows = db.execute(
        text(
            """
            SELECT v.village_id, v.village_code, v.village_name_en,
                   COUNT(DISTINCT p.parcel_id) AS total_parcels,
                   COUNT(DISTINCT v2.parcel_id) AS v2_proposals,
                   COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'PENDING') AS pending_reviews,
                   COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'APPROVED') AS approved_reviews,
                   COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'REJECTED') AS rejected_reviews,
                   COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'GCP_PINNED') AS gcp_pinned_reviews,
                   COUNT(DISTINCT vr.parcel_id) FILTER (WHERE vr.validation_status = 'UNRESOLVED') AS unresolved_parcels,
                   COUNT(DISTINCT ha.parcel_id) AS human_approved_geoms
            FROM villages v
            LEFT JOIN parcels p ON p.village_id = v.village_id AND p.is_active = TRUE AND p.parcel_kind = 'SQLITE_GAT'
            LEFT JOIN parcel_geometry_versions v2 ON v2.parcel_id = p.parcel_id AND v2.stage = 'CANDIDATE_ALIGNED' AND v2.version_no = 2
            LEFT JOIN human_reviews hr ON hr.parcel_id = p.parcel_id
            LEFT JOIN validation_results vr ON vr.parcel_id = p.parcel_id
            LEFT JOIN parcel_geometry_versions ha ON ha.parcel_id = p.parcel_id AND ha.stage = 'HUMAN_APPROVED' AND ha.is_current = TRUE
            GROUP BY v.village_id, v.village_code, v.village_name_en
            ORDER BY v.village_name_en ASC
            """
        )
    ).mappings().all()

    return DashboardSummaryResponse(
        total_villages=int(totals["total_villages"]),
        total_parcels=int(totals["total_parcels"]),
        total_v2_proposals=int(totals["total_v2"]),
        pending_total=int(totals["pending_total"]),
        pending_parcel_reviews=int(totals["pending_parcels"]),
        pending_seam_reviews=int(totals["pending_seams"]),
        p0_critical_count=tiers.get("P0_CRITICAL", 0),
        p1_high_count=tiers.get("P1_HIGH", 0),
        p2_medium_count=tiers.get("P2_MEDIUM", 0),
        approved_count=int(totals["approved_cnt"]),
        rejected_count=int(totals["rejected_cnt"]),
        gcp_pinned_count=int(totals["gcp_pinned_cnt"]),
        unresolved_count=int(totals["unresolved_cnt"]),
        human_approved_geom_count=int(totals["human_approved_cnt"]),
        verified_survey_count=int(totals["verified_cnt"]),
        epistemic_notice=_EPISTEMIC_BANNER,
        villages=[VillageProgressItem(**dict(r)) for r in v_rows],
    )


def list_review_queue(
    db: Session,
    *,
    village_code: str | None = None,
    priority_tier: str | None = None,
    decision: str = "PENDING",
    has_v2_only: bool = False,
    gat_search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ReviewQueueResponse:
    """Return paginated, PII-free review queue items sorted by priority tier & score."""
    clauses = ["hr.decision = :decision", "hr.parcel_id IS NOT NULL"]
    params: dict[str, object] = {"decision": decision, "limit": limit, "offset": offset}

    if village_code:
        clauses.append("v.village_code = :vcode")
        params["vcode"] = village_code
    if priority_tier:
        clauses.append("(hr.reviewer_notes::jsonb->>'priority_tier') = :ptier")
        params["ptier"] = priority_tier
    if has_v2_only:
        clauses.append("EXISTS (SELECT 1 FROM parcel_geometry_versions v2 WHERE v2.parcel_id = hr.parcel_id AND v2.stage='CANDIDATE_ALIGNED' AND v2.version_no=2)")
    if gat_search:
        clauses.append("p.gat_no ILIKE :gat_q")
        params["gat_q"] = f"%{gat_search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        db.execute(
            text(
                f"SELECT COUNT(*) FROM human_reviews hr "
                f"JOIN parcels p ON p.parcel_id = hr.parcel_id "
                f"JOIN villages v ON v.village_id = p.village_id WHERE {where_sql}"
            ),
            params,
        ).scalar_one()
    )

    rows = db.execute(
        text(
            f"""
            SELECT hr.review_id, hr.parcel_id, hr.seam_id, v.village_code, v.village_name_en,
                   p.gat_no, hr.decision, hr.reviewed_at, hr.reviewer_notes,
                   COALESCE(vr.validation_status, 'NEEDS_REVIEW') AS validation_status,
                   EXISTS (
                       SELECT 1 FROM parcel_geometry_versions v2
                       WHERE v2.parcel_id = hr.parcel_id AND v2.stage='CANDIDATE_ALIGNED' AND v2.version_no=2
                   ) AS has_v2
            FROM human_reviews hr
            JOIN parcels p ON p.parcel_id = hr.parcel_id
            JOIN villages v ON v.village_id = p.village_id
            LEFT JOIN validation_results vr ON vr.val_id = hr.val_id
            WHERE {where_sql}
            ORDER BY
                CASE (hr.reviewer_notes::jsonb->>'priority_tier')
                    WHEN 'P0_CRITICAL' THEN 0
                    WHEN 'P1_HIGH' THEN 1
                    WHEN 'P2_MEDIUM' THEN 2
                    ELSE 3
                END ASC,
                COALESCE((hr.reviewer_notes::jsonb->>'priority_score')::float8, 0.0) DESC,
                v.village_code ASC,
                p.gat_no ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).mappings().all()

    items: list[ReviewQueueItem] = []
    for r in rows:
        notes = json.loads(r["reviewer_notes"]) if r["reviewer_notes"] else {}
        p57 = notes.get("phase5_7_reconciliation") or {}
        items.append(
            ReviewQueueItem(
                review_id=int(r["review_id"]),
                parcel_id=int(r["parcel_id"]),
                seam_id=int(r["seam_id"]) if r["seam_id"] is not None else None,
                village_code=str(r["village_code"]),
                village_name_en=str(r["village_name_en"]),
                gat_no=str(r["gat_no"]),
                decision=str(r["decision"]),
                priority_tier=str(notes.get("priority_tier", "P2_MEDIUM")),
                priority_score=float(notes.get("priority_score", 0.0)),
                validation_status=str(r["validation_status"]),
                has_v2_proposal=bool(r["has_v2"]),
                recommended_action=p57.get("recommended_action"),
                reason_codes=[str(x) for x in (notes.get("reason_codes") or [])],
                reviewed_at=r["reviewed_at"],
            )
        )
    return ReviewQueueResponse(total_matching=total, limit=limit, offset=offset, items=items)


def _row_to_ver_info(row: dict) -> VersionGeometryInfo:
    geom_utm = shapely.from_wkb(bytes(row["wkb_utm"]))
    clr = float(shapely.minimum_clearance(geom_utm)) if not geom_utm.is_empty else 0.0
    return VersionGeometryInfo(
        geom_version_id=int(row["geom_version_id"]),
        stage=str(row["stage"]),
        version_no=int(row["version_no"]),
        is_current=bool(row["is_current"]),
        area_sqm=round(float(row["area_sqm"]), 4),
        area_change_pct=round(float(row["area_change_pct"]), 4) if row["area_change_pct"] is not None else None,
        is_valid_geom=bool(row["is_valid_geom"]),
        utm_clearance_m=round(clr, 6),
        source_authority=str(row["source_authority"]),
        source_hash=str(row["source_hash"]),
        review_status=str(row["review_status"]),
        geojson=json.loads(row["gj_wgs84"]),
    )


def get_parcel_comparison_detail(db: Session, parcel_id: int) -> ParcelComparisonResponse:
    """Load PII-free 3-way RAW vs v1 vs v2 geometry comparison + neighbor context + audit trail."""
    p_row = db.execute(
        text(
            """
            SELECT p.parcel_id, p.gat_no, p.parcel_kind, v.village_id, v.village_code, v.village_name_en,
                   hr.review_id, hr.decision, hr.reviewer_notes,
                   COALESCE(vr.validation_status, 'UNVALIDATED') AS validation_status
            FROM parcels p
            JOIN villages v ON v.village_id = p.village_id
            LEFT JOIN human_reviews hr ON hr.parcel_id = p.parcel_id
            LEFT JOIN validation_results vr ON vr.parcel_id = p.parcel_id
            WHERE p.parcel_id = :pid AND p.is_active = TRUE
            ORDER BY hr.review_id DESC NULLS LAST, vr.val_id DESC NULLS LAST
            LIMIT 1
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().first()
    if p_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Parcel {parcel_id} not found")

    ver_rows = db.execute(
        text(
            """
            SELECT geom_version_id, stage, version_no, is_current, area_sqm::float8,
                   area_change_pct::float8, is_valid_geom, source_authority, source_hash,
                   review_status, ST_AsBinary(geom_utm, 'NDR') AS wkb_utm,
                   ST_AsGeoJSON(geom_wgs84) AS gj_wgs84
            FROM parcel_geometry_versions
            WHERE parcel_id = :pid
              AND stage IN ('RAW_BHUNAKSHA', 'CANDIDATE_ALIGNED', 'HUMAN_APPROVED')
            ORDER BY stage ASC, version_no ASC
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().all()

    raw_v = cand_v1 = cand_v2 = human_app = None
    for vr in ver_rows:
        info = _row_to_ver_info(vr)
        if info.stage == "RAW_BHUNAKSHA" and info.version_no == 1:
            raw_v = info
        elif info.stage == "CANDIDATE_ALIGNED" and info.version_no == 1:
            cand_v1 = info
        elif info.stage == "CANDIDATE_ALIGNED" and info.version_no == 2:
            cand_v2 = info
        elif info.stage == "HUMAN_APPROVED" and info.is_current:
            human_app = info

    if raw_v is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"RAW_BHUNAKSHA missing for parcel {parcel_id}")

    # Load immediate neighbor polygons (WGS84 GeoJSON) within 25m of RAW geometry
    nbr_rows = db.execute(
        text(
            """
            SELECT p2.parcel_id, p2.gat_no, ST_AsGeoJSON(pgv2.geom_wgs84) AS gj
            FROM parcels p2
            JOIN parcel_geometry_versions pgv2 ON pgv2.parcel_id = p2.parcel_id
             AND pgv2.stage = 'CANDIDATE_ALIGNED' AND pgv2.version_no = 1
            WHERE p2.village_id = :vid AND p2.parcel_id <> :pid AND p2.parcel_kind = 'SQLITE_GAT'
              AND ST_DWithin(pgv2.geom_utm, (SELECT geom_utm FROM parcel_geometry_versions WHERE geom_version_id = :rv), 25.0)
            LIMIT 24
            """
        ),
        {"vid": int(p_row["village_id"]), "pid": int(parcel_id), "rv": raw_v.geom_version_id},
    ).mappings().all()
    neighbors_gj = [
        {"type": "Feature", "geometry": json.loads(n["gj"]), "properties": {"parcel_id": int(n["parcel_id"]), "gat_no": str(n["gat_no"])}}
        for n in nbr_rows
    ]

    seam_rows = db.execute(
        text(
            """
            SELECT vs.seam_id, va.village_name_en AS va, vb.village_name_en AS vb,
                   vs.reconciliation_status, COALESCE(vs.overlap_ha, 0)::float8 AS overlap_ha
            FROM village_seams vs
            JOIN villages va ON va.village_id = vs.village_a_id
            JOIN villages vb ON vb.village_id = vs.village_b_id
            WHERE (vs.village_a_id = :vid OR vs.village_b_id = :vid) AND vs.shared_geom_utm IS NOT NULL
            ORDER BY vs.seam_id ASC LIMIT 10
            """
        ),
        {"vid": int(p_row["village_id"])},
    ).mappings().all()

    notes = json.loads(p_row["reviewer_notes"]) if p_row["reviewer_notes"] else {}
    audit_rows = []
    if p_row["review_id"] is not None:
        a_rows = db.execute(
            text(
                "SELECT audit_id, action, before_hash, after_hash, metadata_json, created_at "
                "FROM audit_logs WHERE entity_type='HUMAN_REVIEW' AND entity_id=:eid ORDER BY audit_id DESC LIMIT 20"
            ),
            {"eid": str(p_row["review_id"])},
        ).mappings().all()
        audit_rows = [{**dict(a), "created_at": a["created_at"].isoformat()} for a in a_rows]

    return ParcelComparisonResponse(
        parcel_id=int(parcel_id),
        review_id=int(p_row["review_id"]) if p_row["review_id"] is not None else None,
        review_decision=str(p_row["decision"]) if p_row["decision"] is not None else None,
        village_code=str(p_row["village_code"]),
        village_name_en=str(p_row["village_name_en"]),
        gat_no=str(p_row["gat_no"]),
        parcel_kind=str(p_row["parcel_kind"]),
        validation_status=str(p_row["validation_status"]),
        positional_accuracy_claim=str(notes.get("positional_accuracy_claim", "UNVERIFIED_NO_GCP")),
        priority_tier=str(notes.get("priority_tier", "NONE")),
        priority_score=float(notes.get("priority_score", 0.0)),
        reason_codes=[str(x) for x in (notes.get("reason_codes") or [])],
        explanation=str(notes.get("explanation", "")),
        raw_version=raw_v,
        candidate_v1=cand_v1,
        candidate_v2=cand_v2,
        human_approved=human_app,
        neighbors_geojson=neighbors_gj,
        seam_diagnostics=[dict(s) for s in seam_rows],
        evidence_summary={
            "cand_evidence_dist_m": notes.get("cand_evidence_dist_m"),
            "visual_ref_error_m": notes.get("visual_ref_error_m"),
            "phase5_7_reconciliation": notes.get("phase5_7_reconciliation"),
        },
        audit_history=audit_rows,
    )


def execute_review_action(
    db: Session,
    *,
    review_id: int,
    req: ReviewActionRequest,
    reviewer: AuthenticatedReviewer,
) -> ReviewActionResponse:
    """Execute a role-authorized, duplicate-safe human review transition with AuditLog."""
    if req.action in ("APPROVE", "PIN_GCP") and reviewer.role not in APPROVAL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role {reviewer.role!r} cannot execute {req.action}; requires gis_engineer/qa_approver/admin",
        )
    if reviewer.role not in TRIAGE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role {reviewer.role!r} is read-only",
        )

    hr = db.get(HumanReview, int(review_id))
    if hr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Review {review_id} not found")

    if req.action in ("APPROVE", "REJECT", "PIN_GCP") and hr.decision != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate transition blocked: review {review_id} already has decision={hr.decision!r}",
        )

    now_utc = datetime.now(timezone.utc)
    prior_decision = str(hr.decision)
    try:
        note_obj = json.loads(hr.reviewer_notes) if hr.reviewer_notes else {}
    except Exception:
        note_obj = {"prior_notes": hr.reviewer_notes}

    promoted_vid: int | None = None
    audit_action = f"PHASE_5_8_{req.action}"

    if req.action == "REQUEST_INVESTIGATION":
        note_obj["investigation_request"] = {
            "requested_by": reviewer.username,
            "role": reviewer.role,
            "reason": req.reason,
            "requested_at_utc": now_utc.isoformat(),
        }
        hr.assigned_to = reviewer.user_id
        hr.reviewer_notes = json.dumps(note_obj, ensure_ascii=False)
        new_decision = prior_decision
    elif req.action == "REJECT":
        note_obj["decision_record"] = {
            "action": "REJECT",
            "reviewer_user_id": reviewer.user_id,
            "reviewer_username": reviewer.username,
            "role": reviewer.role,
            "reason": req.reason,
            "decided_at_utc": now_utc.isoformat(),
        }
        hr.decision = "REJECTED"
        hr.assigned_to = reviewer.user_id
        hr.reviewed_at = now_utc
        hr.reviewer_notes = json.dumps(note_obj, ensure_ascii=False)
        new_decision = "REJECTED"
    elif req.action == "PIN_GCP":
        if hr.parcel_id is None or req.gcp_target_lon is None or req.gcp_target_lat is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="PIN_GCP requires parcel review and lon/lat coordinates")
        p_info = db.execute(
            text(
                "SELECT p.village_id, ST_X(ST_Centroid(pgv.geom_utm)) AS ox, ST_Y(ST_Centroid(pgv.geom_utm)) AS oy "
                "FROM parcels p JOIN parcel_geometry_versions pgv ON pgv.parcel_id = p.parcel_id AND pgv.stage='RAW_BHUNAKSHA' "
                "WHERE p.parcel_id = :pid LIMIT 1"
            ),
            {"pid": hr.parcel_id},
        ).mappings().first()
        tx, ty = _TO_UTM.transform(req.gcp_target_lon, req.gcp_target_lat)
        from geoalchemy2.elements import WKTElement

        gcp = GroundControlPoint(
            village_id=int(p_info["village_id"]),
            orig_pt_utm=WKTElement(f"POINT({p_info['ox']} {p_info['oy']})", srid=32643),
            target_pt_utm=WKTElement(f"POINT({tx} {ty})", srid=32643),
            source=req.gcp_source,
            horizontal_accuracy_m=3.0,
            confidence=0.70,
            split_role="VALIDATE",
            constraint_tier="SOFT",
            collected_by=reviewer.user_id,
            verified_at=now_utc,
        )
        db.add(gcp)
        db.flush()
        note_obj["decision_record"] = {
            "action": "PIN_GCP",
            "gcp_id": int(gcp.gcp_id),
            "gcp_source": req.gcp_source,
            "reviewer_username": reviewer.username,
            "reason": req.reason,
            "decided_at_utc": now_utc.isoformat(),
        }
        hr.decision = "GCP_PINNED"
        hr.assigned_to = reviewer.user_id
        hr.reviewed_at = now_utc
        hr.reviewer_notes = json.dumps(note_obj, ensure_ascii=False)
        new_decision = "GCP_PINNED"
    else:  # APPROVE
        if hr.parcel_id is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Seam reviews cannot be promoted to parcel HUMAN_APPROVED")
        ver_to_promote = int(req.selected_version_no or 2)
        cand = db.execute(
            text(
                "SELECT * FROM parcel_geometry_versions "
                "WHERE parcel_id = :pid AND stage = 'CANDIDATE_ALIGNED' AND version_no = :vno LIMIT 1"
            ),
            {"pid": hr.parcel_id, "vno": ver_to_promote},
        ).mappings().first()
        if cand is None and req.selected_version_no is None:
            ver_to_promote = 1
            cand = db.execute(
                text(
                    "SELECT * FROM parcel_geometry_versions "
                    "WHERE parcel_id = :pid AND stage = 'CANDIDATE_ALIGNED' AND version_no = 1 LIMIT 1"
                ),
                {"pid": hr.parcel_id},
            ).mappings().first()
        if cand is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"CANDIDATE_ALIGNED version_no={ver_to_promote} not found")

        note_obj["decision_record"] = {
            "action": "APPROVE",
            "selected_version_no": ver_to_promote,
            "source_cand_geom_version_id": int(cand["geom_version_id"]),
            "reviewer_user_id": reviewer.user_id,
            "reviewer_username": reviewer.username,
            "role": reviewer.role,
            "reason": req.reason,
            "decided_at_utc": now_utc.isoformat(),
        }
        hr.decision = "APPROVED"
        hr.assigned_to = reviewer.user_id
        hr.reviewed_at = now_utc
        hr.reviewer_notes = json.dumps(note_obj, ensure_ascii=False)
        db.flush()

        row_obj = db.get(ParcelGeometryVersion, int(cand["geom_version_id"]))
        gw = to_shape(row_obj.geom_wgs84)
        gu = to_shape(row_obj.geom_utm)
        if gw.geom_type == "Polygon":
            gw = MultiPolygon([gw])
        if gu.geom_type == "Polygon":
            gu = MultiPolygon([gu])

        promoted = create_geometry_version(
            db,
            parcel_id=int(hr.parcel_id),
            stage="HUMAN_APPROVED",
            geom_wgs84=gw,
            geom_utm=gu,
            source_dataset=str(row_obj.source_dataset),
            source_feature_id=row_obj.source_feature_id,
            source_crs_original=str(row_obj.source_crs_original),
            target_utm_epsg=int(row_obj.target_utm_epsg),
            area_sqm=float(row_obj.area_sqm),
            source_authority="MANUAL_BENCHMARK",
            source_hash=hashlib.sha256(f"APPROVED:{row_obj.source_hash}:{hr.review_id}".encode()).hexdigest(),
            algorithm_version="v6_phase5_8_human_approval",
            model_version=f"cand_v{ver_to_promote}",
            area_change_pct=float(row_obj.area_change_pct) if row_obj.area_change_pct is not None else None,
            is_valid_geom=bool(row_obj.is_valid_geom),
            validation_status="VISUALLY_ALIGNED",
            approved_review_id=int(hr.review_id),
            metadata_json={
                "promoted_from_geom_version_id": int(row_obj.geom_version_id),
                "selected_candidate_version_no": ver_to_promote,
                "approved_by": reviewer.username,
                "reason": req.reason,
                "epistemic_notice": _EPISTEMIC_BANNER,
            },
            idempotent_same_hash=False,
        )
        promoted_vid = int(promoted.geom_version_id)
        new_decision = "APPROVED"

    audit = AuditLog(
        user_id=reviewer.user_id,
        action=audit_action,
        entity_type="HUMAN_REVIEW",
        entity_id=str(hr.review_id),
        before_hash=prior_decision,
        after_hash=new_decision,
        metadata_json={
            "parcel_id": hr.parcel_id,
            "promoted_geom_version_id": promoted_vid,
            "selected_version_no": req.selected_version_no,
            "reason": req.reason,
        },
    )
    db.add(audit)
    db.flush()

    return ReviewActionResponse(
        review_id=int(hr.review_id),
        parcel_id=int(hr.parcel_id) if hr.parcel_id is not None else None,
        action=req.action,
        new_decision=new_decision,
        promoted_geom_version_id=promoted_vid,
        audit_log_id=int(audit.audit_id),
        reviewer_username=reviewer.username,
        reviewer_role=reviewer.role,
        reviewed_at_utc=now_utc,
        epistemic_notice=_EPISTEMIC_BANNER,
    )


def rollback_human_approval(
    db: Session,
    *,
    review_id: int,
    reason: str,
    reviewer: AuthenticatedReviewer,
) -> ReviewActionResponse:
    """Traceably roll back an APPROVED review, demoting HUMAN_APPROVED & restoring RAW_BHUNAKSHA as current."""
    if reviewer.role not in APPROVAL_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Requires gis_engineer/qa_approver/admin")

    hr = db.get(HumanReview, int(review_id))
    if hr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Review {review_id} not found")
    if hr.decision != "APPROVED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Cannot rollback review with decision={hr.decision!r}")

    now_utc = datetime.now(timezone.utc)
    if hr.parcel_id is not None:
        db.execute(
            text(
                "UPDATE parcel_geometry_versions SET is_current = FALSE, review_status = 'REJECTED' "
                "WHERE parcel_id = :pid AND stage = 'HUMAN_APPROVED' AND is_current = TRUE"
            ),
            {"pid": hr.parcel_id},
        )
        db.execute(
            text(
                "UPDATE parcel_geometry_versions SET is_current = TRUE "
                "WHERE parcel_id = :pid AND stage = 'RAW_BHUNAKSHA' AND version_no = 1"
            ),
            {"pid": hr.parcel_id},
        )

    note_obj = json.loads(hr.reviewer_notes) if hr.reviewer_notes else {}
    note_obj["rollback_record"] = {
        "rolled_back_by": reviewer.username,
        "role": reviewer.role,
        "reason": reason,
        "rolled_back_at_utc": now_utc.isoformat(),
    }
    hr.decision = "PENDING"
    hr.reviewed_at = now_utc
    hr.reviewer_notes = json.dumps(note_obj, ensure_ascii=False)
    db.flush()

    audit = AuditLog(
        user_id=reviewer.user_id,
        action="PHASE_5_8_ROLLBACK_APPROVAL",
        entity_type="HUMAN_REVIEW",
        entity_id=str(hr.review_id),
        before_hash="APPROVED",
        after_hash="PENDING",
        metadata_json={"parcel_id": hr.parcel_id, "reason": reason},
    )
    db.add(audit)
    db.flush()

    return ReviewActionResponse(
        review_id=int(hr.review_id),
        parcel_id=int(hr.parcel_id) if hr.parcel_id is not None else None,
        action="ROLLBACK",
        new_decision="PENDING",
        promoted_geom_version_id=None,
        audit_log_id=int(audit.audit_id),
        reviewer_username=reviewer.username,
        reviewer_role=reviewer.role,
        reviewed_at_utc=now_utc,
        epistemic_notice=_EPISTEMIC_BANNER,
    )
