"""Phase 5.5 Verification Suite: Per-Parcel Validation, Priority Review Queue & Comparison Exporters."""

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

from app.alignment.candidate_validation import WmsEvidenceSegment
from app.alignment.comparison_exporter import (
    REQUIRED_COMPARISON_LAYERS,
    SeamDiagnosticLine,
    export_village_comparison_bundle,
    validate_comparison_export,
)
from app.alignment.validator import (
    LoadedCandidateParcel,
    ValidatorConfig,
    build_taluka_priority_review_queue,
    evaluate_village_per_parcel_validation,
    persist_village_per_parcel_validation_and_queue,
)
from app.alignment.vertex_solver import GcpConstraint
from app.core.config import ACIS_V6_ROOT
from app.database.session import session_scope
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.models.admin_cadastral import District, Parcel, ParcelOwner, State, Taluka, Village
from app.models.governance import HumanReview, ValidationResult

_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _pair_ctx(
    pid: int,
    gat_no: str,
    raw_utm: Polygon,
    cand_utm: Polygon,
    *,
    village_id: int = 1,
    village_code: str = "SYN55",
    village_name: str = "SynthPhase55",
) -> tuple[RawParcelContext, LoadedCandidateParcel]:
    r_wgs = shapely.transform(raw_utm, lambda c: __import__("numpy").column_stack(_UTM_TO_WGS84.transform(c[:, 0], c[:, 1])))
    c_wgs = shapely.transform(cand_utm, lambda c: __import__("numpy").column_stack(_UTM_TO_WGS84.transform(c[:, 0], c[:, 1])))
    r_hash = hashlib.sha256(r_wgs.wkb).hexdigest()
    c_hash = hashlib.sha256(c_wgs.wkb).hexdigest()
    ctx = RawParcelContext(
        parcel_id=pid,
        village_id=village_id,
        village_code=village_code,
        village_name_en=village_name,
        village_name_mr=None,
        giscode=village_code,
        gat_no=gat_no,
        parcel_kind="SQLITE_GAT",
        geom_version_id=pid,
        source_hash=r_hash,
        source_dataset="SYNTH_RAW",
        source_feature_id=gat_no,
        source_crs_original="EPSG:32643",
        declared_crs_raw="EPSG:32643",
        interpreted_crs="EPSG:32643",
        stored_utm_epsg=32643,
        resolved_metric_epsg=32643,
        geom_wgs84=r_wgs,
        geom_utm=raw_utm,
        measured_area_sqm=float(raw_utm.area),
        perimeter_m=float(raw_utm.length),
        recorded_area_ha=round(float(raw_utm.area) / 10000.0, 4),
    )
    cand = LoadedCandidateParcel(
        parcel_id=pid,
        gat_no=gat_no,
        geom_version_id=1000 + pid,
        version_no=1,
        source_hash=c_hash,
        source_authority="AI_ALIGNED",
        solver_run_hash="r" * 64,
        geom_utm=cand_utm,
        geom_wgs84=c_wgs,
        metadata_json={"max_vertex_shift_m": float(raw_utm.centroid.distance(cand_utm.centroid))},
    )
    return ctx, cand


def _ds(ctxs: list[RawParcelContext], *, vid: int = 1, code: str = "SYN55", name: str = "SynthPhase55") -> RawVillageDataset:
    return RawVillageDataset(
        village_id=vid,
        village_code=code,
        village_name_en=name,
        village_name_mr=None,
        giscode=code,
        resolved_metric_epsg=32643,
        algorithm_version="v6_raw_geom_1.0",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=(),
        summary={},
    )


