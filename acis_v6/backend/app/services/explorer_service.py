"""Read-Only Geography & Parcel Explorer Service (ACIS V6 Subphase 6.4, Zero PII)."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.explorer import (
    DistrictOut,
    GeographyTreeResponse,
    ParcelAdjacencyOut,
    ParcelDetailResponse,
    ParcelQualityIssueOut,
    ParcelSearchItem,
    ParcelSearchResponse,
    ParcelTopologyIssueOut,
    ParcelVersionOut,
    QualityCategoryCount,
    TalukaOut,
    VillageDetailResponse,
    VillageSummaryItem,
)

_EPISTEMIC_PARCEL_NOTE = (
    "Candidate geometries (v1/v2) are visual/evidence alignments and are NOT legally authoritative or "
    "survey-verified. HUMAN_APPROVED requires authorized sign-off; VERIFIED requires RTK_GNSS/SURVEY_RECORD."
)
_RECORDED_AREA_NOTE = (
    "Raw source attribute from BhuNaksha/SQLite; do not assume equality with polygon geometry area_sqm."
)


def get_geography_tree(
    db: Session,
    *,
    district_id: int | None = None,
    taluka_id: int | None = None,
    village_search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> GeographyTreeResponse:
    """Return hierarchical Districts, Talukas, and paginated Village summaries."""
    districts = [
        DistrictOut(
            district_id=int(r["district_id"]),
            district_code=str(r["district_code"]),
            district_name=str(r["district_name"]),
            state_name=str(r["state_name"]),
        )
        for r in db.execute(
            text(
                """
                SELECT d.district_id, d.district_code, d.district_name, s.state_name
                FROM districts d
                JOIN states s ON s.state_id = d.state_id
                ORDER BY d.district_name ASC
                """
            )
        ).mappings().all()
    ]

    t_params: dict[str, object] = {}
    t_where = ""
    if district_id is not None:
        t_where = "WHERE t.district_id = :district_id"
        t_params["district_id"] = int(district_id)

    talukas = [
        TalukaOut(
            taluka_id=int(r["taluka_id"]),
            district_id=int(r["district_id"]),
            taluka_code=str(r["taluka_code"]),
            taluka_name=str(r["taluka_name"]),
            category=str(r["category"]),
        )
        for r in db.execute(
            text(
                f"""
                SELECT t.taluka_id, t.district_id, t.taluka_code, t.taluka_name, t.category
                FROM talukas t
                {t_where}
                ORDER BY t.taluka_name ASC
                """
            ),
            t_params,
        ).mappings().all()
    ]

    v_clauses = ["1=1"]
    v_params: dict[str, object] = {"limit": int(limit), "offset": int(offset)}
    if district_id is not None:
        v_clauses.append("t.district_id = :district_id")
        v_params["district_id"] = int(district_id)
    if taluka_id is not None:
        v_clauses.append("v.taluka_id = :taluka_id")
        v_params["taluka_id"] = int(taluka_id)
    if village_search:
        v_clauses.append("(v.village_name_en ILIKE :vsearch OR v.village_code ILIKE :vsearch)")
        v_params["vsearch"] = f"%{village_search.strip()}%"

    v_where = " AND ".join(v_clauses)
    total_v = int(
        db.execute(
            text(f"SELECT COUNT(1) FROM villages v JOIN talukas t ON t.taluka_id = v.taluka_id WHERE {v_where}"),
            v_params,
        ).scalar_one()
    )

    rows = db.execute(
        text(
            f"""
            SELECT
                v.village_id, v.village_code, v.village_name_en, v.village_name_mr,
                v.taluka_id, t.taluka_name, d.district_id, d.district_name, v.processing_status,
                ST_XMin(v.bbox_geom) AS min_lon, ST_YMin(v.bbox_geom) AS min_lat,
                ST_XMax(v.bbox_geom) AS max_lon, ST_YMax(v.bbox_geom) AS max_lat,
                COUNT(DISTINCT g_raw.parcel_id) AS raw_parcels,
                COUNT(DISTINCT g_v1.parcel_id) AS candidate_v1,
                COUNT(DISTINCT g_v2.parcel_id) AS candidate_v2,
                COUNT(DISTINCT g_app.parcel_id) AS human_approved,
                COUNT(DISTINCT vr_ver.parcel_id) AS verified_parcels,
                COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'PENDING') AS pending_reviews
            FROM villages v
            JOIN talukas t ON t.taluka_id = v.taluka_id
            JOIN districts d ON d.district_id = t.district_id
            LEFT JOIN parcels p ON p.village_id = v.village_id AND p.is_active = TRUE
            LEFT JOIN parcel_geometry_versions g_raw ON g_raw.parcel_id = p.parcel_id AND g_raw.stage = 'RAW_BHUNAKSHA'
            LEFT JOIN parcel_geometry_versions g_v1 ON g_v1.parcel_id = p.parcel_id AND g_v1.stage = 'CANDIDATE_ALIGNED' AND g_v1.version_no = 1
            LEFT JOIN parcel_geometry_versions g_v2 ON g_v2.parcel_id = p.parcel_id AND g_v2.stage = 'CANDIDATE_ALIGNED' AND g_v2.version_no = 2
            LEFT JOIN parcel_geometry_versions g_app ON g_app.parcel_id = p.parcel_id AND g_app.stage = 'HUMAN_APPROVED' AND g_app.is_current = TRUE
            LEFT JOIN validation_results vr_ver ON vr_ver.parcel_id = p.parcel_id AND vr_ver.validation_status = 'VERIFIED'
            LEFT JOIN human_reviews hr ON hr.parcel_id = p.parcel_id
            WHERE {v_where}
            GROUP BY v.village_id, v.village_code, v.village_name_en, v.village_name_mr,
                     v.taluka_id, t.taluka_name, d.district_id, d.district_name, v.processing_status, v.bbox_geom
            ORDER BY v.village_name_en ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        v_params,
    ).mappings().all()

    villages = [
        VillageSummaryItem(
            village_id=int(r["village_id"]),
            village_code=str(r["village_code"]),
            village_name_en=str(r["village_name_en"]),
            village_name_mr=r["village_name_mr"],
            taluka_id=int(r["taluka_id"]),
            taluka_name=str(r["taluka_name"]),
            district_id=int(r["district_id"]),
            district_name=str(r["district_name"]),
            processing_status=str(r["processing_status"]),
            raw_parcels=int(r["raw_parcels"]),
            candidate_v1=int(r["candidate_v1"]),
            candidate_v2=int(r["candidate_v2"]),
            human_approved=int(r["human_approved"]),
            verified_parcels=int(r["verified_parcels"]),
            pending_reviews=int(r["pending_reviews"]),
            bbox=(
                [float(r["min_lon"]), float(r["min_lat"]), float(r["max_lon"]), float(r["max_lat"])]
                if r["min_lon"] is not None
                else None
            ),
        )
        for r in rows
    ]

    return GeographyTreeResponse(
        districts=districts,
        talukas=talukas,
        total_matching_villages=total_v,
        limit=limit,
        offset=offset,
        villages=villages,
    )


