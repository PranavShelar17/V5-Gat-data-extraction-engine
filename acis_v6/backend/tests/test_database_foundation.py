"""Database schema, constraints, PostGIS, and migration tests for ACIS V6."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.api.health import db_health
from app.database.health import check_database_health
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village


EXPECTED_TABLES = {
    "states",
    "districts",
    "talukas",
    "villages",
    "parcels",
    "parcel_owners",
    "parcel_geometry_versions",
    "planar_graph_runs",
    "planar_vertices",
    "planar_edges",
    "parcel_face_relationships",
    "parcel_adjacencies",
    "geometry_quality_issues",
    "topology_issues",
    "ground_control_points",
    "imagery_sources",
    "boundary_evidence",
    "village_seams",
    "village_seam_segments",
    "algorithm_configs",
    "processing_jobs",
    "validation_results",
    "human_reviews",
    "users",
    "audit_logs",
    "ingestion_batches",
    "ingestion_rejections",
    "alembic_version",
}


def test_live_acis_v6_health():
    status = check_database_health()
    assert status.connected is True
    assert status.database_name == "acis_v6"
    assert status.is_target_acis_v6 is True
    assert status.postgis_version is not None
    assert status.postgis_topology_installed is True

    api_payload = db_health()
    assert api_payload["database_name"] == "acis_v6"
    assert api_payload["postgis_topology_installed"] is True


def test_all_tables_and_spatial_indexes_exist(test_engine):
    insp = inspect(test_engine)
    tables = set(insp.get_table_names(schema="public"))
    assert EXPECTED_TABLES.issubset(tables)

    with test_engine.connect() as conn:
        gist_indexes = conn.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND indexdef ILIKE '%USING gist%'"
            )
        ).scalars().all()
        alembic_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()

    assert "ix_geom_versions_current_wgs84" in gist_indexes
    assert "ix_geom_versions_current_utm" in gist_indexes
    assert "idx_villages_bbox_geom" in gist_indexes
    assert "idx_parcel_face_relationships_geom_utm" in gist_indexes
    assert "idx_geometry_quality_issues_issue_geom_utm" in gist_indexes
    assert "idx_topology_issues_issue_geom_utm" in gist_indexes
    assert "idx_village_seam_segments_geom_utm" in gist_indexes
    assert alembic_rev == "0002_phase4_planar_topology"


def test_constraints_pk_fk_unique_check(db_session):
    st = State(state_code="27", state_name="Maharashtra")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="27", district_name="Pune")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="13", taluka_name="Baramati")
    db_session.add(tl)
    db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code="001", village_name_en="TestVillage", giscode="TEST_001")
    db_session.add(vl)
    db_session.flush()

    p1 = Parcel(village_id=vl.village_id, gat_no="10", parcel_kind="SQLITE_GAT", plot_id_norm="")
    db_session.add(p1)
    db_session.flush()

    # Duplicate Gat identity must raise IntegrityError
    p_dup = Parcel(village_id=vl.village_id, gat_no="10", parcel_kind="SQLITE_GAT", plot_id_norm="")
    db_session.add(p_dup)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # CHECK constraint on parcel_kind must reject invalid type
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO parcels (village_id, gat_no, parcel_kind, plot_id_norm) "
                "VALUES (:vid, '11', 'UNKNOWN_KIND', '')"
            ),
            {"vid": vl.village_id},
        )
        db_session.flush()
    db_session.rollback()
