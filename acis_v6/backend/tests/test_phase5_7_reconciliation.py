"""Phase 5.7 Verification Suite: Multi-Version Reconciliation, Review Decisions & Exports."""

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

from app.alignment.comparison_exporter import SeamDiagnosticLine
from app.alignment.reconciliation import (
    compare_and_reconcile_village_versions,
    ensure_v2_proposals_in_pending_review,
    export_reconciled_review_bundle,
    record_human_review_decision,
    validate_reconciled_review_bundle,
)
from app.alignment.validator import LoadedCandidateParcel
from app.core.config import ACIS_V6_ROOT
from app.database.session import session_scope
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.models.admin_cadastral import District, Parcel, ParcelOwner, State, Taluka, Village
from app.models.governance import AuditLog, HumanReview, User, ValidationResult

_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _to_wgs(g):
    return shapely.transform(g, lambda xy: np.column_stack(_UTM_TO_WGS84.transform(xy[:, 0], xy[:, 1])))


def _ctx(pid: int, gat: str, poly: Polygon, *, vid: int = 1, vcode: str = "SYN57", vname: str = "Synth57") -> RawParcelContext:
    rw = _to_wgs(poly)
    return RawParcelContext(
        parcel_id=pid, village_id=vid, village_code=vcode, village_name_en=vname, village_name_mr=None,
        giscode=vcode, gat_no=gat, parcel_kind="SQLITE_GAT", geom_version_id=pid,
        source_hash=hashlib.sha256(rw.wkb).hexdigest(), source_dataset="SYN", source_feature_id=gat,
        source_crs_original="EPSG:32643", declared_crs_raw="EPSG:32643", interpreted_crs="EPSG:32643",
        stored_utm_epsg=32643, resolved_metric_epsg=32643, geom_wgs84=rw, geom_utm=poly,
        measured_area_sqm=float(poly.area), perimeter_m=float(poly.length), recorded_area_ha=round(poly.area / 10000.0, 4),
    )


def _cand(pid: int, gat: str, poly: Polygon, ver: int, *, wgs_override: Polygon | None = None, meta: dict | None = None) -> LoadedCandidateParcel:
    cw = wgs_override if wgs_override is not None else _to_wgs(poly)
    return LoadedCandidateParcel(
        parcel_id=pid, gat_no=gat, geom_version_id=1000 * ver + pid, version_no=ver,
        source_hash=hashlib.sha256(cw.wkb).hexdigest(), source_authority="AI_ALIGNED",
        solver_run_hash="r" * 64, geom_utm=poly, geom_wgs84=cw, metadata_json=meta or {},
    )


def _ds(ctxs, *, vid=1, vcode="SYN57", vname="Synth57") -> RawVillageDataset:
    return RawVillageDataset(
        village_id=vid, village_code=vcode, village_name_en=vname, village_name_mr=None,
        giscode=vcode, resolved_metric_epsg=32643, algorithm_version="v6_raw_geom_1.0",
        loaded_at_utc=datetime.now(timezone.utc), parcels=tuple(ctxs), rejected_records=(), summary={},
    )


def test_synthetic_three_way_version_comparison_and_export(tmp_path):
    """Raw vs v1 (WGS84 invalid) vs v2 (remediated) preserves 0.0m neighbor edge & passes PII-free export."""
    r1 = box(422400, 2002900, 422500, 2002950)
    r2 = box(422400, 2002950, 422500, 2003000)
    bowtie_wgs = Polygon([(74.5, 18.1), (74.501, 18.101), (74.501, 18.1), (74.5, 18.101), (74.5, 18.1)])
    v1_1, v1_2 = box(422410, 2002900, 422510, 2002950), box(422410, 2002950, 422510, 2003000)
    v2_1 = Polygon([(422410, 2002900), (422510, 2002900), (422510, 2002950.1), (422410, 2002950)])

    ds = _ds([_ctx(1, "1", r1), _ctx(2, "2", r2)])
    c1_map = {1: _cand(1, "1", v1_1, 1, wgs_override=bowtie_wgs), 2: _cand(2, "2", v1_2, 1)}
    # Neighbor 2 also updated along shared boundary in v2
    v2_2 = Polygon([(422410, 2002950), (422510, 2002950.1), (422510, 2003000), (422410, 2003000)])
    c2_map = {
        1: _cand(1, "1", v2_1, 2, meta={"max_vertex_shift_vs_v1_m": 0.1}),
        2: _cand(2, "2", v2_2, 2, meta={"max_vertex_shift_vs_v1_m": 0.1}),
    }

    bundle = compare_and_reconcile_village_versions(ds, c1_map, c2_map)
    assert len(bundle.v2_records) == 2
    by_p = {r.parcel_id: r for r in bundle.v2_records}
    assert by_p[1].recommended_action == "RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY"
    assert by_p[1].lost_neighbors_v2_vs_raw == 0
    assert by_p[1].v2_max_shared_edge_gap_m == 0.0
    assert by_p[1].review_status == "PENDING"

    manifest = export_reconciled_review_bundle(
        ds, c1_map, c2_map, bundle,
        seams=[SeamDiagnosticLine(1, "Synth57", "Other", "PENDING", 0.0, 50.0, 0.0, "UNVERIFIED_NO_GCP", LineString([(422400, 2002900), (422400, 2003000)]))],
        output_root=tmp_path,
    )
    rep = validate_reconciled_review_bundle(manifest)
    assert rep.passed is True
    assert rep.failed_checks == 0