def get_village_detail(db: Session, village_id: int) -> VillageDetailResponse:
    """Return comprehensive live statistics & quality breakdown for a single village."""
    row = db.execute(
        text(
            """
            SELECT
                v.village_id, v.village_code, v.village_name_en, v.village_name_mr,
                v.taluka_id, t.taluka_name, d.district_id, d.district_name,
                v.processing_status, v.utm_epsg,
                ST_XMin(v.bbox_geom) AS min_lon, ST_YMin(v.bbox_geom) AS min_lat,
                ST_XMax(v.bbox_geom) AS max_lon, ST_YMax(v.bbox_geom) AS max_lat,
                COUNT(DISTINCT g_raw.parcel_id) AS raw_parcels,
                COUNT(DISTINCT g_v1.parcel_id) AS candidate_v1,
                COUNT(DISTINCT g_v2.parcel_id) AS candidate_v2,
                COUNT(DISTINCT g_app.parcel_id) AS human_approved,
                COUNT(DISTINCT vr_ver.parcel_id) AS verified_parcels,
                COUNT(DISTINCT hr.review_id) FILTER (WHERE hr.decision = 'PENDING') AS pending_reviews,
                (SELECT COUNT(1) FROM village_seams vs WHERE vs.reconciliation_status = 'CONFLICT_FLAGGED' AND (vs.village_a_id = v.village_id OR vs.village_b_id = v.village_id)) AS seam_conflicts,
                (SELECT COUNT(1) FROM ground_control_points gcp WHERE gcp.village_id = v.village_id AND gcp.source IN ('RTK_GNSS', 'SURVEY_RECORD')) AS rtk_cnt
            FROM villages v
            JOIN talukas t ON t.taluka_id = v.taluka_id
            JOIN districts d ON d.district_id = t.district_id
            LEFT JOIN parcels p ON p.village_id = v.village_id AND p.is_active = TRUE
            LEFT JOIN parcel_geometry_versions g_raw ON g_raw.parcel_id = p.parcel_id AND g_raw.stage = 'RAW_BHUNAKSHA'
            LEFT JOIN parcel_geometry_versions g_v1 ON g_v1.parcel_id = p.parcel_id AND g_v1.stage = 'CANDIDATE_ALIGNED' AND g_v1.version_no = 1
            LEFT JOIN parcel_geometry_versions g_v2 ON g_v2.parcel_id = p.parcel_id AND g_v2.stage = 'CANDIDATE_ALIGNED' AND g_v2.version_no = 2
            LEFT JOIN parcel_geometry_versions g_app ON g_app.parcel_id = p.parcel_id AND g_app.stage = 'HUMAN_APPROVED' AND g_app.is_current = TRUE
            LEFT JOIN validation_results vr_ver ON vr_ver.parcel_id = p.parcel_id AND vr_ver.validation_status = 'VERIFIED'
            LEFT JOIN human_reviews hr ON hr.parcel_id = p.parcel_id
            WHERE v.village_id = :vid
            GROUP BY v.village_id, v.village_code, v.village_name_en, v.village_name_mr,
                     v.taluka_id, t.taluka_name, d.district_id, d.district_name,
                     v.processing_status, v.utm_epsg, v.bbox_geom
            """
        ),
        {"vid": int(village_id)},
    ).mappings().one_or_none()

    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Village not found")

    q_rows = db.execute(
        text(
            """
            SELECT issue_category, severity, COUNT(1) AS cnt
            FROM geometry_quality_issues
            WHERE village_id = :vid
            GROUP BY 1, 2
            ORDER BY cnt DESC
            """
        ),
        {"vid": int(village_id)},
    ).mappings().all()

    return VillageDetailResponse(
        epistemic_status="UNVERIFIED_NO_GCP" if int(row["rtk_cnt"]) == 0 else "SURVEY_CHECKPOINTS_AVAILABLE",
        village_id=int(row["village_id"]),
        village_code=str(row["village_code"]),
        village_name_en=str(row["village_name_en"]),
        village_name_mr=row["village_name_mr"],
        taluka_id=int(row["taluka_id"]),
        taluka_name=str(row["taluka_name"]),
        district_id=int(row["district_id"]),
        district_name=str(row["district_name"]),
        processing_status=str(row["processing_status"]),
        utm_epsg=int(row["utm_epsg"]),
        bbox=(
            [float(row["min_lon"]), float(row["min_lat"]), float(row["max_lon"]), float(row["max_lat"])]
            if row["min_lon"] is not None
            else None
        ),
        raw_parcels=int(row["raw_parcels"]),
        candidate_v1=int(row["candidate_v1"]),
        candidate_v2=int(row["candidate_v2"]),
        human_approved=int(row["human_approved"]),
        verified_parcels=int(row["verified_parcels"]),
        pending_reviews=int(row["pending_reviews"]),
        seam_conflicts=int(row["seam_conflicts"]),
        quality_summary=[
            QualityCategoryCount(issue_category=str(q["issue_category"]), severity=str(q["severity"]), count=int(q["cnt"]))
            for q in q_rows
        ],
    )