def test_normal_and_extreme_parcel_changes_scoring():
    """Clean shift -> VISUALLY_ALIGNED/NONE; >5% area without overlap -> P1_HIGH/P2_MEDIUM; overlap -> P0_CRITICAL."""
    dx, dy = 10.0, 5.0
    # 1: Clean rigidly shifted 100x100m
    ctx1, cand1 = _pair_ctx(1, "1", box(450000, 2005000, 450100, 2005100), box(450000 + dx, 2005000 + dy, 450100 + dx, 2005100 + dy))
    # 2: Stretched +30% area cleanly onto y=2005130 north margin (zero overlap!) -> P1_HIGH
    ctx2, cand2 = _pair_ctx(2, "2", box(450100, 2005000, 450200, 2005100), box(450100 + dx, 2005000 + dy, 450200 + dx, 2005130 + dy))
    # 3 & 4: Separate pair on right where #4 crosses into #3 by 10m -> NEW_OVERLAP_INDUCED -> P0_CRITICAL
    ctx3, cand3 = _pair_ctx(3, "3", box(450200, 2005000, 450300, 2005100), box(450200 + dx, 2005000 + dy, 450300 + dx, 2005100 + dy))
    ctx4, cand4 = _pair_ctx(4, "4", box(450300, 2005000, 450400, 2005100), box(450285 + dx, 2005000 + dy, 450400 + dx, 2005100 + dy))

    ev = [WmsEvidenceSegment(1, "ROAD_CORRIDOR", LineString([(450000 + dx, 2005000 + dy), (450400 + dx, 2005000 + dy)]), 0.90)]
    bundle = evaluate_village_per_parcel_validation(
        _ds([ctx1, ctx2, ctx3, ctx4]), {1: cand1, 2: cand2, 3: cand3, 4: cand4}, evidence_segments=ev
    )
    by_gat = {r.gat_no: r for r in bundle.parcel_records}

    assert by_gat["1"].validation_status == "VISUALLY_ALIGNED"
    assert by_gat["1"].priority_tier == "NONE"
    assert by_gat["1"].positional_accuracy_claim == "UNVERIFIED_NO_GCP"

    assert by_gat["2"].validation_status == "NEEDS_REVIEW"
    assert "HIGH_AREA_CHANGE" in by_gat["2"].reason_codes
    assert by_gat["2"].priority_tier in ("P1_HIGH", "P2_MEDIUM")

    assert by_gat["4"].validation_status == "NEEDS_REVIEW"
    assert "NEW_OVERLAP_INDUCED" in by_gat["4"].reason_codes
    assert by_gat["4"].priority_tier == "P0_CRITICAL"


def test_small_parcels_vs_digitizer_shards_distinction():
    """Legitimate 200m2 well/site stays clean VISUALLY_ALIGNED; 0.05m2 shard gets DIGITIZER_SHARD_EXTREME_PCT."""
    ctx_small, cand_small = _pair_ctx(10, "10", box(450000, 2005000, 450014, 2005014.3), box(450005, 2005005, 450019, 2005019.3))
    ctx_shard, cand_shard = _pair_ctx(11, "11", box(450100, 2005000, 450100.2, 2005000.2), box(450105, 2005005, 450105.6, 2005005.6))
    ev = [WmsEvidenceSegment(1, "CROSS_PROVIDER_BUND", LineString([(450005, 2005005), (450120, 2005005)]), 0.72)]

    bundle = evaluate_village_per_parcel_validation(_ds([ctx_small, ctx_shard]), {10: cand_small, 11: cand_shard}, evidence_segments=ev)
    by_g = {r.gat_no: r for r in bundle.parcel_records}

    assert by_g["10"].is_legitimate_small_parcel is True
    assert by_g["10"].is_digitizer_shard is False
    assert by_g["10"].validation_status == "VISUALLY_ALIGNED"

    assert by_g["11"].is_digitizer_shard is True
    assert "DIGITIZER_SHARD_EXTREME_PCT" in by_g["11"].reason_codes
    assert "HIGH_AREA_CHANGE" not in by_g["11"].reason_codes  # Explicitly separated from real parcel loss!


