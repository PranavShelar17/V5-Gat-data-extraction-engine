"""Geospatial CRS, geometry validation, and multi-format ingestion unit tests."""

from __future__ import annotations

import json
from pathlib import Path
import zipfile

import numpy as np
import pytest
from pyproj import Transformer
from shapely.geometry import Polygon
import tifffile

from app.ingestion.vector_readers import (
    read_geojson_explicit,
    read_kml_or_kmz,
    read_ogr_vector,
    read_tiff_metadata,
)
from app.validation.crs_validator import CrsValidationError, transform_to_dual_crs
from app.validation.geometry_validator import parse_and_validate_geometry, validate_cadastral_identifiers

SAMPLE_POLY_WGS84 = Polygon(
    [(74.5130, 18.1330), (74.5140, 18.1330), (74.5140, 18.1340), (74.5130, 18.1340), (74.5130, 18.1330)]
)


def test_crs_refuses_missing_and_catches_legacy_mismatch():
    with pytest.raises(CrsValidationError):
        transform_to_dual_crs(SAMPLE_POLY_WGS84, source_crs_input=None)

    # Without explicit legacy hint, geographic degrees tagged EPSG:32643 must fail loudly
    with pytest.raises(CrsValidationError):
        transform_to_dual_crs(SAMPLE_POLY_WGS84, source_crs_input="EPSG:32643")

    # With explicit legacy WKT hint, transform succeeds and measures ~11,700 sqm in UTM 43N
    res = transform_to_dual_crs(
        SAMPLE_POLY_WGS84,
        source_crs_input="EPSG:32643",
        target_utm_epsg=32643,
        allow_declared_legacy_wkt_crs="EPSG:4326",
    )
    assert res.source_crs == "EPSG:4326"
    assert res.warning is not None
    assert 10000.0 < res.area_sqm < 13000.0

    # Round-trip back to WGS84 preserves coordinates sub-millimeter
    inv = Transformer.from_crs(32643, 4326, always_xy=True)
    x_back, y_back = inv.transform(res.geom_utm.centroid.x, res.geom_utm.centroid.y)
    assert abs(x_back - res.centroid_lon) < 1e-7
    assert abs(y_back - res.centroid_lat) < 1e-7

    # Canonical warning strings must not embed per-polygon bounds (prevents JSON bloat at 51k+ scale)
    poly_shifted = Polygon(
        [(74.6130, 18.2330), (74.6140, 18.2330), (74.6140, 18.2340), (74.6130, 18.2340), (74.6130, 18.2330)]
    )
    res2 = transform_to_dual_crs(
        poly_shifted,
        source_crs_input="EPSG:32643",
        target_utm_epsg=32643,
        allow_declared_legacy_wkt_crs="EPSG:4326",
    )
    assert res.warning == res2.warning


def test_crs_warning_deduplication_in_batch(db_session):
    from app.ingestion.base import RawFeatureRecord, SourceMetadata
    from app.ingestion.pipeline import ingest_feature_batch

    p1 = SAMPLE_POLY_WGS84
    p2 = Polygon(
        [(74.6130, 18.2330), (74.6140, 18.2330), (74.6140, 18.2340), (74.6130, 18.2340), (74.6130, 18.2330)]
    )
    recs = [
        RawFeatureRecord(
            source_feature_ref=f"crs_dedup:{i}",
            village_giscode="TEST_DEDUP_V1",
            village_code="999001",
            village_name_en="DedupTestVillage",
            village_name_mr=None,
            taluka_code="13",
            taluka_name="Baramati",
            district_code="27",
            district_name="Pune",
            state_code="27",
            state_name="Maharashtra",
            gat_no=str(i),
            survey_no=str(i),
            plot_id=None,
            parcel_kind="SQLITE_GAT",
            recorded_area_ha=1.1,
            pot_kharaba_ha=0.0,
            legacy_sqlite_field_id=None,
            source_crs="EPSG:32643",
            legacy_wkt_crs_hint="EPSG:4326",
            raw_geometry=poly,
            source_authority="AUTHORITATIVE_VECTOR",
            stage="RAW_BHUNAKSHA",
        )
        for i, poly in enumerate((p1, p2), start=1)
    ]
    meta = SourceMetadata(
        source_path="memory://dedup_test",
        source_filename="dedup_test.sqlite",
        source_format="SQLITE",
        file_size_bytes=64,
        sha256="e" * 64,
        declared_crs="EPSG:32643",
    )
    report = ingest_feature_batch(db_session, meta, recs)
    summary = json.loads(Path(report.report_path).read_text(encoding="utf-8"))
    assert len(summary["crs_warnings"]) == 1
    assert sum(summary["crs_warning_counts"].values()) == 2
    Path(report.report_path).unlink(missing_ok=True)


