"""Phase 4.8 Verification Suite: Reversible Migration, Persistence Idempotency & Multi-Format Exporters."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from alembic import command
from alembic.config import Config
from geoalchemy2.elements import WKTElement
import numpy as np
import pyogrio
from pyproj import Transformer
import pytest
import shapely
from shapely.geometry import box
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.database.session import build_engine, session_scope
from app.gis.adjacency import build_village_adjacency
from app.gis.exporters import (
    REQUIRED_TEN_LAYERS,
    export_village_review_bundle,
    validate_exported_outputs,
)
from app.gis.geometry_quality import evaluate_village_geometry_quality
from app.gis.persistence import persist_taluka_seams, persist_village_phase4_bundle
from app.gis.planar_graph import build_village_planar_graph
from app.gis.raw_geometry import (
    RawParcelContext,
    RawVillageDataset,
    RejectedRawRecord,
    load_village_raw_parcels,
)
from app.gis.sliver_detector import detect_village_slivers
from app.gis.topology_issues import detect_village_topology_issues
from app.gis.village_seams import analyze_taluka_seams, analyze_village_seam, build_village_border_bundle
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village
from app.models.geometry_topology import ParcelGeometryVersion, PlanarEdge, PlanarVertex
from app.models.governance import VillageSeam
from app.models.planar_topology_v4 import (
    GeometryQualityIssueRow,
    ParcelAdjacencyRow,
    ParcelFaceRelationshipRow,
    PlanarGraphRun,
    TopologyIssueRow,
    VillageSeamSegmentRow,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
_UTM_TO_WGS84 = Transformer.from_crs(32643, 4326, always_xy=True)


def _geom_pair(bnds: tuple[float, float, float, float]):
    g_utm = box(*bnds)
    g_wgs = shapely.transform(
        g_utm,
        lambda coords: np.column_stack(_UTM_TO_WGS84.transform(coords[:, 0], coords[:, 1])),
    )
    return g_utm, g_wgs, hashlib.sha256(g_wgs.wkb).hexdigest()


def test_isolated_migration_upgrade_and_downgrade_cycle():
    """Verify 0002_phase4_planar_topology cleanly upgrades, preserves Phase 3 data on downgrade, and re-upgrades."""
    mig_db = "acis_v6_phase4_8_migtest"
    settings = get_settings()
    admin_engine = build_engine(settings.build_database_url("postgres"))
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": mig_db}
        ).scalar_one_or_none()
        if exists:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": mig_db},
            )
            conn.execute(text(f'DROP DATABASE "{mig_db}"'))
        conn.execute(text(f'CREATE DATABASE "{mig_db}"'))
    admin_engine.dispose()

    mig_url = settings.build_database_url(mig_db)
    eng = build_engine(mig_url)
    try:
        with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis_topology"))
            conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))

        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("path_separator", "os")
        cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        cfg.set_main_option("sqlalchemy.url", mig_url)

        # 1. Start cleanly at Phase 3 base revision 89a5bd3ca9f4
        command.upgrade(cfg, "89a5bd3ca9f4")

        # Insert sentinel Phase 3 RAW_BHUNAKSHA record to ensure rollback preserves existing records
        g_utm, g_wgs, sh = _geom_pair((450000, 2005000, 450100, 2005100))
        with eng.begin() as conn:
            conn.execute(text("INSERT INTO states (state_code, state_name, default_utm_epsg) VALUES ('27', 'Maharashtra', 32643)"))
            conn.execute(
                text(
                    "INSERT INTO districts (state_id, district_code, district_name) "
                    "SELECT state_id, '27', 'Pune' FROM states WHERE state_code='27'"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO talukas (district_id, taluka_code, taluka_name, category) "
                    "SELECT district_id, '13', 'Baramati', 'Rural' FROM districts WHERE district_code='27'"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO villages (taluka_id, village_code, village_name_en, giscode, utm_epsg, processing_status) "
                    "SELECT taluka_id, 'MIG001', 'MigTestVillage', 'MIG_001', 32643, 'RAW_IMPORTED' FROM talukas WHERE taluka_code='13'"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO parcels (village_id, gat_no, parcel_kind, plot_id_norm, is_active) "
                    "SELECT village_id, '101', 'SQLITE_GAT', '', true FROM villages WHERE village_code='MIG001'"
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO parcel_geometry_versions (
                        parcel_id, stage, version_no, is_current, geom_wgs84, geom_utm,
                        source_dataset, source_crs_original, target_utm_epsg, area_sqm,
                        is_valid_geom, source_authority, source_hash, validation_status, review_status
                    )
                    SELECT parcel_id, 'RAW_BHUNAKSHA', 1, true,
                           ST_GeomFromText(:wgs, 4326), ST_GeomFromText(:utm, 32643),
                           'MIG_TEST', 'EPSG:32643', 32643, 10000.0,
                           true, 'AUTHORITATIVE_VECTOR', :sh, 'VALID', 'PENDING'
                    FROM parcels WHERE gat_no='101'
                    """
                ),
                {"wgs": g_wgs.wkt, "utm": g_utm.wkt, "sh": sh},
            )

        # 2. Upgrade to Phase 4 head
        command.upgrade(cfg, "head")
        insp = inspect(eng)
        tables_up = set(insp.get_table_names(schema="public"))
        expected_v4 = {
            "planar_graph_runs",
            "parcel_face_relationships",
            "parcel_adjacencies",
            "geometry_quality_issues",
            "topology_issues",
            "village_seam_segments",
        }
        assert expected_v4.issubset(tables_up)
        pv_cols_up = {c["name"] for c in insp.get_columns("planar_vertices")}
        assert {"graph_run_id", "coord_key", "incident_parcel_count", "is_high_degree_suspect"}.issubset(pv_cols_up)

        with eng.connect() as conn:
            rev_up = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            cnt_up = conn.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one()
            gist_up = conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname='public' AND indexdef ILIKE '%USING gist%'")
            ).scalars().all()
        assert rev_up == "0002_phase4_planar_topology"
        assert cnt_up == 1
        assert "idx_topology_issues_issue_geom_utm" in gist_up
        assert "idx_geometry_quality_issues_issue_geom_utm" in gist_up

        # 3. Downgrade cleanly back to Phase 3 revision 89a5bd3ca9f4
        command.downgrade(cfg, "89a5bd3ca9f4")
        insp_down = inspect(eng)
        tables_down = set(insp_down.get_table_names(schema="public"))
        assert expected_v4.isdisjoint(tables_down)
        pv_cols_down = {c["name"] for c in insp_down.get_columns("planar_vertices")}
        assert "graph_run_id" not in pv_cols_down

        with eng.connect() as conn:
            rev_down = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            cnt_down = conn.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one()
        assert rev_down == "89a5bd3ca9f4"
        assert cnt_down == 1

        # 4. Re-upgrade cleanly to verify repeated migration idempotency
        command.upgrade(cfg, "head")
        with eng.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0002_phase4_planar_topology"
    finally:
        eng.dispose()
        cleanup_engine = build_engine(settings.build_database_url("postgres"))
        with cleanup_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": mig_db},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{mig_db}"'))
        cleanup_engine.dispose()