def test_shared_boundaries_adjacency_and_seam_corridor_preservation():
    """Detects lost adjacency -> P0_CRITICAL; tags CONFLICT_FLAGGED seam neighbor; tracks disconnected corridor."""
    # Parcels 20 & 21 originally share edge at x=450100; candidate separates them by 3m -> ADJACENCY_LOST!
    ctx_a, cand_a = _pair_ctx(20, "20", box(450000, 2005000, 450100, 2005100), box(450000, 2005000, 450098, 2005100))
    ctx_b, cand_b = _pair_ctx(21, "21", box(450100, 2005000, 450200, 2005100), box(450101, 2005000, 450200, 2005100))
    # Parcel 22 disconnected across 10m road corridor on west conflict seam
    ctx_c, cand_c = _pair_ctx(22, "22", box(449900, 2005000, 449990, 2005100), box(449900, 2005000, 449990, 2005100))

    ev = [WmsEvidenceSegment(1, "ROAD_CORRIDOR", LineString([(449900, 2005000), (450200, 2005000)]), 0.88)]
    conflict_seam = [LineString([(449900, 2005000), (449900, 2005100)])]
    bundle = evaluate_village_per_parcel_validation(
        _ds([ctx_a, ctx_b, ctx_c]),
        {20: cand_a, 21: cand_b, 22: cand_c},
        evidence_segments=ev,
        conflict_seam_geoms=conflict_seam,
    )
    by_g = {r.gat_no: r for r in bundle.parcel_records}
    assert "ADJACENCY_LOST" in by_g["20"].reason_codes
    assert by_g["20"].priority_tier == "P0_CRITICAL"
    assert by_g["22"].borders_conflict_seam is True
    assert "CONFLICT_SEAM_BORDER" in by_g["22"].reason_codes
    assert by_g["22"].on_disconnected_corridor is True


def test_missing_uncertain_evidence_and_epistemic_audit_separation():
    """Zero evidence -> UNRESOLVED; visual KMZ never produces VERIFIED; RTK_GNSS <=5m produces VERIFIED."""
    ctx1, cand1 = _pair_ctx(30, "30", box(450000, 2005000, 450100, 2005100), box(450010, 2005010, 450110, 2005110))
    # Case 1: Zero usable evidence -> UNRESOLVED
    b_zero = evaluate_village_per_parcel_validation(_ds([ctx1]), {30: cand1}, evidence_segments=())
    r_z = b_zero.parcel_records[0]
    assert r_z.validation_status == "UNRESOLVED"
    assert r_z.survey_indep_count == 0
    assert r_z.survey_error_m is None

    # Case 2: Ambiguous canopy + Visual KMZ AUDIT checkpoint -> NEVER VERIFIED!
    ambig = [
        WmsEvidenceSegment(1, "AMBIGUOUS_CANOPY_EDGE", LineString([(450010, 2005010), (450110, 2005010)]), 0.35),
        WmsEvidenceSegment(2, "PROVIDER_DISAGREEMENT_EDGE", LineString([(450010, 2005010), (450010, 2005110)]), 0.25),
        WmsEvidenceSegment(3, "CROSS_PROVIDER_BUND", LineString([(450010, 2005010), (450110, 2005110)]), 0.65),
    ]
    vis_gcp = [GcpConstraint(1, 450050, 2005050, 450061, 2005061, "BENCHMARK_KMZ", "AUDIT", "SOFT", 4.0, 0.72)]
    b_vis = evaluate_village_per_parcel_validation(_ds([ctx1]), {30: cand1}, evidence_segments=ambig, gcps=vis_gcp)
    r_v = b_vis.parcel_records[0]
    assert r_v.validation_status != "VERIFIED"
    assert r_v.survey_indep_count == 0
    assert r_v.survey_error_m is None
    assert r_v.visual_ref_count == 1
    assert r_v.positional_accuracy_claim == "UNVERIFIED_VISUAL_BASEMAP_ONLY"
    assert "CANOPY_OR_DISAGREEMENT_AMBIGUITY" in r_v.reason_codes

    # Case 3: Genuine RTK_GNSS AUDIT checkpoint within 2.0m -> VERIFIED!
    rtk_gcp = [GcpConstraint(2, 450050, 2005050, 450060.5, 2005060.5, "RTK_GNSS", "AUDIT", "HARD", 0.3, 0.99)]
    road_ok = [WmsEvidenceSegment(4, "ROAD_CORRIDOR", LineString([(450010, 2005010), (450110, 2005010)]), 0.90)]
    b_rtk = evaluate_village_per_parcel_validation(_ds([ctx1]), {30: cand1}, evidence_segments=road_ok, gcps=rtk_gcp)
    r_r = b_rtk.parcel_records[0]
    assert r_r.validation_status == "VERIFIED"
    assert r_r.survey_indep_count == 1
    assert r_r.survey_error_m is not None and r_r.survey_error_m < 2.0
    assert r_r.positional_accuracy_claim == "VERIFIED_RTK_SURVEY"


