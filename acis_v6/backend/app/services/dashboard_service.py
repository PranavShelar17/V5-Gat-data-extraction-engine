"""Read-Only Executive Dashboard Aggregation Service (ACIS V6 Subphase 6.2).

Guarantees:
- Queries live PostgreSQL tables only; never fabricates accuracy percentages.
- Distinguishes live DB values (`data_source="LIVE_POSTGRESQL"`) from the Phase 5.9 accepted baseline.
- Strictly excludes `parcel_owners` PII.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.dashboard import (
    ExecutiveDashboardSummaryResponse,
    ExecutiveVillageRow,
    GeoFilterOption,
)

_EPISTEMIC_NOTICE = (
    "Live database metrics reflect current geometry lifecycle counts. "
    "Visual/evidence alignments and BENCHMARK_KMZ pins are NOT independent survey verification; "
    "VERIFIED status requires RTK_GNSS or SURVEY_RECORD checkpoints."
)

_PHASE_5_9_BASELINE: dict[str, int | str] = {
    "label": "Phase 5.9 Accepted Baseline (Static Reference)",
    "villages": 117,
    "raw_bhunaksha": 51922,
    "candidate_v1": 51922,
    "candidate_v2": 531,
    "pending_reviews": 6829,
    "human_approved": 0,
    "verified_parcels": 0,
}


def get_executive_dashboard_summary(
    db: Session,
    *,
    district_id: int | None = None,
    taluka_id: int | None = None,
    village_id: int | None = None,
    status_filter: str | None = None,
    gat_search: str | None = None,
) -> ExecutiveDashboardSummaryResponse:
    """Compute live KPIs and per-village rows with optional read-only filters (zero PII)."""
    params: dict[str, object] = {}
    where_clauses: list[str] = ["1=1"]
    if district_id is not None:
        where_clauses.append("t.district_id = :district_id")
        params["district_id"] = int(district_id)
    if taluka_id is not None:
        where_clauses.append("v.taluka_id = :taluka_id")
        params["taluka_id"] = int(taluka_id)
    if village_id is not None:
        where_clauses.append("v.village_id = :village_id")
        params["village_id"] = int(village_id)

    village_where = " AND ".join(where_clauses)

    parcel_extra = ""
    if gat_search:
        parcel_extra = " AND p.gat_no ILIKE :gat_like"
        params["gat_like"] = f"%{gat_search.strip()}%"

    totals = db.execute(
        text(
            f"""
            WITH target_v AS (
                SELECT v.village_id
                FROM villages v
                JOIN talukas t ON t.taluka_id = v.taluka_id
                WHERE {village_where}
            ),
            target_p AS (
                SELECT p.parcel_id, p.village_id, p.parcel_kind
                FROM parcels p
                JOIN target_v tv ON tv.village_id = p.village_id
                WHERE p.is_active = TRUE {parcel_extra}
            )
            SELECT
                (SELECT COUNT(*) FROM target_v) AS total_villages,
                (SELECT COUNT(*) FROM target_p) AS total_parcels_all,
                (SELECT COUNT(*) FROM parcel_geometry_versions g JOIN target_p tp ON tp.parcel_id = g.parcel_id WHERE g.stage = 'RAW_BHUNAKSHA') AS raw_cnt,
                (SELECT COUNT(*) FROM parcel_geometry_versions g JOIN target_p tp ON tp.parcel_id = g.parcel_id WHERE g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 1) AS v1_cnt,
                (SELECT COUNT(*) FROM parcel_geometry_versions g JOIN target_p tp ON tp.parcel_id = g.parcel_id WHERE g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 2) AS v2_cnt,
                (SELECT COUNT(*) FROM parcel_geometry_versions g JOIN target_p tp ON tp.parcel_id = g.parcel_id WHERE g.stage = 'HUMAN_APPROVED' AND g.is_current = TRUE) AS approved_cnt,
                (SELECT COUNT(*) FROM validation_results vr JOIN target_p tp ON tp.parcel_id = vr.parcel_id WHERE vr.validation_status = 'VERIFIED') AS verified_cnt,
                (SELECT COUNT(*) FROM human_reviews hr LEFT JOIN target_p tp ON tp.parcel_id = hr.parcel_id LEFT JOIN village_seams vs ON vs.seam_id = hr.seam_id WHERE hr.decision = 'PENDING' AND (tp.parcel_id IS NOT NULL OR vs.village_a_id IN (SELECT village_id FROM target_v) OR vs.village_b_id IN (SELECT village_id FROM target_v))) AS pending_reviews,
                (SELECT COUNT(*) FROM human_reviews hr JOIN target_p tp ON tp.parcel_id = hr.parcel_id WHERE hr.decision = 'PENDING') AS pending_parcel_reviews,
                (SELECT COUNT(*) FROM human_reviews hr JOIN village_seams vs ON vs.seam_id = hr.seam_id WHERE hr.decision = 'PENDING' AND (vs.village_a_id IN (SELECT village_id FROM target_v) OR vs.village_b_id IN (SELECT village_id FROM target_v))) AS pending_seam_reviews,
                (SELECT COUNT(*) FROM village_seams vs WHERE vs.reconciliation_status = 'CONFLICT_FLAGGED' AND (vs.village_a_id IN (SELECT village_id FROM target_v) OR vs.village_b_id IN (SELECT village_id FROM target_v))) AS seam_conflicts,
                (SELECT COUNT(*) FROM ground_control_points gcp JOIN target_v tv ON tv.village_id = gcp.village_id WHERE gcp.source IN ('RTK_GNSS', 'SURVEY_RECORD')) AS rtk_gcp_cnt,
                (SELECT COUNT(*) FROM ground_control_points gcp JOIN target_v tv ON tv.village_id = gcp.village_id WHERE gcp.source NOT IN ('RTK_GNSS', 'SURVEY_RECORD')) AS visual_gcp_cnt
            """
        ),
        params,
    ).mappings().one()

    tier_rows = db.execute(
        text(
            f"""
            WITH target_v AS (
                SELECT v.village_id FROM villages v JOIN talukas t ON t.taluka_id = v.taluka_id WHERE {village_where}
            )
            SELECT COALESCE(NULLIF(hr.reviewer_notes, '')::jsonb->>'priority_tier', 'UNKNOWN') AS tier, COUNT(*) AS cnt
            FROM human_reviews hr
            LEFT JOIN parcels p ON p.parcel_id = hr.parcel_id
            LEFT JOIN village_seams vs ON vs.seam_id = hr.seam_id
            WHERE hr.decision = 'PENDING'
              AND (
                (p.village_id IN (SELECT village_id FROM target_v) {"AND p.gat_no ILIKE :gat_like" if gat_search else ""})
                OR vs.village_a_id IN (SELECT village_id FROM target_v)
                OR vs.village_b_id IN (SELECT village_id FROM target_v)
              )
            GROUP BY 1
            """
        ),
        params,
    ).all()
    tiers = {str(t): int(c) for t, c in tier_rows}

    v_sql = f"""
        SELECT
            v.village_id,
            v.village_code,
            v.village_name_en,
            v.taluka_id,
            v.processing_status,
            COUNT(DISTINCT g_raw.parcel_id) AS raw_parcels,
            COUNT(DISTINCT g_v1.parcel_id) AS candidate_v1,
            COUNT(DISTINCT g_v2.parcel_id) AS candidate_v2,
            COUNT(DISTINCT g_app.parcel_id) AS human_approved,
            COUNT(DISTINCT vr_ver.parcel_id) AS verified_parcels,
            COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'PENDING') AS pending_reviews,
            (SELECT COUNT(*) FROM village_seams vs WHERE vs.reconciliation_status = 'CONFLICT_FLAGGED' AND (vs.village_a_id = v.village_id OR vs.village_b_id = v.village_id)) AS seam_conflicts
        FROM villages v
        JOIN talukas t ON t.taluka_id = v.taluka_id
        LEFT JOIN parcels p ON p.village_id = v.village_id AND p.is_active = TRUE {parcel_extra}
        LEFT JOIN parcel_geometry_versions g_raw ON g_raw.parcel_id = p.parcel_id AND g_raw.stage = 'RAW_BHUNAKSHA'
        LEFT JOIN parcel_geometry_versions g_v1 ON g_v1.parcel_id = p.parcel_id AND g_v1.stage = 'CANDIDATE_ALIGNED' AND g_v1.version_no = 1
        LEFT JOIN parcel_geometry_versions g_v2 ON g_v2.parcel_id = p.parcel_id AND g_v2.stage = 'CANDIDATE_ALIGNED' AND g_v2.version_no = 2
        LEFT JOIN parcel_geometry_versions g_app ON g_app.parcel_id = p.parcel_id AND g_app.stage = 'HUMAN_APPROVED' AND g_app.is_current = TRUE
        LEFT JOIN validation_results vr_ver ON vr_ver.parcel_id = p.parcel_id AND vr_ver.validation_status = 'VERIFIED'
        LEFT JOIN human_reviews hr ON hr.parcel_id = p.parcel_id
        WHERE {village_where}
        GROUP BY v.village_id, v.village_code, v.village_name_en, v.taluka_id, v.processing_status
        ORDER BY v.village_name_en ASC
    """
    v_rows = db.execute(text(v_sql), params).mappings().all()

    villages_out: list[ExecutiveVillageRow] = []
    for r in v_rows:
        row_obj = ExecutiveVillageRow(
            village_id=int(r["village_id"]),
            village_code=str(r["village_code"]),
            village_name_en=str(r["village_name_en"]),
            taluka_id=int(r["taluka_id"]),
            processing_status=str(r["processing_status"]),
            raw_parcels=int(r["raw_parcels"]),
            candidate_v1=int(r["candidate_v1"]),
            candidate_v2=int(r["candidate_v2"]),
            human_approved=int(r["human_approved"]),
            verified_parcels=int(r["verified_parcels"]),
            pending_reviews=int(r["pending_reviews"]),
            seam_conflicts=int(r["seam_conflicts"]),
        )
        if status_filter == "HAS_PENDING" and row_obj.pending_reviews == 0:
            continue
        if status_filter == "HAS_V2" and row_obj.candidate_v2 == 0:
            continue
        if status_filter == "HAS_SEAM_CONFLICT" and row_obj.seam_conflicts == 0:
            continue
        villages_out.append(row_obj)

    districts = [
        GeoFilterOption(id=int(r["district_id"]), code=str(r["district_code"]), name=str(r["district_name"]))
        for r in db.execute(text("SELECT district_id, district_code, district_name FROM districts ORDER BY district_name")).mappings().all()
    ]
    talukas = [
        GeoFilterOption(
            id=int(r["taluka_id"]),
            code=str(r["taluka_code"]),
            name=str(r["taluka_name"]),
            parent_id=int(r["district_id"]),
        )
        for r in db.execute(text("SELECT taluka_id, taluka_code, taluka_name, district_id FROM talukas ORDER BY taluka_name")).mappings().all()
    ]
    villages_filter = [
        GeoFilterOption(
            id=int(r["village_id"]),
            code=str(r["village_code"]),
            name=str(r["village_name_en"]),
            parent_id=int(r["taluka_id"]),
        )
        for r in db.execute(text("SELECT village_id, village_code, village_name_en, taluka_id FROM villages ORDER BY village_name_en")).mappings().all()
    ]

    rtk_cnt = int(totals["rtk_gcp_cnt"])
    epistemic_status = "UNVERIFIED_NO_GCP" if rtk_cnt == 0 else "SURVEY_CHECKPOINTS_AVAILABLE"

    return ExecutiveDashboardSummaryResponse(
        data_source="LIVE_POSTGRESQL",
        queried_at=datetime.now(timezone.utc),
        epistemic_status=epistemic_status,
        epistemic_notice=_EPISTEMIC_NOTICE,
        reference_baseline=_PHASE_5_9_BASELINE,
        total_villages=int(totals["total_villages"]),
        total_parcels_all=int(totals["total_parcels_all"]),
        raw_parcel_count=int(totals["raw_cnt"]),
        candidate_v1_count=int(totals["v1_cnt"]),
        candidate_v2_count=int(totals["v2_cnt"]),
        human_approved_count=int(totals["approved_cnt"]),
        verified_parcel_count=int(totals["verified_cnt"]),
        pending_reviews=int(totals["pending_reviews"]),
        pending_parcel_reviews=int(totals["pending_parcel_reviews"]),
        pending_seam_reviews=int(totals["pending_seam_reviews"]),
        p0_critical_count=tiers.get("P0_CRITICAL", 0),
        p1_high_count=tiers.get("P1_HIGH", 0),
        p2_medium_count=tiers.get("P2_MEDIUM", 0),
        seam_conflicts_count=int(totals["seam_conflicts"]),
        rtk_survey_gcp_count=rtk_cnt,
        visual_gcp_count=int(totals["visual_gcp_cnt"]),
        districts=districts,
        talukas=talukas,
        villages_filter=villages_filter,
        villages=villages_out,
    )
