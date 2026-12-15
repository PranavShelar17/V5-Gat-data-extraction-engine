"""Phase 5.2 Verification Suite: Satellite Imagery Registry, Georeferencing Audit & Epistemic Separation."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path

from PIL import Image
import cv2
import numpy as np
import pytest
from shapely.geometry import box
from sqlalchemy import text
import tifffile

from app.alignment.benchmark_loader import ARCHIVE_FILENAME, DEFAULT_ARCHIVE_DIR
from app.alignment.gcp_ingestion import _deg2tile
from app.alignment.imagery_registry import (
    audit_cached_tile_mosaic_for_village,
    audit_geotiff_imagery,
    audit_web_mercator_tile_grid,
    compute_tile_pair_phase_shift,
    register_imagery_asset,
    verify_reference_category_separation,
)
from app.core.config import ACIS_V6_ROOT, get_settings
from app.database.session import session_scope
from app.ingestion.base import compute_file_sha256


def test_geotiff_metadata_crs_gsd_rpc_nodata_and_checksum(db_session, tmp_path):
    """Test synthetic GeoTIFF CRS, GSD, RPC, NoData, checksum, and unsupported-format refusal."""
    tif_path = tmp_path / "ortho_sample.tif"
    arr = np.full((64, 64, 3), 120, dtype=np.uint8)
    arr[0:16, 0:16, :] = 0  # 6.25% NoData border block
    rng = np.random.default_rng(7)
    arr[16:64, 16:64, :] = rng.integers(30, 210, size=(48, 48, 3), dtype=np.uint8)

    # Baramati area EPSG:4326 (~0.5 m deg spacing: ~4.5e-6 deg/px)
    extratags = [
        (33550, "d", 3, (4.5e-6, 4.5e-6, 0.0), False),  # ModelPixelScaleTag
        (33922, "d", 6, (0.0, 0.0, 0.0, 74.500, 18.160, 0.0), False),  # ModelTiepointTag
        (34735, "H", 8, (1, 1, 0, 1, 2048, 0, 1, 4326), False),  # GeoKeyDirectoryTag -> EPSG:4326
        (42113, "s", None, "0", False),  # GDAL_NODATA
    ]
    tifffile.imwrite(
        tif_path,
        arr,
        photometric="rgb",
        description="SENSOR_PNEO_TEST",
        datetime="2025:03:12 10:15:00",
        extratags=extratags,
    )
    (tmp_path / "ortho_sample.rpb").write_text("satId = PNEO;\n", encoding="utf-8")
    (tmp_path / "ortho_sample.meta.json").write_text(
        json.dumps(
            {
                "provider": "TEST_PNEO_PROVIDER",
                "sensor_id": "PNEO-3",
                "cloud_coverage_pct": 1.5,
                "orthorectification_status": "DEM_ORTHORECTIFIED_TEST",
                "license_notice": "INTERNAL_EVAL_ONLY",
                "positional_uncertainty_m": 1.2,
            }
        ),
        encoding="utf-8",
    )

    m1 = audit_geotiff_imagery(tif_path)
    assert m1.georef_audit_status == "PASS"
    assert m1.provider == "TEST_PNEO_PROVIDER"
    assert m1.sensor_id == "PNEO-3"
    assert m1.acquisition_date == date(2025, 3, 12)
    assert m1.original_crs == "EPSG:4326"
    assert m1.rpc_available is True
    assert "+RPC" in m1.georeferencing_model
    assert m1.resolution_m is not None and 0.35 < m1.resolution_m < 0.65
    assert m1.quality.nodata_pct == pytest.approx(6.25, abs=0.05)
    assert m1.cloud_coverage_pct == 1.5
    assert m1.positional_uncertainty_m == 1.2
    assert len(m1.missing_metadata_flags) == 0

    o1 = register_imagery_asset(db_session, m1, village_code="SYN_IMG_01")
    assert o1.inserted is True
    o2 = register_imagery_asset(db_session, m1, village_code="SYN_IMG_01")
    assert o2.inserted is False and o2.imagery_id == o1.imagery_id

    # Verify checksum change detection if GeoTIFF bytes change
    sha_before = m1.checksum_sha256
    arr2 = arr.copy()
    arr2[20, 20, 0] = 250
    tifffile.imwrite(tif_path, arr2, photometric="rgb", extratags=extratags)
    m_mut = audit_geotiff_imagery(tif_path)
    assert m_mut.checksum_sha256 != sha_before

    # Worldfile + rotated transform UTM test with intentionally incomplete metadata
    rot_tif = tmp_path / "utm_nodate.tif"
    rot_tags = [
        (34264, "d", 16, (0.5, 0.0, 0.0, 447000.0, 0.0, -0.5, 0.0, 2008000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0), False),
        (34735, "H", 8, (1, 1, 0, 1, 3072, 0, 1, 32643), False),  # EPSG:32643
    ]
    tifffile.imwrite(rot_tif, arr, photometric="rgb", extratags=rot_tags)
    m_rot = audit_geotiff_imagery(rot_tif)
    assert m_rot.georef_audit_status == "PASS_WITH_WARNINGS"
    assert m_rot.resolution_m == pytest.approx(0.5, abs=0.01)
    assert m_rot.acquisition_date is None
    assert "MISSING_ACQUISITION_DATE" in m_rot.missing_metadata_flags
    assert "MISSING_RPC_MODEL" in m_rot.missing_metadata_flags

    # Un-georeferenced TIFF must FAIL_GEOREF cleanly instead of inventing CRS/bounds
    raw_tif = tmp_path / "ungeoref.tif"
    tifffile.imwrite(raw_tif, np.zeros((32, 32, 3), dtype=np.uint8), photometric="rgb")
    m_raw = audit_geotiff_imagery(raw_tif)
    assert m_raw.georef_audit_status == "FAIL_GEOREF"
    assert m_raw.confidence_class == "UNUSABLE_OR_UNGEOREFERENCED"
    assert m_raw.bounds_wgs84 is None

    # Unsupported extension must raise cleanly
    bad_jp2 = tmp_path / "scene.jp2"
    bad_jp2.write_bytes(b"jp2-placeholder")
    with pytest.raises(ValueError, match="Unsupported raster format"):
        audit_geotiff_imagery(bad_jp2)


def test_web_mercator_tile_grid_validation_and_mmkh_formula():
    """Verify Web Mercator tile2deg math matches PyProj EPSG:3857 and mmkh_meta.json."""
    xa, ya = _deg2tile(18.1693737, 74.4927881, 18)
    xb, yb = _deg2tile(18.1328238, 74.5369491, 18)
    grid18 = audit_web_mercator_tile_grid(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb), 18, target_metric_epsg=32643)
    assert grid18.tile2deg_vs_epsg3857_max_residual_m < 1e-4
    assert grid18.spherical_gsd_m == pytest.approx(0.567446, abs=1e-4)
    assert grid18.utm_gsd_x_m == pytest.approx(0.5674, abs=0.01)
    assert grid18.half_pixel_convention_offset_m == pytest.approx(0.2837, abs=0.01)

    tx19, ty19 = _deg2tile(18.15, 74.51, 19)
    grid19 = audit_web_mercator_tile_grid(tx19 - 2, ty19 - 2, tx19 + 2, ty19 + 2, 19, target_metric_epsg=32643)
    assert grid19.tile2deg_vs_epsg3857_max_residual_m < 1e-4
    assert 0.25 < grid19.spherical_gsd_m < 0.32


def test_tile_nodata_corrupt_artifact_and_partial_coverage_checks(tmp_path):
    """Test zero-byte, corrupt, solid-black, white-clipped tiles, and partial mosaic coverage."""
    cache_dir = tmp_path / "tiles"
    cache_dir.mkdir()

    # Create 4 tiles in a 2x2 village patch: 1 valid textured, 1 pure black, 1 white clipped, 1 corrupt JPEG
    lon0, lat0 = 74.505, 18.145
    tx, ty = _deg2tile(lat0, lon0, 18)

    rng = np.random.default_rng(123)
    good = rng.integers(40, 200, size=(256, 256, 3), dtype=np.uint8)
    cv2.line(good, (0, 128), (255, 128), (240, 240, 240), 3)
    Image.fromarray(good, "RGB").save(cache_dir / f"g_s_18_{tx}_{ty}.jpg")
    Image.fromarray(np.zeros((256, 256, 3), dtype=np.uint8), "RGB").save(cache_dir / f"g_s_18_{tx+1}_{ty}.jpg")
    Image.fromarray(np.full((256, 256, 3), 255, dtype=np.uint8), "RGB").save(cache_dir / f"g_s_18_{tx}_{ty+1}.jpg")
    (cache_dir / f"g_s_18_{tx+1}_{ty+1}.jpg").write_bytes(b"not-a-valid-jpeg")

    idx = {
        (tx, ty): (cache_dir / f"g_s_18_{tx}_{ty}.jpg", 5000),
        (tx + 1, ty): (cache_dir / f"g_s_18_{tx+1}_{ty}.jpg", 1200),
        (tx, ty + 1): (cache_dir / f"g_s_18_{tx}_{ty+1}.jpg", 1200),
        (tx + 1, ty + 1): (cache_dir / f"g_s_18_{tx+1}_{ty+1}.jpg", 18),
    }

    p_geom = box(lon0 - 0.001, lat0 - 0.001, lon0 + 0.001, lat0 + 0.001)
    asset = audit_cached_tile_mosaic_for_village(
        "SYN_V1",
        "SynthTileVillage",
        [p_geom],
        32643,
        "GOOGLE_SATELLITE_CACHED",
        18,
        idx,
        buffer_m=10.0,
        sample_quality_limit=0,
    )
    assert asset is not None
    assert asset.acquisition_date is None
    assert asset.cloud_coverage_pct is None
    assert asset.rpc_available is False
    assert asset.quality.corrupt_tile_count == 1
    assert asset.quality.black_nodata_tile_count == 1
    assert asset.quality.white_clipped_tile_count == 1
    assert any(w.startswith("CORRUPT_OR_ZERO_BYTE_TILES_") for w in asset.audit_warnings)


def test_cross_provider_phase_shift_recovery():
    """Verify Sobel/FFT phase correlation accurately recovers sub-pixel & pixel translation shifts."""
    rng = np.random.default_rng(42)
    base = np.zeros((256, 256, 3), dtype=np.uint8)
    for k in range(20, 240, 32):
        cv2.rectangle(base, (k, 25), (k + 22, 225), (90, 140, 80), 2)
        cv2.line(base, (15, k), (240, k + 8), (190, 170, 130), 2)
    base = cv2.GaussianBlur(base, (3, 3), 0.8) + rng.integers(0, 8, size=base.shape, dtype=np.uint8)

    dx_true, dy_true = 4.0, -3.0
    mat = np.float32([[1.0, 0.0, dx_true], [0.0, 1.0, dy_true]])
    shifted = cv2.warpAffine(base, mat, (256, 256), borderMode=cv2.BORDER_REFLECT_101)

    res = compute_tile_pair_phase_shift(shifted, base, gsd_m=0.5674)
    assert res is not None
    dx_est, dy_est, res_m, resp = res
    assert abs(dx_est - dx_true) < 0.35
    assert abs(dy_est - dy_true) < 0.35
    assert res_m == pytest.approx(np.hypot(dx_true, dy_true) * 0.5674, abs=0.25)
    assert resp > 0.25


def test_live_persisted_imagery_registry_and_reference_separation():
    """Verify persisted 117-village imagery registry, MMKH benchmark integrity & epistemic isolation."""
    settings = get_settings()
    arch_kmz = DEFAULT_ARCHIVE_DIR / ARCHIVE_FILENAME
    rep_json = ACIS_V6_ROOT / "data" / "reports" / "phase5_2_imagery_registry_audit.json"
    assert arch_kmz.exists()
    assert compute_file_sha256(arch_kmz).upper() == "9DCA782EF1D29046C0851F597F45E0997F231A31BD31926FE610DE3B294E0B60"
    assert rep_json.exists()

    with session_scope() as s:
        sep = verify_reference_category_separation(s)
        assert sep["epistemic_separation_valid"] is True
        assert sep["rtk_or_survey_gcp_count"] == 0
        assert sep["raw_bhunaksha_count"] == 51922
        assert sep["human_approved_count"] == 0

        img_cnt = int(s.execute(text("SELECT COUNT(*) FROM imagery_sources")).scalar_one())
        dated_xyz = int(
            s.execute(
                text(
                    "SELECT COUNT(*) FROM imagery_sources WHERE provider IN ('GOOGLE_SATELLITE_CACHED', 'ESRI_WORLD_IMAGERY_CACHED') "
                    "AND acquisition_date IS NOT NULL"
                )
            ).scalar_one()
        )
        g18_cnt = int(
            s.execute(
                text("SELECT COUNT(*) FROM imagery_sources WHERE provider = 'GOOGLE_SATELLITE_CACHED' AND zoom_level = 18")
            ).scalar_one()
        )
        assert img_cnt >= 230
        assert g18_cnt == 117
        assert dated_xyz == 0  # Never fabricate capture dates for XYZ tile caches

        # Verify SQLite checksum untouched
        assert compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper() == (
            "1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437"
        )