def _insert_synth_village_in_db(
    db_session,
    taluka_id: int,
    vcode: str,
    vname: str,
    specs: list[tuple[str, tuple[float, float, float, float]]],
    *,
    rejected: tuple[RejectedRawRecord, ...] = (),
) -> RawVillageDataset:
    v = Village(taluka_id=taluka_id, village_code=vcode, village_name_en=vname, giscode=vcode)
    db_session.add(v)
    db_session.flush()

    ctxs: list[RawParcelContext] = []
    for idx, (gat, bnds) in enumerate(specs, start=1):
        g_utm, g_wgs, sh = _geom_pair(bnds)
        p = Parcel(
            village_id=v.village_id,
            gat_no=gat,
            parcel_kind="SQLITE_GAT",
            plot_id_norm="",
            recorded_area_ha=Decimal(str(round(g_utm.area / 10000.0, 4))),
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
            source_dataset="SYNTH_TEST",
            source_feature_id=f"{vcode}:{gat}",
            source_crs_original="EPSG:32643",
            target_utm_epsg=32643,
            area_sqm=Decimal(str(round(g_utm.area, 4))),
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
                village_id=v.village_id,
                village_code=vcode,
                village_name_en=vname,
                village_name_mr=vname,
                giscode=vcode,
                gat_no=gat,
                parcel_kind="SQLITE_GAT",
                geom_version_id=pgv.geom_version_id,
                source_hash=sh,
                source_dataset="SYNTH_TEST",
                source_feature_id=f"{vcode}:{gat}",
                source_crs_original="EPSG:32643",
                declared_crs_raw="EPSG:32643",
                interpreted_crs="EPSG:32643",
                stored_utm_epsg=32643,
                resolved_metric_epsg=32643,
                geom_wgs84=g_wgs,
                geom_utm=g_utm,
                measured_area_sqm=float(g_utm.area),
                perimeter_m=float(g_utm.length),
                recorded_area_ha=float(g_utm.area) / 10000.0,
            )
        )

    return RawVillageDataset(
        village_id=v.village_id,
        village_code=vcode,
        village_name_en=vname,
        village_name_mr=vname,
        giscode=vcode,
        resolved_metric_epsg=32643,
        algorithm_version="raw_test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=rejected,
        summary={"accepted_parcel_count": len(ctxs)},
    )