def test_review_prioritization_reproducibility_and_pending_db_queue(db_session, tmp_path):
    """Queue ordering is deterministic, PENDING-only, idempotent, zero-PII, and export-verified."""
    st = State(state_code="96", state_name="ValState")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="96", district_name="ValDist")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="96", taluka_name="ValTaluka")
    db_session.add(tl)
    db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="96001", village_name_en="ValTestVillage", giscode="96001")
    db_session.add(vl)
    db_session.flush()

    ctxs, cands = [], {}
    secret_farmer = "CONFIDENTIAL_OWNER_XYZ"
    secret_khata = "999888"
    pairs = [
        ("1", box(450000, 2005000, 450100, 2005100), box(450010, 2005000, 450110, 2005100)),
        ("2", box(450100, 2005000, 450200, 2005100), box(450110, 2005000, 450245, 2005100)),  # +35% area!
    ]
    for gno, rg, cg in pairs:
        c_tmp, cand_tmp = _pair_ctx(1, gno, rg, cg, village_id=vl.village_id, village_code=vl.village_code, village_name=vl.village_name_en)
        p_row = Parcel(village_id=vl.village_id, gat_no=gno, parcel_kind="SQLITE_GAT", plot_id_norm="")
        db_session.add(p_row)
        db_session.flush()
        db_session.add(ParcelOwner(parcel_id=p_row.parcel_id, holder_name=secret_farmer, khata_no=secret_khata, holder_order=1))
        for stg, auth, gm_w, gm_u, cur, sh in [
            ("RAW_BHUNAKSHA", "AUTHORITATIVE_VECTOR", c_tmp.geom_wgs84, c_tmp.geom_utm, True, c_tmp.source_hash),
            ("CANDIDATE_ALIGNED", "AI_ALIGNED", cand_tmp.geom_wgs84, cand_tmp.geom_utm, False, cand_tmp.source_hash),
        ]:
            db_session.execute(
                text(
                    "INSERT INTO parcel_geometry_versions (parcel_id, stage, version_no, is_current, geom_wgs84, geom_utm, "
                    "source_dataset, source_crs_original, target_utm_epsg, area_sqm, is_valid_geom, source_authority, source_hash, validation_status, review_status, created_at) "
                    "VALUES (:pid, :stg, 1, :cur, ST_GeomFromText(:wgs, 4326), ST_GeomFromText(:utm, 32643), 'T', 'EPSG:32643', 32643, :ar, TRUE, :au, :sh, 'UNVALIDATED', 'PENDING', NOW())"
                ),
                {"pid": p_row.parcel_id, "stg": stg, "cur": cur, "wgs": MultiPolygon([gm_w]).wkt, "utm": MultiPolygon([gm_u]).wkt, "ar": gm_u.area, "au": auth, "sh": sh},
            )
        db_session.flush()
        rv_id = int(db_session.execute(text("SELECT geom_version_id FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='RAW_BHUNAKSHA'"), {"p": p_row.parcel_id}).scalar_one())
        cv_id = int(db_session.execute(text("SELECT geom_version_id FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='CANDIDATE_ALIGNED'"), {"p": p_row.parcel_id}).scalar_one())
        c_fin, cand_fin = _pair_ctx(p_row.parcel_id, gno, rg, cg, village_id=vl.village_id, village_code=vl.village_code, village_name=vl.village_name_en)
        ctxs.append(RawParcelContext(**{**c_fin.__dict__, "geom_version_id": rv_id}))
        cands[p_row.parcel_id] = LoadedCandidateParcel(**{**cand_fin.__dict__, "geom_version_id": cv_id})

    ds = _ds(ctxs, vid=vl.village_id, code=vl.village_code, name=vl.village_name_en)
    ev = [WmsEvidenceSegment(1, "ROAD_CORRIDOR", LineString([(450010, 2005000), (450245, 2005000)]), 0.88)]
    b1 = evaluate_village_per_parcel_validation(ds, cands, evidence_segments=ev)
    b2 = evaluate_village_per_parcel_validation(ds, cands, evidence_segments=ev)
    assert b1.bundle_hash == b2.bundle_hash

    queue = build_taluka_priority_review_queue(b1.parcel_records)
    assert len(queue) == 1
    assert queue[0].gat_no == "2"

    p1 = persist_village_per_parcel_validation_and_queue(db_session, b1)
    assert p1.parcel_validations_inserted == 2
    assert p1.human_reviews_inserted == 1

    # Pass-2 strictly idempotent!
    p2 = persist_village_per_parcel_validation_and_queue(db_session, b1)
    assert p2.reused_existing is True
    assert p2.parcel_validations_inserted == 0
    assert p2.human_reviews_inserted == 0

    assert db_session.query(HumanReview).filter_by(decision="APPROVED").count() == 0
    assert db_session.query(HumanReview).filter_by(decision="PENDING").count() == 1
    assert db_session.query(ValidationResult).filter(ValidationResult.mean_error_m.isnot(None)).count() == 0

    # Export comparison bundle & round-trip verify zero PII!
    manifest = export_village_comparison_bundle(
        ds,
        cands,
        b1,
        evidence_segments=ev,
        seams=[SeamDiagnosticLine(1, vl.village_name_en, "Other", "PENDING", 0.0, 100.0, 0.0, "UNVERIFIED_NO_GCP", LineString([(450000, 2005000), (450000, 2005100)]))],
        output_root=tmp_path,
    )
    rep = validate_comparison_export(manifest)
    assert rep.passed is True
    assert rep.failed_checks == 0
    assert len(REQUIRED_COMPARISON_LAYERS) == 6
    for f_check in [manifest.kml_path, manifest.csv_validation_path, manifest.json_summary_path, *manifest.geojson_paths.values()]:
        txt = f_check.read_text(encoding="utf-8")
        assert secret_farmer not in txt
        assert secret_khata not in txt