def test_geometry_and_identifier_checks():
    assert parse_and_validate_geometry(None).is_valid is False
    assert parse_and_validate_geometry("POLYGON EMPTY").is_valid is False

    # Bowtie self-intersection must fail
    bowtie = "POLYGON((74.50 18.10, 74.51 18.11, 74.51 18.10, 74.50 18.11, 74.50 18.10))"
    chk = parse_and_validate_geometry(bowtie)
    assert chk.is_valid is False
    assert chk.reason and chk.reason.startswith("INVALID_GEOMETRY")

    seen: set = set()
    ok1, _, _ = validate_cadastral_identifiers("V001", "101", seen_keys=seen)
    ok_dup, reason_dup, _ = validate_cadastral_identifiers("V001", "101", seen_keys=seen)
    ok_missing, reason_miss, _ = validate_cadastral_identifiers("V001", "", seen_keys=seen)
    assert ok1 is True
    assert ok_dup is False and "DUPLICATE_GAT_ID" in (reason_dup or "")
    assert ok_missing is False and "MISSING_GAT_ID" in (reason_miss or "")


def test_kml_kmz_geojson_and_tiff_readers(tmp_path: Path):
    kml_text = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <Placemark>
      <name>101</name>
      <Polygon><outerBoundaryIs><LinearRing>
        <coordinates>74.513,18.133,0 74.514,18.133,0 74.514,18.134,0 74.513,18.134,0 74.513,18.133,0</coordinates>
      </LinearRing></outerBoundaryIs></Polygon>
    </Placemark>
  </Document>
</kml>"""
    kml_path = tmp_path / "sample.kml"
    kml_path.write_text(kml_text, encoding="utf-8")
    meta_k, recs_k = read_kml_or_kmz(kml_path)
    assert meta_k.source_format == "KML"
    assert len(recs_k) == 1 and recs_k[0].gat_no == "101"

    kmz_path = tmp_path / "sample.kmz"
    with zipfile.ZipFile(kmz_path, "w") as zf:
        zf.writestr("doc.kml", kml_text)
    meta_z, recs_z = read_kml_or_kmz(kmz_path)
    assert meta_z.source_format == "KMZ"
    assert len(recs_z) == 1

    geojson_path = tmp_path / "sample.geojson"
    geojson_path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"gat_no": "202", "village_name": "SampleVil", "giscode": "GV01"},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [[74.52, 18.14], [74.521, 18.14], [74.521, 18.141], [74.52, 18.141], [74.52, 18.14]]
                            ],
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    meta_g, recs_g = read_geojson_explicit(geojson_path)
    assert meta_g.source_format == "GEOJSON"
    assert len(recs_g) == 1 and recs_g[0].gat_no == "202"

    tiff_path = tmp_path / "sample.tif"
    tifffile.imwrite(tiff_path, np.zeros((32, 32), dtype=np.uint8))
    meta_t = read_tiff_metadata(tiff_path)
    assert meta_t.source_format == "TIFF"
    assert meta_t.extra_meta["width_px"] == 32

    import pyogrio
    from shapely import to_wkb

    gpkg_path = tmp_path / "sample.gpkg"
    pyogrio.raw.write(
        str(gpkg_path),
        geometry=np.array([to_wkb(SAMPLE_POLY_WGS84)], dtype=object),
        field_data=[np.array(["303"], dtype=object), np.array(["GPKG_01"], dtype=object)],
        fields=["gat_no", "giscode"],
        geometry_type="Polygon",
        crs="EPSG:4326",
        driver="GPKG",
    )
    meta_gpkg, recs_gpkg = read_ogr_vector(gpkg_path)
    assert meta_gpkg.source_format == "GPKG"
    assert len(recs_gpkg) == 1 and recs_gpkg[0].gat_no == "303"

    shp_path = tmp_path / "sample.shp"
    pyogrio.raw.write(
        str(shp_path),
        geometry=np.array([to_wkb(SAMPLE_POLY_WGS84)], dtype=object),
        field_data=[np.array(["404"], dtype=object), np.array(["SHP_01"], dtype=object)],
        fields=["gat_no", "giscode"],
        geometry_type="Polygon",
        crs="EPSG:4326",
        driver="ESRI Shapefile",
    )
    meta_shp, recs_shp = read_ogr_vector(shp_path)
    assert meta_shp.source_format == "SHAPEFILE"
    assert len(recs_shp) == 1 and recs_shp[0].gat_no == "404"