def test_phase4_persistence_idempotency_fk_and_lineage_protection(db_session):
    """Verify idempotent persistence, FK checks, M:N face links, seams, and zero alteration to RAW_BHUNAKSHA."""
    st = State(state_code="99", state_name="TestState")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="99", district_name="TestDistrict")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="99", taluka_name="TestTaluka")
    db_session.add(tl)
    db_session.flush()

    # Build two touching + partially overlapping villages producing shared edges, overlap face, sliver, and seam conflict
    ds_a = _insert_synth_village_in_db(
        db_session,
        tl.taluka_id,
        "SYN_A",
        "SynthAlpha",
        [
            ("1", (450000, 2005000, 450100, 2005100)),
            ("2", (450100, 2005000, 450200, 2005100)),
            ("3", (450080, 2005080, 450130, 2005130)),  # overlaps Gat 1 & 2
            ("4", (450000, 2005100, 450100, 2005101)),  # narrow 1m x 100m sliver strip
        ],
    )
    ds_b = _insert_synth_village_in_db(
        db_session,
        tl.taluka_id,
        "SYN_B",
        "SynthBeta",
        [
            ("10", (450200, 2005000, 450300, 2005100)),  # clean shared seam with SynthAlpha Gat 2
            ("11", (450185, 2005080, 450230, 2005115)),  # seam overlap with SynthAlpha Gat 2
        ],
    )

    q_a = evaluate_village_geometry_quality(ds_a)
    g_a = build_village_planar_graph(ds_a)
    adj_a = build_village_adjacency(g_a)
    top_a = detect_village_topology_issues(ds_a, g_a, adj_a)
    sliv_a = detect_village_slivers(ds_a, adjacency=adj_a, topology_report=top_a)

    # First persistence run
    res1 = persist_village_phase4_bundle(
        db_session,
        ds_a,
        quality=q_a,
        graph=g_a,
        adjacency=adj_a,
        topology=top_a,
        sliver=sliv_a,
        runtime_sec=0.25,
    )
    assert res1.reused_existing is False
    assert res1.vertices_written > 0
    assert res1.edges_written > 0
    assert res1.face_links_written > 0
    assert res1.adjacencies_written > 0
    assert res1.topology_issues_written > 0

    # Verify M:N OVERLAP_FACE linkage and zero HUMAN_APPROVED promotion
    overlap_links = db_session.execute(
        select(ParcelFaceRelationshipRow).where(
            ParcelFaceRelationshipRow.graph_run_id == res1.run_id,
            ParcelFaceRelationshipRow.face_role == "OVERLAP_FACE",
        )
    ).scalars().all()
    assert len(overlap_links) >= 2

    approved_rows = db_session.execute(
        select(ParcelGeometryVersion).where(ParcelGeometryVersion.stage == "HUMAN_APPROVED")
    ).scalars().all()
    assert len(approved_rows) == 0

    # Second identical persistence run must reuse existing cleanly with zero duplicate rows
    res2 = persist_village_phase4_bundle(
        db_session,
        ds_a,
        quality=q_a,
        graph=g_a,
        adjacency=adj_a,
        topology=top_a,
        sliver=sliv_a,
    )
    assert res2.reused_existing is True
    assert res2.run_id == res1.run_id
    assert res2.run_hash == res1.run_hash
    assert res2.vertices_written == 0
    assert res2.edges_written == 0

    # Persist SynthB + Taluka Seam report twice to verify seam upsert & segment idempotency
    g_b = build_village_planar_graph(ds_b)
    adj_b = build_village_adjacency(g_b)
    b_a = build_village_border_bundle(ds_a, g_a, adj_a)
    b_b = build_village_border_bundle(ds_b, g_b, adj_b)
    seam_rep = analyze_taluka_seams([b_a, b_b])
    assert seam_rep.candidate_pair_count == 1

    s1 = persist_taluka_seams(db_session, seam_rep)
    assert s1.reused_existing is False
    assert s1.seams_upserted == 1
    assert s1.segments_written >= 1

    s2 = persist_taluka_seams(db_session, seam_rep)
    assert s2.reused_existing is True
    assert s2.run_id == s1.run_id
    assert s2.seams_upserted == 0
    assert s2.segments_written == 0

    # Foreign-key integrity check using savepoint
    import uuid

    sp = db_session.begin_nested()
    bad_issue = TopologyIssueRow(
        village_id=ds_a.village_id,
        graph_run_id=uuid.uuid4(),
        issue_domain="OVERLAP",
        issue_type="INTERNAL_OVERLAP",
        severity="HIGH",
        area_sqm=Decimal("10.0000"),
        perimeter_m=Decimal("10.0000"),
        detection_method="SYNTHETIC_FK_TEST",
        algorithm_version="test",
        diagnostic_msg="fk constraint verification",
        recommended_action="NONE",
        issue_hash="deadbeef",
    )
    db_session.add(bad_issue)
    with pytest.raises(IntegrityError):
        db_session.flush()
    sp.rollback()