def test_wgs84_reprojection_degeneracy_detection_and_export_reporting(tmp_path):
    """Valid UTM polygon that self-intersects in EPSG:4326 is flagged P0/UNRESOLVED & honestly tracked on export."""
    ctx, cand_base = _pair_ctx(41, "41", box(450000, 2005000, 450100, 2005100), box(450010, 2005000, 450110, 2005100))
    bowtie_wgs = Polygon([(74.5, 18.1), (74.501, 18.101), (74.501, 18.1), (74.5, 18.101), (74.5, 18.1)])
    assert not bowtie_wgs.is_valid
    cand_bad_wgs = LoadedCandidateParcel(**{**cand_base.__dict__, "geom_wgs84": bowtie_wgs})
    ev = [WmsEvidenceSegment(1, "ROAD_CORRIDOR", LineString([(450010, 2005000), (450110, 2005000)]), 0.90)]

    b = evaluate_village_per_parcel_validation(_ds([ctx]), {41: cand_bad_wgs}, evidence_segments=ev)
    rec = b.parcel_records[0]
    assert rec.is_valid_cand is True
    assert rec.validation_status == "UNRESOLVED"
    assert rec.priority_tier == "P0_CRITICAL"
    assert "WGS84_REPROJECTION_DEGENERACY" in rec.reason_codes

    manifest = export_village_comparison_bundle(_ds([ctx]), {41: cand_bad_wgs}, b, evidence_segments=ev, output_root=tmp_path)
    assert manifest.known_upstream_wgs84_invalid_counts["02_candidate_aligned_parcels"] == 1
    assert manifest.known_upstream_wgs84_invalid_counts["03_priority_review_parcels"] == 1
    rep = validate_comparison_export(manifest)
    assert rep.passed is True


def test_live_117_village_per_parcel_validation_and_exports():
    """Verify live 117-village / 51,922-parcel validation, PENDING review queue & verified comparison exports."""
    summary_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_5_validation_and_exports_summary.json"
    if not summary_path.exists():
        pytest.skip("Run run_phase5_5_validation_and_exports.py --workers 4 --persist --export --write-report-json first")

    data = json.loads(summary_path.read_text(encoding="utf-8"))
    assert data["total_villages_processed"] == 117
    assert data["totals"]["total_parcels"] == 51922
    assert data["totals"]["exports_succeeded"] == 117
    assert data["totals"]["exports_failed"] == 0
    assert data["totals"]["total_export_readback_failures"] == 0
    assert data["sqlite_unchanged"] is True
    assert data["mmkh_archive_unchanged"] is True

    with session_scope() as s:
        assert s.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0002_phase4_planar_topology"
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one()) == 51922
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE parcel_id IS NOT NULL")).scalar_one()) == 51922
        assert int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE validation_status='VERIFIED'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE mean_error_m IS NOT NULL OR indep_check_count > 0")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision <> 'PENDING'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE seam_id IS NOT NULL")).scalar_one()) == 75