def test_traceable_review_decision_workflow_roles_and_audit_log(db_session):
    """Only active authorized reviewers can transition PENDING -> APPROVED/REJECTED/GCP_PINNED with AuditLog."""
    st = State(state_code="94", state_name="RevState")
    db_session.add(st); db_session.flush()
    dt = District(state_id=st.state_id, district_code="94", district_name="RevDist")
    db_session.add(dt); db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="94", taluka_name="RevTaluka")
    db_session.add(tl); db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="94001", village_name_en="RevVill", giscode="94001")
    db_session.add(vl); db_session.flush()
    pr = Parcel(village_id=vl.village_id, gat_no="101", parcel_kind="SQLITE_GAT", plot_id_norm="")
    db_session.add(pr); db_session.flush()
    db_session.add(ParcelOwner(parcel_id=pr.parcel_id, holder_name="PII_SECRET_NAME", khata_no="555111", holder_order=1))

    vr = ValidationResult(village_id=vl.village_id, parcel_id=pr.parcel_id, validation_status="NEEDS_REVIEW")
    db_session.add(vr); db_session.flush()
    hr = HumanReview(val_id=vr.val_id, parcel_id=pr.parcel_id, decision="PENDING", reviewer_notes="{}")
    db_session.add(hr); db_session.flush()

    viewer = User(username="viewer_test", password_hash="x", role="viewer", is_active=True)
    eng = User(username="eng_test", password_hash="x", role="gis_engineer", is_active=True)
    db_session.add_all([viewer, eng]); db_session.flush()

    with pytest.raises(PermissionError):
        record_human_review_decision(db_session, review_id=hr.review_id, reviewer_user_id=viewer.user_id, decision="APPROVED")

    rec = record_human_review_decision(
        db_session, review_id=hr.review_id, reviewer_user_id=eng.user_id,
        decision="APPROVED", selected_version_no=2, notes="Verified v2 clearance",
    )
    assert rec.decision == "APPROVED"
    assert rec.selected_version_no == 2
    assert db_session.get(HumanReview, hr.review_id).decision == "APPROVED"
    assert db_session.query(AuditLog).filter_by(audit_id=rec.audit_log_id, action="PHASE_5_7_HUMAN_REVIEW_DECISION").count() == 1


def test_live_baramati_phase5_7_reconciliation_and_immutability():
    """Verify all 531 v2 proposals, 101 export bundles, 100% PENDING reviews, and zero RAW/v1 mutations."""
    p57_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_7_reconciliation_summary.json"
    if not p57_path.exists():
        pytest.skip("Run run_phase5_7_reconciliation.py --persist --export first")

    s57 = json.loads(p57_path.read_text(encoding="utf-8"))
    assert s57["villages_with_v2"] == 98
    assert s57["total_v2_proposals_reconciled"] == 531
    assert s57["exports_succeeded"] == 98
    assert s57["exports_failed"] == 0
    assert s57["total_export_readback_failures"] == 0
    assert s57["sqlite_unchanged"] is True
    assert s57["mmkh_archive_unchanged"] is True
    assert s57["db_counts_after"]["RAW_BHUNAKSHA"] == 51922
    assert s57["db_counts_after"]["CANDIDATE_ALIGNED_v1"] == 51922
    assert s57["db_counts_after"]["CANDIDATE_ALIGNED_v2"] == 531
    assert s57["db_counts_after"]["HUMAN_APPROVED"] == 0
    assert s57["db_counts_after"]["human_reviews_non_pending"] == 0
    assert s57["db_counts_after"]["v2_proposals_pending_in_human_reviews"] == 531