def test_phase4_exporters_and_roundtrip_validation_all_10_layers(tmp_path):
    """Verify multi-format export & full read-back validation across all 10 required GIS layers."""
    # Construct enclosed-ring parcels forming 1 central enclosed gap + 1 overlap + 1 sliver + 1 seam + 1 rejection
    specs = [
        ("1", (450000, 2005000, 450100, 2005050)),  # bottom
        ("2", (450000, 2005080, 450100, 2005130)),  # top
        ("3", (450000, 2005050, 450030, 2005080)),  # left wall (leaves central enclosed gap 450030..450070, 2005050..2005080)
        ("4", (450070, 2005050, 450100, 2005080)),  # right wall
        ("5", (450080, 2005000, 450120, 2005040)),  # overlaps Gat 1
        ("6", (450100, 2005050, 450200, 2005051.5)),  # narrow 1.5m x 100m sliver strip
    ]
    ctxs = []
    for idx, (gat, bnds) in enumerate(specs, start=1):
        g_utm, g_wgs, sh = _geom_pair(bnds)
        ctxs.append(
            RawParcelContext(
                parcel_id=idx,
                village_id=701,
                village_code="EXP001",
                village_name_en="ExportTestVillage",
                village_name_mr="ExportTestVillage",
                giscode="EXP001",
                gat_no=gat,
                parcel_kind="SQLITE_GAT",
                geom_version_id=idx * 100,
                source_hash=sh,
                source_dataset="EXP_TEST",
                source_feature_id=f"exp:{gat}",
                source_crs_original="EPSG:32643",
                declared_crs_raw="EPSG:32643",
                interpreted_crs="EPSG:32643",
                stored_utm_epsg=32643,
                resolved_metric_epsg=32643,
                geom_wgs84=g_wgs,
                geom_utm=g_utm,
                measured_area_sqm=float(g_utm.area),
                perimeter_m=float(g_utm.length),
                recorded_area_ha=float(g_utm.area) / 10000.0,
            )
        )
    rej = (
        RejectedRawRecord(
            rejection_id=9001,
            batch_id="b-9001",
            source_feature_ref="exp:999",
            village_ref="EXP001",
            gat_ref="999",
            reason_code="SELF_INTERSECTION",
            reason_detail="Self-intersection at or near point [74.5271 18.1338]",
            raw_wkt_excerpt=None,
        ),
    )
    ds_a = RawVillageDataset(
        village_id=701,
        village_code="EXP001",
        village_name_en="ExportTestVillage",
        village_name_mr="ExportTestVillage",
        giscode="EXP001",
        resolved_metric_epsg=32643,
        algorithm_version="test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=rej,
        summary={},
    )
    # Neighbor along x=450200
    nb_utm, nb_wgs, nb_sh = _geom_pair((450200, 2005000, 450280, 2005100))
    ds_b = RawVillageDataset(
        village_id=702,
        village_code="EXP002",
        village_name_en="NeighborTestVillage",
        village_name_mr="NeighborTestVillage",
        giscode="EXP002",
        resolved_metric_epsg=32643,
        algorithm_version="test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=(
            RawParcelContext(
                parcel_id=99,
                village_id=702,
                village_code="EXP002",
                village_name_en="NeighborTestVillage",
                village_name_mr="NeighborTestVillage",
                giscode="EXP002",
                gat_no="20",
                parcel_kind="SQLITE_GAT",
                geom_version_id=9900,
                source_hash=nb_sh,
                source_dataset="EXP_TEST",
                source_feature_id="exp:20",
                source_crs_original="EPSG:32643",
                declared_crs_raw="EPSG:32643",
                interpreted_crs="EPSG:32643",
                stored_utm_epsg=32643,
                resolved_metric_epsg=32643,
                geom_wgs84=nb_wgs,
                geom_utm=nb_utm,
                measured_area_sqm=float(nb_utm.area),
                perimeter_m=float(nb_utm.length),
                recorded_area_ha=float(nb_utm.area) / 10000.0,
            ),
        ),
        rejected_records=(),
        summary={},
    )

    q_a = evaluate_village_geometry_quality(ds_a)
    g_a = build_village_planar_graph(ds_a)
    adj_a = build_village_adjacency(g_a)
    top_a = detect_village_topology_issues(ds_a, g_a, adj_a)
    sliv_a = detect_village_slivers(ds_a, adjacency=adj_a, topology_report=top_a)

    g_b = build_village_planar_graph(ds_b)
    adj_b = build_village_adjacency(g_b)
    seam_ab = analyze_village_seam(
        build_village_border_bundle(ds_a, g_a, adj_a),
        build_village_border_bundle(ds_b, g_b, adj_b),
    )

    manifest = export_village_review_bundle(
        ds_a,
        quality=q_a,
        graph=g_a,
        adjacency=adj_a,
        topology=top_a,
        sliver=sliv_a,
        seams=[seam_ab],
        output_root=tmp_path,
    )
    report = validate_exported_outputs(manifest)
    assert report.passed is True
    assert report.failed_checks == 0

    gpkg_layers = {str(r[0]) for r in pyogrio.list_layers(manifest.gpkg_path)}
    assert gpkg_layers == set(REQUIRED_TEN_LAYERS)
    assert manifest.expected_counts["06_internal_gaps"] >= 1
    assert manifest.expected_counts["07_overlaps"] >= 1
    assert manifest.expected_counts["08_sliver_candidates"] >= 1
    assert manifest.expected_counts["09_village_seams"] >= 1
    assert manifest.expected_counts["10_geometry_rejections"] == 1
    assert manifest.kmz_path.exists()
    with ZipFile(manifest.kmz_path, "r") as zf:
        assert "doc.kml" in zf.namelist()
    diag = json.loads(manifest.json_summary_path.read_text(encoding="utf-8"))
    assert diag["village_code"] == "EXP001"


