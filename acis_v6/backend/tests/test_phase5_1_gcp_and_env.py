"""Phase 5.1 Verification Suite: Environment, Benchmark Archival, GCP & Corridor Ingestion."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from PIL import Image
import cv2
from geoalchemy2.elements import WKTElement
import numpy as np
from pyproj import Transformer
import pytest
import requests
import scipy
import shapely
from shapely.geometry import box
from sqlalchemy import text

from app.alignment.benchmark_loader import (
    DEFAULT_SOURCE_MMKH_KMZ,
    archive_mmkh_benchmark,
    extract_mmkh_junction_correspondences,
    load_clean_mmkh_benchmark,
)
from app.alignment.gcp_ingestion import (
    _deg2tile,
    extract_cached_road_tile_corridors,
    ingest_corridor_references,
    ingest_gcp_file,
    map_semantic_split_role,
    summarize_village_gcp_coverage,
)
from app.core.config import ACIS_V6_ROOT
from app.database.session import session_scope
from app.gis.planar_graph import build_village_planar_graph
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset, load_village_raw_parcels
from app.ingestion.base import compute_file_sha256
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village
from app.models.geometry_topology import ParcelGeometryVersion

_TO_WGS84 = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)


def _create_synth_village_in_session(db_session, *, code: str, name: str, base_x: float = 450000.0, base_y: float = 2005000.0) -> RawVillageDataset:
    st = State(state_code=code[-2:], state_name=f"State_{code}")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="01", district_name=f"Dist_{code}")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="01", taluka_name=f"Tal_{code}")
    db_session.add(tl)
    db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code=code, village_name_en=name, giscode=code)
    db_session.add(vl)
    db_session.flush()

    ctxs: list[RawParcelContext] = []
    for gat, bounds in [
        ("1", (base_x, base_y, base_x + 200.0, base_y + 200.0)),
        ("2", (base_x + 200.0, base_y, base_x + 400.0, base_y + 200.0)),
        ("3", (base_x, base_y + 200.0, base_x + 400.0, base_y + 400.0)),
    ]:
        g_utm = box(*bounds)
        g_wgs = shapely.transform(
            g_utm, lambda coords: np.column_stack(_TO_WGS84.transform(coords[:, 0], coords[:, 1]))
        )
        sh = hashlib.sha256(g_wgs.wkb).hexdigest()
        p = Parcel(
            village_id=vl.village_id,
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
            source_dataset="SYNTH_5_1",
            source_feature_id=f"{code}:{gat}",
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
                village_id=vl.village_id,
                village_code=code,
                village_name_en=name,
                village_name_mr=name,
                giscode=code,
                gat_no=gat,
                parcel_kind="SQLITE_GAT",
                geom_version_id=pgv.geom_version_id,
                source_hash=sh,
                source_dataset="SYNTH_5_1",
                source_feature_id=f"{code}:{gat}",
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
        village_id=vl.village_id,
        village_code=code,
        village_name_en=name,
        village_name_mr=name,
        giscode=code,
        resolved_metric_epsg=32643,
        algorithm_version="test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=(),
        summary={},
    )


def test_phase5_1_environment_dependencies_compatible():
    """Verify Phase 5.1 packages work alongside Shapely, Pyogrio, PyProj, and NumPy."""
    assert tuple(int(x) for x in np.__version__.split(".")[:2]) >= (2, 0)
    assert hasattr(scipy.spatial, "Delaunay")
    assert hasattr(scipy.sparse.linalg, "lsqr")
    assert hasattr(cv2, "HoughLinesP")
    assert Image.__name__ == "PIL.Image"
    assert hasattr(requests, "Session")


def test_mmkh_benchmark_archive_integrity_dedup_and_outliers(tmp_path):
    """Verify immutable MMKH KMZ archival, read-back SHA check, tamper refusal, and cleaning."""
    arch1 = archive_mmkh_benchmark(DEFAULT_SOURCE_MMKH_KMZ, tmp_path)
    assert arch1.reused_existing_archive is False
    assert arch1.file_size_bytes == 66055
    assert arch1.sha256 == "9DCA782EF1D29046C0851F597F45E0997F231A31BD31926FE610DE3B294E0B60"
    assert arch1.source_crs == "EPSG:4326"
    assert arch1.interpreted_crs == "EPSG:4326"
    assert arch1.reference_type == "MANUAL_VISUAL_KMZ"
    assert arch1.verification_status == "UNVERIFIED_VISUAL_REFERENCE_NOT_RTK"
    assert arch1.placemark_count == 237
    assert arch1.raw_polygon_count == 243
    assert arch1.manifest_json_path.exists()

    arch2 = archive_mmkh_benchmark(DEFAULT_SOURCE_MMKH_KMZ, tmp_path)
    assert arch2.reused_existing_archive is True
    assert compute_file_sha256(arch2.archived_kmz_path).upper() == arch1.sha256

    bad_dir = tmp_path / "tamper"
    arch_bad = archive_mmkh_benchmark(DEFAULT_SOURCE_MMKH_KMZ, bad_dir)
    arch_bad.archived_kmz_path.write_bytes(b"corrupted-bytes")
    with pytest.raises(ValueError, match="hash"):
        archive_mmkh_benchmark(DEFAULT_SOURCE_MMKH_KMZ, bad_dir)

    with session_scope() as s:
        ds_mk = load_village_raw_parcels(s, village_name_en="Malegaon_Khurd")
    g_mk = build_village_planar_graph(ds_mk)
    clean_bench = load_clean_mmkh_benchmark(arch1.archived_kmz_path, ds_mk)
    assert len(clean_bench.clean_by_gat) == 215
    assert "142" in clean_bench.duplicate_gats_resolved
    assert any(g == "62" and dist > 200.0 for g, dist in clean_bench.extreme_outliers)
    assert any(g == "17" for g, _ in clean_bench.invalid_raw_gats)

    corrs = extract_mmkh_junction_correspondences(clean_bench, ds_mk, g_mk)
    assert len(corrs) >= 100
    assert all(c.source == "BENCHMARK_KMZ" and c.constraint_tier == "SOFT" for c in corrs)
    assert all("62" not in c.gat_nos for c in corrs)


def test_gcp_split_mapping_crs_validation_epistemic_guards_and_separation(db_session, tmp_path):
    """Test RTK/QGIS ingestion, CRS bounds, duplicate guard, epistemic protection, and role separation."""
    assert map_semantic_split_role("FIT_CONTROL") == "FIT"
    assert map_semantic_split_role("VALIDATION_CHECK") == "VALIDATE"
    assert map_semantic_split_role("AUDIT_REFERENCE") == "AUDIT"
    with pytest.raises(ValueError):
        map_semantic_split_role("UNKNOWN_ROLE")

    ds_synth = _create_synth_village_in_session(db_session, code="SYN51A", name="SynthGcpVillage")
    vcode = ds_synth.village_code

    p0 = ds_synth.parcels[0].geom_utm.centroid
    p1 = ds_synth.parcels[1].geom_utm.centroid
    p2 = ds_synth.parcels[2].geom_utm.centroid
    lon0, lat0 = _TO_WGS84.transform(p0.x, p0.y)
    t_lon0, t_lat0 = _TO_WGS84.transform(p0.x + 25.0, p0.y + 30.0)
    lon1, lat1 = _TO_WGS84.transform(p1.x, p1.y)
    t_lon1, t_lat1 = _TO_WGS84.transform(p1.x + 24.0, p1.y + 29.0)
    lon2, lat2 = _TO_WGS84.transform(p2.x, p2.y)
    t_lon2, t_lat2 = _TO_WGS84.transform(p2.x + 23.0, p2.y + 28.0)

    csv_path = tmp_path / "rtk_and_invalid.csv"
    csv_path.write_text(
        "\n".join(
            [
                "cp_id,village_code,orig_x,orig_y,target_x,target_y,crs,source,constraint_tier,horizontal_accuracy_m,confidence,split_role,verified",
                f"cp_fit_1,{vcode},{lon0:.7f},{lat0:.7f},{t_lon0:.7f},{t_lat0:.7f},EPSG:4326,RTK_GNSS,HARD,0.08,0.98,FIT_CONTROL,true",
                f"cp_val_1,{vcode},{lon1:.7f},{lat1:.7f},{t_lon1:.7f},{t_lat1:.7f},EPSG:4326,RTK_GNSS,HARD,0.10,0.97,VALIDATION_CHECK,true",
                f"cp_aud_1,{vcode},{lon2:.7f},{lat2:.7f},{t_lon2:.7f},{t_lat2:.7f},EPSG:4326,SURVEY_RECORD,HARD,0.25,0.95,AUDIT_REFERENCE,true",
                f"cp_bad_bounds,{vcode},10.0,10.0,10.1,10.1,EPSG:4326,RTK_GNSS,HARD,0.1,0.9,FIT_CONTROL,true",
                f"cp_far_shift,{vcode},{lon0:.7f},{lat0:.7f},{lon0+0.02:.7f},{lat0+0.02:.7f},EPSG:4326,RTK_GNSS,HARD,0.1,0.9,FIT_CONTROL,true",
                f"cp_leak,{vcode},{lon1:.7f},{lat1:.7f},{t_lon1:.7f},{t_lat1:.7f},EPSG:4326,RTK_GNSS,HARD,0.10,0.97,FIT_CONTROL,true",
            ]
        ),
        encoding="utf-8",
    )

    res1 = ingest_gcp_file(db_session, csv_path, village_code=vcode, allow_survey_verified=True)
    assert res1.accepted_count == 3
    assert res1.role_counts == {"FIT_CONTROL": 1, "VALIDATION_CHECK": 1, "AUDIT_REFERENCE": 1}
    assert res1.tier_counts == {"HARD": 3, "SOFT": 0}
    assert res1.cross_role_conflict_count == 1
    assert res1.invalid_rejected_count == 2

    res2 = ingest_gcp_file(db_session, csv_path, village_code=vcode, allow_survey_verified=True)
    assert res2.accepted_count == 0
    assert res2.duplicate_skipped_count == 3
    assert res2.cross_role_conflict_count == 1

    leak_gj = tmp_path / "leak.geojson"
    leak_gj.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [t_lon1, t_lat1]},
                        "properties": {
                            "orig_x": lon1,
                            "orig_y": lat1,
                            "crs": "EPSG:4326",
                            "source": "QGIS_PIN",
                            "constraint_tier": "SOFT",
                            "split_role": "FIT_CONTROL",
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    res_leak = ingest_gcp_file(db_session, leak_gj, village_code=vcode)
    assert res_leak.accepted_count == 0
    assert res_leak.cross_role_conflict_count == 1

    bad_visual = tmp_path / "bad_visual.csv"
    bad_visual.write_text(
        "\n".join(
            [
                "cp_id,village_code,orig_x,orig_y,target_x,target_y,crs,source,constraint_tier,horizontal_accuracy_m,confidence,split_role",
                f"v1,{vcode},{p0.x+5:.3f},{p0.y+5:.3f},{p0.x+15:.3f},{p0.y+15:.3f},EPSG:32643,BENCHMARK_KMZ,HARD,0.1,0.9,FIT_CONTROL",
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Epistemic"):
        ingest_gcp_file(db_session, bad_visual, village_code=vcode, default_source_crs="EPSG:32643")

    cov = summarize_village_gcp_coverage(db_session, village_code=vcode)
    assert cov.has_survey_verification is True
    assert cov.survey_grade_count == 3


def test_corridor_vector_and_cached_tile_ingestion_idempotency(db_session, tmp_path):
    """Verify offline GeoJSON corridor clipping/deduplication & cached road tile extraction."""
    ds_synth = _create_synth_village_in_session(db_session, code="SYN51B", name="SynthCorridorVillage", base_x=452000.0, base_y=2006000.0)
    cx, cy = ds_synth.parcels[0].geom_utm.centroid.x, ds_synth.parcels[0].geom_utm.centroid.y

    road_gj = tmp_path / "pmgsy_roads.geojson"
    road_gj.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::32643"}},
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "LineString", "coordinates": [[cx - 100.0, cy], [cx + 100.0, cy]]},
                        "properties": {"road_id": "PMGSY_1"},
                    },
                    {
                        "type": "Feature",
                        "geometry": {"type": "LineString", "coordinates": [[cx + 9000.0, cy + 9000.0], [cx + 9200.0, cy + 9000.0]]},
                        "properties": {"road_id": "OUTSIDE"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    c1 = ingest_corridor_references(
        db_session, road_gj, village_code=ds_synth.village_code, evidence_class="ROAD_CORRIDOR"
    )
    assert c1.segments_inserted == 1
    assert c1.invalid_or_outside_count == 1
    assert c1.total_length_m == pytest.approx(200.0, abs=1.0)

    c2 = ingest_corridor_references(
        db_session, road_gj, village_code=ds_synth.village_code, evidence_class="ROAD_CORRIDOR"
    )
    assert c2.segments_inserted == 0
    assert c2.duplicate_skipped_count == 1

    lon, lat = _TO_WGS84.transform(cx, cy)
    tx, ty = _deg2tile(lat, lon, 17)
    synth_tile_dir = tmp_path / "tiles_roads"
    synth_tile_dir.mkdir()
    rgba = np.zeros((256, 256, 4), dtype=np.uint8)
    cv2.line(rgba, (20, 128), (230, 128), (255, 255, 255, 255), thickness=4)
    Image.fromarray(rgba, mode="RGBA").save(synth_tile_dir / f"et_17_{tx}_{ty}.png")

    tc1 = extract_cached_road_tile_corridors(db_session, ds_synth, tile_cache_dir=synth_tile_dir, zoom=17)
    assert tc1.total_features_read >= 1
    assert tc1.segments_inserted >= 1
    tc2 = extract_cached_road_tile_corridors(db_session, ds_synth, tile_cache_dir=synth_tile_dir, zoom=17)
    assert tc2.segments_inserted == 0
    assert tc2.duplicate_skipped_count >= 1


def test_live_mmkh_persisted_benchmark_and_corridor_provenance():
    """Verify persisted Malegaon_Khurd BENCHMARK_KMZ rows & Pinglewasti road corridor provenance."""
    arch_kmz = ACIS_V6_ROOT / "data" / "reference" / "malegaon_khurd_benchmark.kmz"
    rep_json = ACIS_V6_ROOT / "data" / "reports" / "phase5_1_gcp_corridor_summary.json"
    assert arch_kmz.exists()
    assert compute_file_sha256(arch_kmz).upper() == "9DCA782EF1D29046C0851F597F45E0997F231A31BD31926FE610DE3B294E0B60"
    assert rep_json.exists()

    with session_scope() as s:
        cov = summarize_village_gcp_coverage(s, village_code="272500130317870000")
        assert cov.total_gcps == 139
        assert cov.survey_grade_count == 0
        assert cov.has_survey_verification is False
        assert cov.by_tier == {"HARD": 0, "SOFT": 139}
        assert cov.by_role["FIT_CONTROL"] > 0
        assert cov.by_role["VALIDATION_CHECK"] > 0
        assert cov.by_role["AUDIT_REFERENCE"] > 0

        pw_ev = s.execute(
            text(
                "SELECT COUNT(*) FROM boundary_evidence be JOIN villages v ON be.village_id=v.village_id "
                "WHERE v.village_name_en='Pinglewasti' AND be.evidence_class='ROAD_CORRIDOR'"
            )
        ).scalar_one()
        assert pw_ev == 685

        raw_cnt = s.execute(
            text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")
        ).scalar_one()
        app_cnt = s.execute(
            text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")
        ).scalar_one()
        assert raw_cnt == 51922
        assert app_cnt == 0
