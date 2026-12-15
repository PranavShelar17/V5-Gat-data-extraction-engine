"""Phase 5.4 Automated Verification Suite: Shared-Vertex Alignment Solver & Validation."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from pyproj import Transformer
import pytest
import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from sqlalchemy import text

from app.alignment.candidate_validation import (
    WmsEvidenceSegment,
    WmsRecoveredPolygonRef,
    filter_wms_evidence_by_local_width,
)
from app.alignment.vertex_solver import (
    GcpConstraint,
    SolverConfig,
    persist_candidate_village_alignment,
    solve_shared_vertex_alignment,
)
from app.core.config import ACIS_V6_ROOT, REPO_ROOT, get_settings
from app.database.session import session_scope
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.ingestion.base import compute_file_sha256
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village
from app.models.geometry_topology import ParcelGeometryVersion

_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _synth_raw_ctx(
    parcel_id: int,
    gat_no: str,
    geom_utm: Polygon,
    *,
    village_id: int = 1,
    village_code: str = "SYN54",
    village_name: str = "SynthPhase54",
) -> RawParcelContext:
    geom_wgs = shapely.transform(
        geom_utm,
        lambda c: __import__("numpy").column_stack(_UTM_TO_WGS84.transform(c[:, 0], c[:, 1])),
    )
    sh = hashlib.sha256(geom_wgs.wkb).hexdigest()
    return RawParcelContext(
        parcel_id=parcel_id,
        village_id=village_id,
        village_code=village_code,
        village_name_en=village_name,
        village_name_mr=None,
        giscode=village_code,
        gat_no=gat_no,
        parcel_kind="SQLITE_GAT",
        geom_version_id=parcel_id,
        source_hash=sh,
        source_dataset="SYNTH_TEST",
        source_feature_id=f"{village_code}:{gat_no}",
        source_crs_original="EPSG:32643",
        declared_crs_raw="EPSG:32643",
        interpreted_crs="EPSG:32643",
        stored_utm_epsg=32643,
        resolved_metric_epsg=32643,
        geom_wgs84=geom_wgs,
        geom_utm=geom_utm,
        measured_area_sqm=float(geom_utm.area),
        perimeter_m=float(geom_utm.length),
        recorded_area_ha=round(float(geom_utm.area) / 10000.0, 4),
    )


def _synth_dataset(ctxs: list[RawParcelContext], *, village_id: int = 1, code: str = "SYN54") -> RawVillageDataset:
    return RawVillageDataset(
        village_id=village_id,
        village_code=code,
        village_name_en="SynthPhase54",
        village_name_mr=None,
        giscode=code,
        resolved_metric_epsg=32643,
        algorithm_version="v6_raw_geom_1.0",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=(),
        summary={},
    )


def test_synthetic_shared_vertex_alignment_preserves_zero_seam_gap():
    """Shared boundary moves once identically across adjacent parcels -> 0.0 m mismatch & 0 overlaps."""
    p1 = _synth_raw_ctx(1, "1", box(450000.0, 2005000.0, 450100.0, 2005100.0))
    p2 = _synth_raw_ctx(2, "2", box(450100.0, 2005000.0, 450200.0, 2005100.0))
    p3 = _synth_raw_ctx(3, "3", box(450000.0, 2005100.0, 450100.0, 2005200.0))
    p4 = _synth_raw_ctx(4, "4", box(450100.0, 2005100.0, 450200.0, 2005200.0))
    ds = _synth_dataset([p1, p2, p3, p4])

    # Evidence grid cleanly shifted by (+15 m E, +10 m N)
    dx, dy = 15.0, 10.0
    ev = [
        WmsEvidenceSegment(i, "ROAD_CORRIDOR", LineString([(x0 + dx, y0 + dy), (x1 + dx, y1 + dy)]), 0.90)
        for i, (x0, y0, x1, y1) in enumerate(
            [
                (450000.0, 2005000.0, 450200.0, 2005000.0),
                (450000.0, 2005100.0, 450200.0, 2005100.0),
                (450000.0, 2005200.0, 450200.0, 2005200.0),
                (450000.0, 2005000.0, 450000.0, 2005200.0),
                (450100.0, 2005000.0, 450100.0, 2005200.0),
                (450200.0, 2005000.0, 450200.0, 2005200.0),
                (450000.0, 2005050.0, 450200.0, 2005050.0),
                (450050.0, 2005000.0, 450050.0, 2005200.0),
            ],
            start=1,
        )
    ]

    res = solve_shared_vertex_alignment(ds, evidence_segments=ev)
    vr = res.validation_report
    assert vr.after_invalid_count == 0
    assert vr.foldover_count == 0
    assert vr.max_shared_vertex_mismatch_m == 0.0
    assert vr.adjacency_preservation_pct == 100.0
    assert vr.newly_induced_overlap_count == 0
    assert vr.newly_induced_gap_count == 0
    assert vr.vertex_disp_median_m > 12.0
    assert vr.after_median_evidence_dist_m is not None
    assert vr.after_median_evidence_dist_m <= 2.5
    assert vr.positional_accuracy_claim == "UNVERIFIED_NO_GCP"


def test_synthetic_overlap_and_gap_prevention_no_0m_collapse():
    """Local barrier bisection blocks only conflicting neighborhood while letting clean half align."""
    # Left parcel tight + contradictory strong attraction, right parcel separated with clean shift
    p1 = _synth_raw_ctx(10, "10", box(450000.0, 2005000.0, 450004.0, 2005080.0))  # 4m narrow strip
    p2 = _synth_raw_ctx(11, "11", box(450004.0, 2005000.0, 450104.0, 2005080.0))
    ds = _synth_dataset([p1, p2])

    # FIT GCP tries to invert p1 by dragging its right boundary left past left edge while p2 aligns cleanly (+8 m E)
    gcps = [
        GcpConstraint(1, 450000.0, 2005000.0, 450010.0, 2005000.0, "RTK_GNSS", "FIT", "HARD", 0.5, 0.99),
        GcpConstraint(2, 450004.0, 2005000.0, 450001.0, 2005000.0, "RTK_GNSS", "FIT", "HARD", 0.5, 0.99),  # Fold attempt!
        GcpConstraint(3, 450104.0, 2005000.0, 450112.0, 2005000.0, "RTK_GNSS", "FIT", "HARD", 0.5, 0.99),
        GcpConstraint(4, 450104.0, 2005080.0, 450112.0, 2005080.0, "RTK_GNSS", "FIT", "HARD", 0.5, 0.99),
    ]
    res = solve_shared_vertex_alignment(ds, gcps=gcps)
    vr = res.validation_report
    assert vr.after_invalid_count == 0
    assert vr.foldover_count == 0
    assert vr.newly_induced_overlap_count == 0
    assert vr.vertex_disp_max_m > 3.0  # Whole village did NOT collapse to 0.0 m!


def test_disconnected_corridor_and_village_seam_protection():
    """Disconnected blocks keep legitimate >= 1.8m road separation & quarantined seams resist lateral pull."""
    p_left = _synth_raw_ctx(20, "20", box(450000.0, 2005000.0, 450080.0, 2005080.0))
    p_right = _synth_raw_ctx(21, "21", box(450088.0, 2005000.0, 450170.0, 2005080.0))  # 8m corridor gap!
    ds = _synth_dataset([p_left, p_right])

    # Evidence right along existing edges shifted slightly; plus a CONFLICT_FLAGGED seam along left border x=450000
    ev = [
        WmsEvidenceSegment(i, "ROAD_CORRIDOR", LineString([(x0, y0), (x1, y1)]), 0.85)
        for i, (x0, y0, x1, y1) in enumerate(
            [
                (450000.0, 2005000.0, 450000.0, 2005080.0),
                (450084.0, 2005000.0, 450084.0, 2005080.0),
                (450092.0, 2005000.0, 450092.0, 2005080.0),
                (450174.0, 2005000.0, 450174.0, 2005080.0),
                (450000.0, 2005040.0, 450170.0, 2005040.0),
                (450000.0, 2005080.0, 450170.0, 2005080.0),
                (450000.0, 2005000.0, 450170.0, 2005000.0),
                (450040.0, 2005000.0, 450040.0, 2005080.0),
            ],
            start=1,
        )
    ]
    conflict_seam = [LineString([(450000.0, 2005000.0), (450000.0, 2005080.0)])]
    res = solve_shared_vertex_alignment(
        ds,
        evidence_segments=ev,
        conflict_seam_geoms=conflict_seam,
        quarantined_conflict_seam_count=1,
    )
    cand_l = next(d.candidate_geom_utm for d in res.candidate_diffs if d.parcel_id == 20)
    cand_r = next(d.candidate_geom_utm for d in res.candidate_diffs if d.parcel_id == 21)
    assert cand_l.distance(cand_r) >= 1.8  # Disconnected components did NOT falsely merge!
    assert res.validation_report.newly_induced_overlap_count == 0
    assert res.validation_report.quarantined_conflict_seam_count == 1
    assert res.validation_report.artificial_seam_merge_count == 0


def test_wms_local_corridor_width_wide_void_and_low_cal_rejection():
    """Wide riverbed void (120m) is rejected locally while connected 10m road spur & cal>=0.55 survive."""
    # Build an L-shaped polygon combining a 120m wide void (x: 450000..450200, y: 2005000..2005120)
    # joined seamlessly to a 10m narrow road spur (x: 450095..450105, y: 2005120..2005260)
    wide_plus_spur = Polygon(
        [
            (450000.0, 2005000.0),
            (450200.0, 2005000.0),
            (450200.0, 2005120.0),
            (450105.0, 2005120.0),
            (450105.0, 2005260.0),
            (450095.0, 2005260.0),
            (450095.0, 2005120.0),
            (450000.0, 2005120.0),
            (450000.0, 2005000.0),
        ]
    )
    low_cal_poly = box(450300.0, 2005000.0, 450312.0, 2005200.0)

    wms_polys = [
        WmsRecoveredPolygonRef(100, "RIVER", wide_plus_spur, 0.90, 95.0, "WMS_RIVER_CORRIDOR"),
        WmsRecoveredPolygonRef(101, "ROAD", low_cal_poly, 0.35, 12.0, "WMS_UNCERTAIN_CORRIDOR"),
    ]
    segs = [
        # Centerline running through wide void (y=2005020 -> 2005120) then into narrow spur (y=2005120 -> 2005250)
        WmsEvidenceSegment(1, "WMS_RIVER_CORRIDOR", LineString([(450100.0, 2005020.0), (450100.0, 2005250.0)]), 0.72),
        # Low calibration road line -> must be quarantined!
        WmsEvidenceSegment(2, "WMS_ROAD_CORRIDOR", LineString([(450306.0, 2005010.0), (450306.0, 2005190.0)]), 0.75),
        # Uncertain corridor -> must be excluded!
        WmsEvidenceSegment(3, "WMS_UNCERTAIN_CORRIDOR", LineString([(450400.0, 2005010.0), (450400.0, 2005190.0)]), 0.40),
    ]

    filtered = filter_wms_evidence_by_local_width(segs, wms_polys, max_valid_corridor_width_m=32.0, min_calibration_confidence=0.55)
    assert filtered.corridor_stats.wms_wide_void_rejected >= 1
    assert filtered.corridor_stats.wms_low_cal_quarantined == 1
    assert filtered.corridor_stats.wms_uncertain_excluded == 1
    assert len(filtered.accepted_segments) == 1
    kept = filtered.accepted_segments[0]
    assert kept.geom_utm.bounds[1] >= 2005110.0  # Only the narrow <=32m northern spur survived!


def test_evidence_confidence_uncertainty_and_frozen_unresolved():
    """Ambiguous-only evidence freezes geometry cleanly; RTK vs visual KMZ accuracy claims stay honest."""
    p1 = _synth_raw_ctx(30, "30", box(450000.0, 2005000.0, 450100.0, 2005100.0))
    ds = _synth_dataset([p1])

    ambig_only = [
        WmsEvidenceSegment(1, "AMBIGUOUS_CANOPY_EDGE", LineString([(450010.0, 2005000.0), (450010.0, 2005100.0)]), 0.35),
        WmsEvidenceSegment(2, "PROVIDER_DISAGREEMENT_EDGE", LineString([(450000.0, 2005020.0), (450100.0, 2005020.0)]), 0.25),
    ]
    res_frozen = solve_shared_vertex_alignment(ds, evidence_segments=ambig_only)
    assert res_frozen.was_frozen_unresolved is True
    assert res_frozen.validation_report.validation_status == "UNRESOLVED"
    assert res_frozen.validation_report.positional_accuracy_claim == "UNVERIFIED_NO_GCP"
    assert res_frozen.validation_report.vertex_disp_max_m == 0.0
    assert res_frozen.validation_report.corridor_stats.optical_review_only_excluded == 2

    # BENCHMARK_KMZ visual references -> NEVER becomes VERIFIED survey claim!
    vis_gcps = [
        GcpConstraint(1, 450000.0, 2005000.0, 450020.0, 2005015.0, "BENCHMARK_KMZ", "FIT", "SOFT", 4.0, 0.72),
        GcpConstraint(2, 450100.0, 2005000.0, 450120.0, 2005015.0, "BENCHMARK_KMZ", "FIT", "SOFT", 4.0, 0.72),
        GcpConstraint(3, 450000.0, 2005100.0, 450020.0, 2005115.0, "BENCHMARK_KMZ", "FIT", "SOFT", 4.0, 0.72),
        GcpConstraint(4, 450100.0, 2005100.0, 450120.0, 2005115.0, "BENCHMARK_KMZ", "AUDIT", "SOFT", 4.0, 0.72),
    ]
    res_vis = solve_shared_vertex_alignment(ds, gcps=vis_gcps)
    vr_v = res_vis.validation_report
    assert vr_v.survey_audit_count == 0
    assert vr_v.visual_audit_count == 1
    assert vr_v.validation_status == "VISUALLY_ALIGNED"
    assert vr_v.positional_accuracy_claim == "UNVERIFIED_VISUAL_BASEMAP_ONLY"


def test_candidate_reproducibility_lineage_and_non_overwrite_db(db_session):
    """Persist CANDIDATE_ALIGNED cleanly, prove idempotency, monotonic versioning, and RAW immutability."""
    st = State(state_code="97", state_name="CandState")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="97", district_name="CandDist")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="97", taluka_name="CandTaluka")
    db_session.add(tl)
    db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="97001", village_name_en="CandTestVillage", giscode="97001")
    db_session.add(vl)
    db_session.flush()

    ctxs = []
    for i, b in enumerate([(450000, 2005000, 450100, 2005100), (450100, 2005000, 450200, 2005100)], start=1):
        c_tmp = _synth_raw_ctx(i, str(i), box(*b), village_id=vl.village_id, village_code=vl.village_code, village_name=vl.village_name_en)
        p_row = Parcel(village_id=vl.village_id, gat_no=str(i), parcel_kind="SQLITE_GAT", plot_id_norm="")
        db_session.add(p_row)
        db_session.flush()
        db_session.execute(
            text(
                """
                INSERT INTO parcel_geometry_versions (
                    parcel_id, stage, version_no, is_current, geom_wgs84, geom_utm,
                    source_dataset, source_feature_id, source_crs_original, target_utm_epsg,
                    area_sqm, is_valid_geom, source_authority, source_hash, validation_status, review_status, created_at
                )
                VALUES (
                    :pid, 'RAW_BHUNAKSHA', 1, TRUE,
                    ST_GeomFromText(:wgs, 4326), ST_GeomFromText(:utm, 32643),
                    'SYNTH', :fid, 'EPSG:32643', 32643, :area, TRUE,
                    'AUTHORITATIVE_VECTOR', :sh, 'UNVALIDATED', 'PENDING', NOW()
                )
                """
            ),
            {
                "pid": p_row.parcel_id,
                "wgs": MultiPolygon([c_tmp.geom_wgs84]).wkt,
                "utm": MultiPolygon([c_tmp.geom_utm]).wkt,
                "fid": str(i),
                "area": c_tmp.measured_area_sqm,
                "sh": c_tmp.source_hash,
            },
        )
        db_session.flush()
        gv_id = int(
            db_session.execute(
                text("SELECT geom_version_id FROM parcel_geometry_versions WHERE parcel_id=:pid AND stage='RAW_BHUNAKSHA'"),
                {"pid": p_row.parcel_id},
            ).scalar_one()
        )
        ctxs.append(_synth_raw_ctx(p_row.parcel_id, str(i), box(*b), village_id=vl.village_id, village_code=vl.village_code))
        ctxs[-1] = RawParcelContext(**{**ctxs[-1].__dict__, "geom_version_id": gv_id})

    ds = _synth_dataset(ctxs, village_id=vl.village_id, code=vl.village_code)
    dx, dy = 12.0, -8.0
    ev = [
        WmsEvidenceSegment(i, "ROAD_CORRIDOR", LineString([(x0 + dx, y0 + dy), (x1 + dx, y1 + dy)]), 0.88)
        for i, (x0, y0, x1, y1) in enumerate(
            [
                (450000.0, 2005000.0, 450200.0, 2005000.0),
                (450000.0, 2005100.0, 450200.0, 2005100.0),
                (450000.0, 2005000.0, 450000.0, 2005100.0),
                (450100.0, 2005000.0, 450100.0, 2005100.0),
                (450200.0, 2005000.0, 450200.0, 2005100.0),
                (450050.0, 2005000.0, 450050.0, 2005100.0),
                (450150.0, 2005000.0, 450150.0, 2005100.0),
                (450000.0, 2005050.0, 450200.0, 2005050.0),
            ],
            start=1,
        )
    ]

    cfg1 = SolverConfig()
    res1 = solve_shared_vertex_alignment(ds, evidence_segments=ev, config=cfg1)
    res1_again = solve_shared_vertex_alignment(ds, evidence_segments=ev, config=cfg1)
    assert res1.run_hash == res1_again.run_hash
    assert [d.candidate_hash for d in res1.candidate_diffs] == [d.candidate_hash for d in res1_again.candidate_diffs]

    p1_sum = persist_candidate_village_alignment(db_session, res1, config=cfg1)
    assert p1_sum.candidates_inserted == 2
    assert p1_sum.candidate_version_no == 1

    # Pass 2 with identical run_hash must be 100% idempotent
    p1_idem = persist_candidate_village_alignment(db_session, res1, config=cfg1)
    assert p1_idem.reused_existing_run is True
    assert p1_idem.candidates_inserted == 0

    # Distinct config increments version_no=2 cleanly without overwriting v1 or RAW_BHUNAKSHA
    cfg2 = SolverConfig(huber_delta_m=4.5, max_local_snap_m=15.0)
    res2 = solve_shared_vertex_alignment(ds, evidence_segments=ev, config=cfg2)
    p2_sum = persist_candidate_village_alignment(db_session, res2, config=cfg2)
    assert p2_sum.candidates_inserted == 2
    assert p2_sum.candidate_version_no == 2

    raw_rows = db_session.query(ParcelGeometryVersion).filter_by(stage="RAW_BHUNAKSHA").all()
    assert len(raw_rows) == 2
    assert all(r.is_current is True for r in raw_rows)
    assert db_session.query(ParcelGeometryVersion).filter_by(stage="HUMAN_APPROVED").count() == 0
    cand_rows = db_session.query(ParcelGeometryVersion).filter_by(stage="CANDIDATE_ALIGNED").all()
    assert len(cand_rows) == 4  # 2 parcels x 2 versions preserved!
    assert all(r.source_authority == "AI_ALIGNED" and r.is_current is False for r in cand_rows)


def test_live_117_village_candidate_alignment_acceptance():
    """Verify full 117-village live CANDIDATE_ALIGNED persistence & epistemic guarantees."""
    summary_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_4_candidate_alignment_summary.json"
    if not summary_path.exists():
        pytest.skip("Run run_phase5_4_candidate_alignment.py --workers 4 --persist --write-report-json first")

    data = json.loads(summary_path.read_text(encoding="utf-8"))
    assert data["total_villages_processed"] == 117
    assert data["totals"]["total_parcels"] == 51922
    assert data["totals"]["after_invalid_count"] == 0
    assert data["totals"]["foldover_count"] == 0
    assert data["totals"]["newly_induced_overlap_count"] == 0
    assert data["totals"]["lost_adjacency_pairs"] == 0
    assert data["totals"]["artificial_seam_merge_count"] == 0
    assert data["sqlite_unchanged"] is True
    assert data["mmkh_archive_unchanged"] is True

    with session_scope() as session:
        rev = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "0002_phase4_planar_topology"
        raw_cnt = int(session.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one())
        cand_cnt = int(session.execute(text("SELECT COUNT(DISTINCT parcel_id) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED'")).scalar_one())
        app_cnt = int(session.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one())
        verified_cnt = int(session.execute(text("SELECT COUNT(*) FROM validation_results WHERE validation_status='VERIFIED'")).scalar_one())
        survey_err_cnt = int(session.execute(text("SELECT COUNT(*) FROM validation_results WHERE mean_error_m IS NOT NULL OR indep_check_count > 0")).scalar_one())

        assert raw_cnt == 51922
        assert cand_cnt == 51922
        assert app_cnt == 0
        assert verified_cnt == 0  # Zero RTK/GNSS survey points -> never claims VERIFIED!
        assert survey_err_cnt == 0  # Survey error columns strictly NULL when no RTK exists!