def test_real_malegaon_khurd_and_naroli_export_readback(tmp_path):
    """Verify end-to-end 10-layer export and read-back validation on real Baramati villages."""
    with session_scope() as session:
        ds_mk = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")
        ds_na = load_village_raw_parcels(session, village_name_en="Naroli")
        ds_br = load_village_raw_parcels(session, village_name_en="Baramati_Rural")

    q_mk = evaluate_village_geometry_quality(ds_mk)
    g_mk = build_village_planar_graph(ds_mk)
    adj_mk = build_village_adjacency(g_mk)
    top_mk = detect_village_topology_issues(ds_mk, g_mk, adj_mk)
    sliv_mk = detect_village_slivers(ds_mk, adjacency=adj_mk, topology_report=top_mk)

    g_br = build_village_planar_graph(ds_br)
    adj_br = build_village_adjacency(g_br)
    seam_mk_br = analyze_village_seam(
        build_village_border_bundle(ds_mk, g_mk, adj_mk, has_visual_benchmark=True),
        build_village_border_bundle(ds_br, g_br, adj_br),
    )

    m_mk = export_village_review_bundle(
        ds_mk,
        quality=q_mk,
        graph=g_mk,
        adjacency=adj_mk,
        topology=top_mk,
        sliver=sliv_mk,
        seams=[seam_mk_br],
        output_root=tmp_path,
    )
    v_mk = validate_exported_outputs(m_mk)
    assert v_mk.passed is True
    assert m_mk.expected_counts["01_raw_parcels"] == 222
    assert m_mk.expected_counts["04_shared_edges"] == g_mk.edge_count

    q_na = evaluate_village_geometry_quality(ds_na)
    g_na = build_village_planar_graph(ds_na)
    adj_na = build_village_adjacency(g_na)
    top_na = detect_village_topology_issues(ds_na, g_na, adj_na)
    sliv_na = detect_village_slivers(ds_na, adjacency=adj_na, topology_report=top_na)

    m_na = export_village_review_bundle(
        ds_na,
        quality=q_na,
        graph=g_na,
        adjacency=adj_na,
        topology=top_na,
        sliver=sliv_na,
        seams=[],
        output_root=tmp_path,
    )
    v_na = validate_exported_outputs(m_na)
    assert v_na.passed is True
    assert m_na.expected_counts["10_geometry_rejections"] >= 1
