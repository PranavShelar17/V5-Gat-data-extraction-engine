"""Phase 4.2 Unit & Read-Only PostGIS Integration Tests for Raw Geometry Management."""

from __future__ import annotations

import hashlib

import pytest
from shapely.geometry import MultiPolygon, Point, Polygon

from app.database.session import session_scope
from app.gis.raw_geometry import (
    RAW_GEOMETRY_ALGORITHM_VERSION,
    RawGeometryTypeError,
    RawLineageHashError,
    build_raw_parcel_context,
    load_village_raw_parcels,
)


def test_raw_parcel_context_lineage_validation_and_dynamic_reprojection():
    # Eastern Maharashtra polygon (~79.10E, 21.14N) stored with old 32643 metadata must dynamically switch to 32644
    east_mh_poly = MultiPolygon(
        [Polygon([(79.100, 21.140), (79.101, 21.140), (79.101, 21.141), (79.100, 21.141), (79.100, 21.140)])]
    )
    wkb_hash = hashlib.sha256(east_mh_poly.wkb).hexdigest()

    ctx = build_raw_parcel_context(
        parcel_id=9001,
        village_id=999,
        village_code="270900000000000001",
        village_name_en="NagpurSample",
        village_name_mr=None,
        giscode="TEST_EAST_01",
        gat_no="12",
        parcel_kind="SQLITE_GAT",
        geom_version_id=1,
        source_hash=wkb_hash,
        source_dataset="synthetic",
        source_feature_id="syn:1",
        source_crs_original="EPSG:4326",
        declared_crs_raw="EPSG:4326",
        interpreted_crs="EPSG:4326",
        stored_utm_epsg=32643,  # Mismatched stored zone triggers dynamic PyProj reprojection!
        geom_wgs84=east_mh_poly,
        geom_utm_stored=None,
        recorded_area_ha=1.15,
        verify_lineage_hash=True,
    )
    assert ctx.resolved_metric_epsg == 32644
    assert 10000.0 < ctx.measured_area_sqm < 13000.0

    # Processing copy is detached, immutable, and preserves lineage metadata
    pcopy = ctx.create_processing_copy()
    assert pcopy.parent_geom_version_id == ctx.geom_version_id
    assert pcopy.metric_epsg == 32644
    assert pcopy.algorithm_version == RAW_GEOMETRY_ALGORITHM_VERSION
    assert pcopy.geom_utm is not ctx.geom_utm
    assert pcopy.geom_utm.equals(ctx.geom_utm)

    # Tampered hash must raise RawLineageHashError
    with pytest.raises(RawLineageHashError):
        build_raw_parcel_context(
            parcel_id=9001,
            village_id=999,
            village_code="270900000000000001",
            village_name_en="NagpurSample",
            village_name_mr=None,
            giscode="TEST_EAST_01",
            gat_no="12",
            parcel_kind="SQLITE_GAT",
            geom_version_id=1,
            source_hash="0" * 64,
            source_dataset="synthetic",
            source_feature_id="syn:1",
            source_crs_original="EPSG:4326",
            declared_crs_raw="EPSG:4326",
            interpreted_crs="EPSG:4326",
            stored_utm_epsg=32644,
            geom_wgs84=east_mh_poly,
            geom_utm_stored=None,
            recorded_area_ha=1.15,
            verify_lineage_hash=True,
        )

    # Non-polygonal type must fail loudly
    with pytest.raises(RawGeometryTypeError):
        build_raw_parcel_context(
            parcel_id=9002,
            village_id=999,
            village_code="270900000000000001",
            village_name_en="NagpurSample",
            village_name_mr=None,
            giscode="TEST_EAST_01",
            gat_no="13",
            parcel_kind="SQLITE_GAT",
            geom_version_id=2,
            source_hash="a" * 64,
            source_dataset="synthetic",
            source_feature_id="syn:2",
            source_crs_original="EPSG:4326",
            declared_crs_raw="EPSG:4326",
            interpreted_crs="EPSG:4326",
            stored_utm_epsg=32643,
            geom_wgs84=Point(74.5, 18.1),
            geom_utm_stored=None,
            recorded_area_ha=None,
            verify_lineage_hash=False,
        )


def test_load_real_baramati_villages_read_only():
    with session_scope() as session:
        pinglewasti = load_village_raw_parcels(session, village_name_en="Pinglewasti")
        mmkh = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")
        naroli = load_village_raw_parcels(session, village_name_en="Naroli")
        by_code = load_village_raw_parcels(session, village_code="272500130317870000")

    assert pinglewasti.resolved_metric_epsg == 32643
    assert len(pinglewasti.parcels) == 77
    assert len(pinglewasti.rejected_records) == 0
    assert pinglewasti.summary["hash_verified_count"] == 77

    assert len(mmkh.parcels) == 222
    assert len(mmkh.rejected_records) == 0
    assert abs(mmkh.summary["total_measured_area_ha"] - 1051.1771) < 0.01
    assert by_code.village_id == mmkh.village_id

    # Naroli: 191 accepted + 1 self-intersection rejection record loaded transparently
    assert len(naroli.parcels) == 191
    assert len(naroli.rejected_records) == 1
    assert naroli.rejected_records[0].gat_ref == "113"
    assert naroli.rejected_records[0].reason_code == "INVALID_GEOMETRY"
