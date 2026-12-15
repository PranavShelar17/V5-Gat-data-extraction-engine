"""Phase 4.9 Final Acceptance Suite: 117-Village Baseline Invariants, Rollback, Restart & Exports."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from geoalchemy2.elements import WKTElement
import numpy as np
from pyproj import Transformer
import pytest
import shapely
from shapely.geometry import box
from sqlalchemy import select, text

from app.core.config import ACIS_V6_ROOT, get_settings
from app.database.session import session_scope
from app.gis.adjacency import build_village_adjacency
from app.gis.geometry_quality import evaluate_village_geometry_quality
from app.gis.persistence import compute_village_run_hash, persist_village_phase4_bundle
from app.gis.planar_graph import build_village_planar_graph
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.gis.sliver_detector import detect_village_slivers
from app.gis.topology_issues import detect_village_topology_issues
from app.ingestion.base import compute_file_sha256
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village
from app.models.geometry_topology import ParcelGeometryVersion, PlanarEdge, PlanarVertex
from app.models.planar_topology_v4 import PlanarGraphRun

_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _synth_pair(bnds: tuple[float, float, float, float]):
    g_utm = box(*bnds)
    g_wgs = shapely.transform(
        g_utm,
        lambda coords: np.column_stack(_UTM_TO_WGS84.transform(coords[:, 0], coords[:, 1])),
    )
    return g_utm, g_wgs, hashlib.sha256(g_wgs.wkb).hexdigest()


def test_phase4_9_live_117_village_postgis_baseline_and_invariants():
    """Verify full 117-village & 307-seam baseline persisted cleanly in live acis_v6 with zero integrity violations."""
    with session_scope() as session:
        rev = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "0002_phase4_planar_topology"

        counts = {
            t: int(session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one())
            for t in (
                "villages",
                "parcels",
                "parcel_geometry_versions",
                "parcel_owners",
                "ingestion_rejections",
                "ground_control_points",
                "planar_graph_runs",
                "planar_vertices",
                "planar_edges",
                "parcel_face_relationships",
                "parcel_adjacencies",
                "geometry_quality_issues",
                "topology_issues",
                "village_seams",
                "village_seam_segments",
            )
        }
        assert counts["villages"] == 117
        sqlite_parcels = int(
            session.execute(text("SELECT COUNT(*) FROM parcels WHERE parcel_kind = 'SQLITE_GAT'")).scalar_one()
        )
        assert sqlite_parcels == 51922
        assert counts["parcel_owners"] == 247866
        assert counts["ingestion_rejections"] == 9
        survey_gcps = int(
            session.execute(
                text("SELECT COUNT(*) FROM ground_control_points WHERE source IN ('RTK_GNSS', 'SURVEY_RECORD')")
            ).scalar_one()
        )
        assert survey_gcps == 0
        assert counts["planar_graph_runs"] == 118
        assert counts["planar_vertices"] == 99875
        assert counts["planar_edges"] == 151460
        assert counts["parcel_face_relationships"] == 53270
        assert counts["parcel_adjacencies"] == 116335
        assert counts["geometry_quality_issues"] == 40176
        assert counts["topology_issues"] == 3167
        assert counts["village_seams"] == 307
        assert counts["village_seam_segments"] == 12924

        raw_cnt = int(
            session.execute(
                text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")
            ).scalar_one()
        )
        approved_cnt = int(
            session.execute(
                text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")
            ).scalar_one()
        )
        assert raw_cnt == 51922
        assert approved_cnt == 0

        # Zero failures, zero non-zero snaps, zero duplicate runs, zero FK/key anomalies
        assert (
            session.execute(
                text("SELECT COUNT(*) FROM planar_graph_runs WHERE status <> 'SUCCEEDED' OR snap_tolerance_m <> 0")
            ).scalar_one()
            == 0
        )
        assert (
            session.execute(
                text(
                    "SELECT COUNT(*) FROM ("
                    "  SELECT village_id FROM planar_graph_runs WHERE run_scope='VILLAGE' "
                    "  GROUP BY village_id HAVING COUNT(*) > 1"
                    ") t"
                )
            ).scalar_one()
            == 0
        )
        assert (
            session.execute(
                text("SELECT COUNT(*) FROM parcel_adjacencies WHERE parcel_a_id >= parcel_b_id")
            ).scalar_one()
            == 0
        )
        assert (
            session.execute(
                text(
                    "SELECT COUNT(*) FROM planar_edges pe JOIN villages v ON pe.village_id=v.village_id "
                    "WHERE v.village_name_en='Malegaon_Khurd' "
                    "AND pe.geom_utm && ST_MakeEnvelope(440000, 2000000, 455000, 2020000, 32643)"
                )
            ).scalar_one()
            == 614
        )


def test_phase4_9_transaction_rollback_and_failed_run_restart(db_session):
    """Acceptance Matrix Rows #14 & #15: simulated mid-village rollback leaves zero leakage; FAILED runs restart cleanly."""
    st = State(state_code="98", state_name="RollbackState")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="98", district_name="RollbackDist")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="98", taluka_name="RollbackTaluka")
    db_session.add(tl)
    db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="RB001", village_name_en="RollbackVillage", giscode="RB001")
    db_session.add(vl)
    db_session.flush()

    ctxs = []
    for gat, bnds in [("1", (450000, 2005000, 450100, 2005100)), ("2", (450100, 2005000, 450200, 2005100))]:
        g_utm, g_wgs, sh = _synth_pair(bnds)
        p = Parcel(
            village_id=vl.village_id,
            gat_no=gat,
            parcel_kind="SQLITE_GAT",
            plot_id_norm="",
            recorded_area_ha=Decimal("1.0000"),
        )
        db_session.add(p)
        db_session.flush()
        pgv = ParcelGeometryVersion(
            parcel_id=p.parcel_id,
            stage="RAW_BHUNAKSHA",
            version_no=1,
            is_current=True,
            geom_wgs84=WKTElement(g_wgs.wkt, srid=4326),
            geom_utm=WKTElement(g_utm.wkt, srid=32643),
            source_dataset="RB_TEST",
            source_feature_id=f"rb:{gat}",
            source_crs_original="EPSG:32643",
            target_utm_epsg=32643,
            area_sqm=Decimal("10000.0000"),
            is_valid_geom=True,
            source_authority="AUTHORITATIVE_VECTOR",
            source_hash=sh,
            validation_status="VALID",
            review_status="PENDING",
        )
        db_session.add(pgv)
        db_session.flush()
        ctxs.append(
            RawParcelContext(
                parcel_id=p.parcel_id,
                village_id=vl.village_id,
                village_code="RB001",
                village_name_en="RollbackVillage",
                village_name_mr="RollbackVillage",
                giscode="RB001",
                gat_no=gat,
                parcel_kind="SQLITE_GAT",
                geom_version_id=pgv.geom_version_id,
                source_hash=sh,
                source_dataset="RB_TEST",
                source_feature_id=f"rb:{gat}",
                source_crs_original="EPSG:32643",
                declared_crs_raw="EPSG:32643",
                interpreted_crs="EPSG:32643",
                stored_utm_epsg=32643,
                resolved_metric_epsg=32643,
                geom_wgs84=g_wgs,
                geom_utm=g_utm,
                measured_area_sqm=float(g_utm.area),
                perimeter_m=float(g_utm.length),
                recorded_area_ha=1.0,
            )
        )

    ds = RawVillageDataset(
        village_id=vl.village_id,
        village_code="RB001",
        village_name_en="RollbackVillage",
        village_name_mr="RollbackVillage",
        giscode="RB001",
        resolved_metric_epsg=32643,
        algorithm_version="test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=(),
        summary={},
    )
    q = evaluate_village_geometry_quality(ds)
    g = build_village_planar_graph(ds)
    adj = build_village_adjacency(g)
    top = detect_village_topology_issues(ds, g, adj)
    slv = detect_village_slivers(ds, adjacency=adj, topology_report=top)

    # 1. Simulate mid-transaction failure -> 100% rollback
    sp = db_session.begin_nested()
    try:
        persist_village_phase4_bundle(db_session, ds, quality=q, graph=g, adjacency=adj, topology=top, sliver=slv)
        raise RuntimeError("Simulated mid-village failure")
    except RuntimeError:
        sp.rollback()

    assert db_session.execute(select(PlanarGraphRun).where(PlanarGraphRun.village_id == vl.village_id)).all() == []
    assert db_session.execute(select(PlanarVertex).where(PlanarVertex.village_id == vl.village_id)).all() == []
    assert db_session.execute(select(PlanarEdge).where(PlanarEdge.village_id == vl.village_id)).all() == []

    # 2. Simulate stale FAILED attempt -> restart replaces FAILED cleanly with SUCCEEDED, then reuses
    r_hash = compute_village_run_hash(ds, q, g, adj, top, slv)
    stale = PlanarGraphRun(
        village_id=vl.village_id,
        run_scope="VILLAGE",
        source_stage="RAW_BHUNAKSHA",
        metric_epsg=32643,
        snap_tolerance_m=Decimal("0.000000"),
        algorithm_version="v6_phase4_persistence_1.0",
        run_hash=r_hash,
        status="FAILED",
    )
    db_session.add(stale)
    db_session.flush()
    stale_id = stale.run_id

    res_recover = persist_village_phase4_bundle(
        db_session, ds, quality=q, graph=g, adjacency=adj, topology=top, sliver=slv
    )
    assert res_recover.reused_existing is False
    assert res_recover.run_id != stale_id

    res_rerun = persist_village_phase4_bundle(
        db_session, ds, quality=q, graph=g, adjacency=adj, topology=top, sliver=slv
    )
    assert res_rerun.reused_existing is True
    assert res_rerun.run_id == res_recover.run_id