def search_parcels(
    db: Session,
    *,
    gat_no: str | None = None,
    village_id: int | None = None,
    parcel_kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ParcelSearchResponse:
    """Paginated Gat number search preserving village context when Gat numbers repeat across villages."""
    clauses = ["p.is_active = TRUE"]
    params: dict[str, object] = {"limit": int(limit), "offset": int(offset)}
    if village_id is not None:
        clauses.append("p.village_id = :village_id")
        params["village_id"] = int(village_id)
    if parcel_kind is not None:
        clauses.append("p.parcel_kind = :parcel_kind")
        params["parcel_kind"] = parcel_kind
    if gat_no:
        clauses.append("p.gat_no ILIKE :gat_like")
        params["gat_like"] = f"%{gat_no.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(db.execute(text(f"SELECT COUNT(1) FROM parcels p WHERE {where_sql}"), params).scalar_one())
    distinct_villages = int(
        db.execute(text(f"SELECT COUNT(DISTINCT p.village_id) FROM parcels p WHERE {where_sql}"), params).scalar_one()
    )

    rows = db.execute(
        text(
            f"""
            SELECT
                p.parcel_id, p.gat_no, p.parcel_kind,
                v.village_id, v.village_code, v.village_name_en,
                MAX(CASE WHEN g.is_current THEN g.stage END) AS current_stage,
                BOOL_OR(g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 1) AS has_v1,
                BOOL_OR(g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 2) AS has_v2,
                BOOL_OR(g.stage = 'HUMAN_APPROVED' AND g.is_current = TRUE) AS has_human_approved,
                EXISTS (SELECT 1 FROM human_reviews hr WHERE hr.parcel_id = p.parcel_id AND hr.decision = 'PENDING') AS pending_review,
                ST_XMin(ST_Extent(g.geom_wgs84)) AS min_lon,
                ST_YMin(ST_Extent(g.geom_wgs84)) AS min_lat,
                ST_XMax(ST_Extent(g.geom_wgs84)) AS max_lon,
                ST_YMax(ST_Extent(g.geom_wgs84)) AS max_lat
            FROM parcels p
            JOIN villages v ON v.village_id = p.village_id
            LEFT JOIN parcel_geometry_versions g ON g.parcel_id = p.parcel_id
            WHERE {where_sql}
            GROUP BY p.parcel_id, p.gat_no, p.parcel_kind, v.village_id, v.village_code, v.village_name_en
            ORDER BY v.village_name_en ASC, p.gat_no ASC, p.parcel_id ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).mappings().all()

    items = [
        ParcelSearchItem(
            parcel_id=int(r["parcel_id"]),
            gat_no=str(r["gat_no"]),
            parcel_kind=str(r["parcel_kind"]),
            village_id=int(r["village_id"]),
            village_code=str(r["village_code"]),
            village_name_en=str(r["village_name_en"]),
            current_stage=str(r["current_stage"]) if r["current_stage"] else None,
            has_v1=bool(r["has_v1"]),
            has_v2=bool(r["has_v2"]),
            has_human_approved=bool(r["has_human_approved"]),
            pending_review=bool(r["pending_review"]),
            bbox=(
                [float(r["min_lon"]), float(r["min_lat"]), float(r["max_lon"]), float(r["max_lat"])]
                if r["min_lon"] is not None
                else None
            ),
        )
        for r in rows
    ]

    return ParcelSearchResponse(
        total_matching=total,
        ambiguous_across_villages=distinct_villages > 1,
        limit=limit,
        offset=offset,
        items=items,
    )


def get_parcel_detail(db: Session, parcel_id: int) -> ParcelDetailResponse:
    """Return read-only parcel metadata, version lineage, quality issues, adjacencies, and topology issues."""
    base = db.execute(
        text(
            """
            SELECT
                p.parcel_id, p.gat_no, p.survey_no, p.parcel_kind, p.recorded_area_ha,
                v.village_id, v.village_code, v.village_name_en,
                t.taluka_name, d.district_name,
                (SELECT vr.validation_status FROM validation_results vr WHERE vr.parcel_id = p.parcel_id ORDER BY vr.val_id DESC LIMIT 1) AS validation_status,
                (SELECT hr.review_id FROM human_reviews hr WHERE hr.parcel_id = p.parcel_id ORDER BY hr.review_id DESC LIMIT 1) AS review_id,
                (SELECT hr.decision FROM human_reviews hr WHERE hr.parcel_id = p.parcel_id ORDER BY hr.review_id DESC LIMIT 1) AS review_decision
            FROM parcels p
            JOIN villages v ON v.village_id = p.village_id
            JOIN talukas t ON t.taluka_id = v.taluka_id
            JOIN districts d ON d.district_id = t.district_id
            WHERE p.parcel_id = :pid
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().one_or_none()

    if base is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

    bbox_row = db.execute(
        text(
            """
            SELECT ST_XMin(ST_Extent(geom_wgs84)) AS min_lon, ST_YMin(ST_Extent(geom_wgs84)) AS min_lat,
                   ST_XMax(ST_Extent(geom_wgs84)) AS max_lon, ST_YMax(ST_Extent(geom_wgs84)) AS max_lat
            FROM parcel_geometry_versions
            WHERE parcel_id = :pid
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().one()

    v_rows = db.execute(
        text(
            """
            SELECT geom_version_id, stage, version_no, is_current, area_sqm::float8 AS area_sqm,
                   area_change_pct::float8 AS area_change_pct, is_valid_geom, validity_reason,
                   source_authority, source_hash, source_dataset, algorithm_version, review_status, created_at
            FROM parcel_geometry_versions
            WHERE parcel_id = :pid
            ORDER BY version_no ASC, geom_version_id ASC
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().all()

    current_stage = next((str(v["stage"]) for v in v_rows if v["is_current"]), None)

    q_rows = db.execute(
        text(
            """
            SELECT issue_id, issue_category, severity, source_stage, metric_value::float8 AS metric_value,
                   diagnostic_msg, recommended_action
            FROM geometry_quality_issues
            WHERE parcel_id = :pid
            ORDER BY issue_id ASC
            LIMIT 50
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().all()

    adj_rows = db.execute(
        text(
            """
            SELECT
                pa.adjacency_id,
                CASE WHEN pa.parcel_a_id = :pid THEN pa.parcel_b_id ELSE pa.parcel_a_id END AS neighbor_parcel_id,
                CASE WHEN pa.parcel_a_id = :pid THEN pa.gat_no_b ELSE pa.gat_no_a END AS neighbor_gat_no,
                CASE WHEN pa.parcel_a_id = :pid THEN pa.village_b_id ELSE pa.village_a_id END AS neighbor_village_id,
                pa.adjacency_type,
                pa.shared_edge_count,
                pa.shared_boundary_len_m::float8 AS shared_boundary_len_m,
                pa.overlap_area_sqm::float8 AS overlap_area_sqm,
                pa.is_cross_village
            FROM parcel_adjacencies pa
            WHERE pa.parcel_a_id = :pid OR pa.parcel_b_id = :pid
            ORDER BY pa.shared_boundary_len_m DESC NULLS LAST, pa.adjacency_id ASC
            LIMIT 100
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().all()

    topo_rows = db.execute(
        text(
            """
            SELECT topo_issue_id, issue_domain, issue_type, severity, area_sqm::float8 AS area_sqm,
                   min_separation_m::float8 AS min_separation_m, diagnostic_msg, recommended_action
            FROM topology_issues
            WHERE primary_parcel_id = :pid OR secondary_parcel_id = :pid
            ORDER BY topo_issue_id ASC
            LIMIT 50
            """
        ),
        {"pid": int(parcel_id)},
    ).mappings().all()

    return ParcelDetailResponse(
        parcel_id=int(base["parcel_id"]),
        gat_no=str(base["gat_no"]),
        survey_no=base["survey_no"],
        parcel_kind=str(base["parcel_kind"]),
        village_id=int(base["village_id"]),
        village_code=str(base["village_code"]),
        village_name_en=str(base["village_name_en"]),
        taluka_name=str(base["taluka_name"]),
        district_name=str(base["district_name"]),
        recorded_area_ha=float(base["recorded_area_ha"]) if base["recorded_area_ha"] is not None else None,
        recorded_area_note=_RECORDED_AREA_NOTE,
        current_stage=current_stage,
        validation_status=base["validation_status"],
        pending_review_id=int(base["review_id"]) if base["review_id"] is not None else None,
        pending_review_decision=base["review_decision"],
        epistemic_note=_EPISTEMIC_PARCEL_NOTE,
        bbox=(
            [float(bbox_row["min_lon"]), float(bbox_row["min_lat"]), float(bbox_row["max_lon"]), float(bbox_row["max_lat"])]
            if bbox_row["min_lon"] is not None
            else None
        ),
        versions=[
            ParcelVersionOut(
                geom_version_id=int(v["geom_version_id"]),
                stage=str(v["stage"]),
                version_no=int(v["version_no"]),
                is_current=bool(v["is_current"]),
                area_sqm=float(v["area_sqm"]),
                area_change_pct=float(v["area_change_pct"]) if v["area_change_pct"] is not None else None,
                is_valid_geom=bool(v["is_valid_geom"]),
                validity_reason=v["validity_reason"],
                source_authority=str(v["source_authority"]),
                source_hash=str(v["source_hash"]),
                source_dataset=str(v["source_dataset"]),
                algorithm_version=v["algorithm_version"],
                review_status=str(v["review_status"]),
                created_at=v["created_at"],
            )
            for v in v_rows
        ],
        quality_issues=[
            ParcelQualityIssueOut(
                issue_id=int(q["issue_id"]),
                issue_category=str(q["issue_category"]),
                severity=str(q["severity"]),
                source_stage=str(q["source_stage"]),
                metric_value=float(q["metric_value"]) if q["metric_value"] is not None else None,
                diagnostic_msg=q["diagnostic_msg"],
                recommended_action=q["recommended_action"],
            )
            for q in q_rows
        ],
        adjacencies=[
            ParcelAdjacencyOut(
                adjacency_id=int(a["adjacency_id"]),
                neighbor_parcel_id=int(a["neighbor_parcel_id"]),
                neighbor_gat_no=a["neighbor_gat_no"],
                neighbor_village_id=int(a["neighbor_village_id"]),
                adjacency_type=str(a["adjacency_type"]),
                shared_edge_count=int(a["shared_edge_count"]),
                shared_boundary_len_m=float(a["shared_boundary_len_m"]) if a["shared_boundary_len_m"] is not None else None,
                overlap_area_sqm=float(a["overlap_area_sqm"]) if a["overlap_area_sqm"] is not None else None,
                is_cross_village=bool(a["is_cross_village"]),
            )
            for a in adj_rows
        ],
        topology_issues=[
            ParcelTopologyIssueOut(
                topo_issue_id=int(t["topo_issue_id"]),
                issue_domain=str(t["issue_domain"]),
                issue_type=str(t["issue_type"]),
                severity=str(t["severity"]),
                area_sqm=float(t["area_sqm"]) if t["area_sqm"] is not None else None,
                min_separation_m=float(t["min_separation_m"]) if t["min_separation_m"] is not None else None,
                diagnostic_msg=t["diagnostic_msg"],
                recommended_action=t["recommended_action"],
            )
            for t in topo_rows
        ],
    )
