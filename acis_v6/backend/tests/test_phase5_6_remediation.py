"""Phase 5.6 Verification Suite: P0/P1 Investigation & Non-Destructive Candidate Remediation."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

import numpy as np
from pyproj import Transformer
import pytest
import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from sqlalchemy import text

from app.alignment.candidate_validation import WmsEvidenceSegment
from app.alignment.remediation import (
    persist_remediated_candidate_versions,
    remediate_wgs84_degeneracies_for_village,
)
from app.alignment.validator import (
    LoadedCandidateParcel,
    evaluate_village_per_parcel_validation,
    load_candidate_parcels_for_village,
)
from app.core.config import ACIS_V6_ROOT
from app.database.session import session_scope
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village

_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _to_wgs(g):
    return shapely.transform(g, lambda xy: np.column_stack(_UTM_TO_WGS84.transform(xy[:, 0], xy[:, 1])))


def _make_pair(pid: int, gat: str, raw_p: Polygon, cand_p: Polygon, *, vid: int = 1, vcode: str = "SYN56", vname: str = "Synth56"):
    rw, cw = _to_wgs(raw_p), _to_wgs(cand_p)
    ctx = RawParcelContext(
        parcel_id=pid, village_id=vid, village_code=vcode, village_name_en=vname, village_name_mr=None,
        giscode=vcode, gat_no=gat, parcel_kind="SQLITE_GAT", geom_version_id=pid,
        source_hash=hashlib.sha256(rw.wkb).hexdigest(), source_dataset="SYN", source_feature_id=gat,
        source_crs_original="EPSG:32643", declared_crs_raw="EPSG:32643", interpreted_crs="EPSG:32643",
        stored_utm_epsg=32643, resolved_metric_epsg=32643, geom_wgs84=rw, geom_utm=raw_p,
        measured_area_sqm=float(raw_p.area), perimeter_m=float(raw_p.length), recorded_area_ha=round(raw_p.area / 10000.0, 4),
    )
    cand = LoadedCandidateParcel(
        parcel_id=pid, gat_no=gat, geom_version_id=2000 + pid, version_no=1,
        source_hash=hashlib.sha256(cw.wkb).hexdigest(), source_authority="AI_ALIGNED",
        solver_run_hash="s" * 64, geom_utm=cand_p, geom_wgs84=cw, metadata_json={},
    )
    return ctx, cand


def _ds(ctxs, *, vid=1, vcode="SYN56", vname="Synth56"):
    return RawVillageDataset(
        village_id=vid, village_code=vcode, village_name_en=vname, village_name_mr=None,
        giscode=vcode, resolved_metric_epsg=32643, algorithm_version="v6_raw_geom_1.0",
        loaded_at_utc=datetime.now(timezone.utc), parcels=tuple(ctxs), rejected_records=(), summary={},
    )


def test_synthetic_wgs84_degeneracy_shared_vertex_remediation():
    """Shared-vertex hairline pinch (< 1e-9m) is fixed cleanly across both neighbors with 0.0m gap."""
    eps = 1e-9
    p1 = Polygon([(422400.0, 2002900.0), (422500.0, 2002900.0), (422500.0, 2002950.0), (422496.0, 2002950.0), (422496.0, 2002911.0), (422496.0 - eps, 2002930.0), (422400.0, 2002950.0)])
    p2 = Polygon([(422400.0, 2002950.0), (422496.0 - eps, 2002930.0), (422496.0, 2002911.0), (422496.0, 2002950.0), (422496.0, 2002990.0), (422400.0, 2002990.0)])
    assert p1.is_valid and p2.is_valid
    assert shapely.minimum_clearance(p1) < 0.05

    c1, k1 = _make_pair(1, "1", box(422400, 2002900, 422500, 2002950), p1)
    c2, k2 = _make_pair(2, "2", box(422400, 2002950, 422500, 2002990), p2)
    res = remediate_wgs84_degeneracies_for_village(_ds([c1, c2]), {1: k1, 2: k2})
    assert len(res.unremediated_degenerate_pids) == 0
    assert len(res.remediated_parcels) == 2
    by_pid = {r.parcel_id: r for r in res.remediated_parcels}
    assert by_pid[1].after_utm_valid and by_pid[1].after_wgs84_valid
    assert by_pid[2].after_utm_valid and by_pid[2].after_wgs84_valid
    assert by_pid[1].after_utm_clearance_m >= 0.05
    assert by_pid[2].after_utm_clearance_m >= 0.05
    # Adjacent neighbors remain edge-locked with zero overlap
    assert by_pid[1].geom_utm.intersection(by_pid[2].geom_utm).area == pytest.approx(0.0, abs=1e-6)
    assert by_pid[1].geom_utm.touches(by_pid[2].geom_utm)


def test_pre_existing_overlap_expansion_vs_new_overlap_induced():
    """Validator separates newly induced overlaps from pre-existing BhuNaksha duplicate expansions."""
    ev = [WmsEvidenceSegment(1, "ROAD_CORRIDOR", LineString([(450000, 2005000), (450200, 2005000)]), 0.90)]
    # Case 1: Pre-existing 100 m2 overlap expands to 120 m2
    c1, k1 = _make_pair(10, "10", box(450000, 2005000, 450100, 2005100), box(450000, 2005000, 450110, 2005100))
    c2, k2 = _make_pair(11, "11", box(450090, 2005000, 450190, 2005100), box(450098, 2005000, 450198, 2005100))
    b_pre = evaluate_village_per_parcel_validation(_ds([c1, c2]), {10: k1, 11: k2}, evidence_segments=ev)
    assert all("PRE_EXISTING_OVERLAP_EXPANSION" in r.reason_codes for r in b_pre.parcel_records)
    assert all("NEW_OVERLAP_INDUCED" not in r.reason_codes for r in b_pre.parcel_records)
    assert all(r.priority_tier == "P0_CRITICAL" for r in b_pre.parcel_records)


def test_remediation_db_version_isolation_and_idempotency(db_session):
    """Persisting version_no=2 leaves RAW_BHUNAKSHA & version_no=1 intact, PENDING-only, and idempotent."""
    st = State(state_code="95", state_name="RemState")
    db_session.add(st); db_session.flush()
    dt = District(state_id=st.state_id, district_code="95", district_name="RemDist")
    db_session.add(dt); db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="95", taluka_name="RemTaluka")
    db_session.add(tl); db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="95001", village_name_en="RemTest", giscode="95001")
    db_session.add(vl); db_session.flush()

    eps = 1e-9
    p1 = Polygon([(422400.0, 2002900.0), (422500.0, 2002900.0), (422500.0, 2002950.0), (422496.0, 2002950.0), (422496.0, 2002911.0), (422496.0 - eps, 2002930.0), (422400.0, 2002950.0)])
    p2 = Polygon([(422400.0, 2002950.0), (422496.0 - eps, 2002930.0), (422496.0, 2002911.0), (422496.0, 2002950.0), (422496.0, 2002990.0), (422400.0, 2002990.0)])
    ctxs, cands = [], {}
    for gno, rg, cg in [("1", box(422400, 2002900, 422500, 2002950), p1), ("2", box(422400, 2002950, 422500, 2002990), p2)]:
        pr = Parcel(village_id=vl.village_id, gat_no=gno, parcel_kind="SQLITE_GAT", plot_id_norm="")
        db_session.add(pr); db_session.flush()
        c_t, k_t = _make_pair(pr.parcel_id, gno, rg, cg, vid=vl.village_id, vcode=vl.village_code, vname=vl.village_name_en)
        for stg, auth, gm_w, gm_u, cur, sh in [
            ("RAW_BHUNAKSHA", "AUTHORITATIVE_VECTOR", c_t.geom_wgs84, c_t.geom_utm, True, c_t.source_hash),
            ("CANDIDATE_ALIGNED", "AI_ALIGNED", k_t.geom_wgs84, k_t.geom_utm, False, k_t.source_hash),
        ]:
            db_session.execute(
                text(
                    "INSERT INTO parcel_geometry_versions (parcel_id, stage, version_no, is_current, geom_wgs84, geom_utm, "
                    "source_dataset, source_crs_original, target_utm_epsg, area_sqm, is_valid_geom, source_authority, source_hash, validation_status, review_status, created_at) "
                    "VALUES (:pid, :stg, 1, :cur, ST_GeomFromText(:wgs, 4326), ST_GeomFromText(:utm, 32643), 'T', 'EPSG:32643', 32643, :ar, TRUE, :au, :sh, 'UNVALIDATED', 'PENDING', NOW())"
                ),
                {"pid": pr.parcel_id, "stg": stg, "cur": cur, "wgs": MultiPolygon([gm_w]).wkt, "utm": MultiPolygon([gm_u]).wkt, "ar": gm_u.area, "au": auth, "sh": sh},
            )
        db_session.flush()
        rv_id = int(db_session.execute(text("SELECT geom_version_id FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='RAW_BHUNAKSHA'"), {"p": pr.parcel_id}).scalar_one())
        cv_id = int(db_session.execute(text("SELECT geom_version_id FROM parcel_geometry_versions WHERE parcel_id=:p AND stage='CANDIDATE_ALIGNED' AND version_no=1"), {"p": pr.parcel_id}).scalar_one())
        ctxs.append(RawParcelContext(**{**c_t.__dict__, "geom_version_id": rv_id}))
        cands[pr.parcel_id] = LoadedCandidateParcel(**{**k_t.__dict__, "geom_version_id": cv_id})

    res = remediate_wgs84_degeneracies_for_village(_ds(ctxs, vid=vl.village_id, vcode=vl.village_code, vname=vl.village_name_en), cands)
    s1 = persist_remediated_candidate_versions(db_session, res)
    assert s1.versions_inserted == 2
    s2 = persist_remediated_candidate_versions(db_session, res)
    assert s2.reused_existing is True and s2.versions_inserted == 0

    latest = load_candidate_parcels_for_village(db_session, vl.village_id, stage="CANDIDATE_ALIGNED")
    assert all(c.version_no == 2 and c.geom_wgs84.is_valid for c in latest.values())
    v1_only = load_candidate_parcels_for_village(db_session, vl.village_id, stage="CANDIDATE_ALIGNED", version_no=1)
    assert all(c.version_no == 1 for c in v1_only.values())


def test_live_baramati_phase5_6_remediation_and_immutability():
    """Verify live 117-village Phase 5.6 remediation, v1/RAW immutability, and 0 WGS84 degeneracies."""
    p56_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_6_remediation_summary.json"
    p55_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_5_validation_and_exports_summary.json"
    if not p56_path.exists():
        pytest.skip("Run run_phase5_6_remediation.py --persist first")

    s56 = json.loads(p56_path.read_text(encoding="utf-8"))
    s55 = json.loads(p55_path.read_text(encoding="utf-8"))
    assert s56["total_remediated_parcels"] == 531
    assert s56["db_counts_after"]["CANDIDATE_ALIGNED_v2_invalid_any_crs"] == 0
    assert s56["sqlite_unchanged"] is True
    assert s56["mmkh_archive_unchanged"] is True

    assert s55["totals"]["exports_succeeded"] == 117
    assert s55["totals"]["exports_failed"] == 0
    assert s55["totals"]["total_export_readback_failures"] == 0
    assert s55["global_status_counts"].get("UNRESOLVED", 0) == 0
    assert s55["global_reason_counts"].get("WGS84_REPROJECTION_DEGENERACY", 0) == 0
    assert s55["global_reason_counts"].get("NEW_OVERLAP_INDUCED", 0) == 0
    assert s55["global_reason_counts"].get("PRE_EXISTING_OVERLAP_EXPANSION", 0) == 148

    with session_scope() as s:
        assert s.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0002_phase4_planar_topology"
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one()) == 51922
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=1")).scalar_one()) == 51922
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=2")).scalar_one()) == 531
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=2 AND (NOT ST_IsValid(geom_utm) OR NOT ST_IsValid(geom_wgs84))")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE validation_status='VERIFIED'")).scalar_one()) == 0
        assert int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision <> 'PENDING'")).scalar_one()) == 0