def test_phase4_9_benchmark_artifacts_and_sqlite_checksum():
    """Verify persisted benchmark reports, 10 priority exports, and unchanged SQLite checksum."""
    sqlite_path = get_settings().resolved_legacy_sqlite_path()
    assert compute_file_sha256(sqlite_path).upper() == (
        "1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437"
    )

    bench_json = ACIS_V6_ROOT / "data" / "reports" / "phase4_9_baramati_117_benchmark.json"
    villages_csv = ACIS_V6_ROOT / "data" / "reports" / "phase4_9_baramati_117_villages.csv"
    seams_csv = ACIS_V6_ROOT / "data" / "reports" / "phase4_9_baramati_seams.csv"
    assert bench_json.exists() and villages_csv.exists() and seams_csv.exists()

    data = json.loads(bench_json.read_text(encoding="utf-8"))
    assert data["sqlite_unchanged"] is True
    assert data["aggregates"]["villages_succeeded"] == 117
    assert data["aggregates"]["villages_failed"] == 0
    assert data["aggregates"]["total_parcels"] == 51922
    assert data["idempotency"]["pass2_reused_verified"] == 117
    assert data["idempotency"]["mismatches"] == []
    assert data["integrity_checks"]["all_invariants_zero"] is True
    assert len(data["export_validations"]) == 10
    assert all(ev["passed"] is True and ev["failed_checks"] == 0 for ev in data["export_validations"])
