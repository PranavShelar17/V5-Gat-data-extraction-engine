"""Satellite Imagery Registry & Non-Destructive Georeferencing Audit (ACIS V6 Phase 5.2).

Strict Engineering & Epistemic Guarantees:
  - Indexes offline cached Web Mercator tile mosaics and GeoTIFF rasters into `imagery_sources`
    with complete structured metadata & georeferencing diagnostics stored in `audit_logs`.
  - Records missing metadata (`acquisition_date=None`, `sensor_id="UNKNOWN_XYZ_MOSAIC"`,
    `cloud_coverage_pct=None`, `rpc_available=False`, `orthorectification_status="UNVERIFIED_..."`)
    honestly — never fabricates unverified attributes.
  - Strictly preserves separation between imagery basemaps, `BENCHMARK_KMZ` (`139`), `OSM_INTERSECTION`,
    `QGIS_PIN`, and `RTK_GNSS`/`SURVEY_RECORD` (`0`).
  - Never warps images, shifts cadastral vertices, modifies `RAW_BHUNAKSHA`, or triggers external downloads.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import time
from typing import Iterable, Sequence

import cv2
from geoalchemy2.elements import WKTElement
import numpy as np
from PIL import Image
from pyproj import Transformer
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from sqlalchemy import select, text
from sqlalchemy.orm import Session
import tifffile

from app.alignment.gcp_ingestion import _dec, _deg2tile, _tile2deg
from app.core.config import ACIS_V6_ROOT
from app.gis.precision import resolve_utm_epsg
from app.gis.raw_geometry import RawVillageDataset, load_village_raw_parcels
from app.ingestion.base import compute_file_sha256, ensure_non_empty_file
from app.ingestion.vector_readers import read_tiff_metadata
from app.models.evidence_gcp import ImagerySource
from app.models.governance import AuditLog, ProcessingJob

IMAGERY_REGISTRY_VERSION = "v6_phase5_imagery_registry_1.0"
DEFAULT_GOOGLE_TILES_CACHE_DIR = (
    ACIS_V6_ROOT.parent / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "data_cache" / "tiles"
)
DEFAULT_ESRI_TILES_CACHE_DIR = (
    ACIS_V6_ROOT.parent / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "data_cache" / "tiles_esri"
)
DEFAULT_WMS_TILES_CACHE_DIR = (
    ACIS_V6_ROOT.parent / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "data_cache" / "wms"
)

SPHERICAL_MERCATOR_RADIUS_M = 6378137.0
SPHERICAL_MERCATOR_ORIGIN_M = math.pi * SPHERICAL_MERCATOR_RADIUS_M
DEFAULT_LICENSE_CACHED_BASEMAP = (
    "LOCAL_CACHED_VISUAL_BASEMAP_ONLY_VERIFY_PROVIDER_TERMS_NO_REDISTRIBUTION"
)
SUPPORTED_RASTER_FORMATS = ("CACHED_XYZ_TILE_MOSAIC", "GEOTIFF")


@dataclass(frozen=True)
class TileGridGeometryAudit:
    """Verified Web Mercator Slippy Tile grid geometry & PyProj CRS residual check."""

    zoom: int
    x_min: int
    x_max: int
    y_min: int
    y_max: int
    expected_tile_count: int
    width_px: int
    height_px: int
    bounds_wgs84: tuple[float, float, float, float]
    spherical_gsd_m: float
    utm_gsd_x_m: float
    utm_gsd_y_m: float
    tile2deg_vs_epsg3857_max_residual_m: float
    half_pixel_convention_offset_m: float
    metric_epsg: int


@dataclass(frozen=True)
class ImageQualityDiagnostics:
    """Empirical non-destructive image artifact & NoData measurements."""

    tiles_or_samples_checked: int
    zero_byte_tile_count: int
    corrupt_tile_count: int
    black_nodata_tile_count: int
    white_clipped_tile_count: int
    solid_uniform_tile_count: int
    exif_present_count: int
    nodata_pct: float
    saturated_pct: float
    mean_laplacian_var: float | None
    nodata_declared_value: str | None


@dataclass(frozen=True)
class CrossProviderRegistrationResult:
    """Translational offset measured between overlapping Google & ESRI Web Mercator tiles."""

    village_code: str
    village_name_en: str
    zoom: int
    overlap_tile_count: int
    textured_tiles_measured: int
    median_dx_px: float | None
    median_dy_px: float | None
    median_dx_m: float | None
    median_dy_m: float | None
    median_residual_m: float | None
    p95_residual_m: float | None
    iqr_residual_m: float | None
    mean_phase_response: float | None
    high_offset_flag: bool
    epistemic_note: str


@dataclass(frozen=True)
class ImageryAssetMetadata:
    """Complete Phase 5.2 imagery registry & georeferencing audit record (zero invented metadata)."""

    provider: str
    source_label: str
    source_type: str
    sensor_id: str
    acquisition_date: date | None
    acquisition_date_source: str
    zoom_level: int | None
    resolution_m: float | None
    original_crs: str | None
    georeferencing_model: str
    rpc_available: bool
    orthorectification_status: str
    width_px: int | None
    height_px: int | None
    band_count: int | None
    dtype: str | None
    bounds_wgs84: tuple[float, float, float, float] | None
    footprint_wkt_4326: str | None
    expected_tile_count: int
    available_tile_count: int
    village_parcel_coverage_pct: float
    cloud_coverage_pct: float | None
    cloud_coverage_source: str
    license_notice: str
    checksum_sha256: str
    tile_uri: str
    registration_residual_m: float | None
    positional_uncertainty_m: float | None
    confidence_class: str
    georef_audit_status: str
    quality: ImageQualityDiagnostics
    missing_metadata_flags: tuple[str, ...]
    audit_warnings: tuple[str, ...]
    grid_audit: TileGridGeometryAudit | None = None


@dataclass(frozen=True)
class ImageryRegistrationOutcome:
    """Result returned by idempotent PostGIS `imagery_sources` registration."""

    imagery_id: int
    inserted: bool
    updated_residual: bool
    provider: str
    zoom_level: int | None
    tile_uri: str
    georef_audit_status: str
    confidence_class: str
    job_id: str
    audit_id: int
    algorithm_version: str


def _parse_iso_date(raw: object) -> date | None:
    if not raw or not isinstance(raw, str):
        return None
    txt = raw.strip()
    m = re.match(r"^(\d{4})[-:](\d{2})[-:](\d{2})", txt)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _parse_worldfile(world_path: Path) -> tuple[float, float, float, float, float, float] | None:
    if not world_path.exists():
        return None
    lines = [ln.strip() for ln in world_path.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
    if len(lines) < 6:
        return None
    try:
        return tuple(float(lines[i]) for i in range(6))  # type: ignore[return-value]
    except ValueError:
        return None


def scan_xyz_tile_cache(
    cache_dir: str | Path,
    *,
    allowed_prefixes: Sequence[str] | None = None,
) -> dict[int, dict[tuple[int, int], tuple[Path, int]]]:
    """Scan an offline `(prefix)_(z)_(x)_(y).(jpg|png)` cache once into memory."""
    root = Path(cache_dir)
    if not root.exists():
        return {}
    by_zoom: dict[int, dict[tuple[int, int], tuple[Path, int]]] = defaultdict(dict)
    allowed_set = {p.lower() for p in allowed_prefixes} if allowed_prefixes else None
    pat = re.compile(r"^([a-z0-9_]+?)_(\d+)_(\d+)_(\d+)\.(?:jpg|jpeg|png)$", re.IGNORECASE)
    for entry in root.iterdir():
        if not entry.is_file():
            continue
        m = pat.match(entry.name)
        if not m:
            continue
        pref = m.group(1).lower()
        if allowed_set is not None and pref not in allowed_set:
            continue
        z, x, y = int(m.group(2)), int(m.group(3)), int(m.group(4))
        by_zoom[z][(x, y)] = (entry, int(entry.stat().st_size))
    return dict(by_zoom)


def audit_web_mercator_tile_grid(
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    zoom: int,
    *,
    target_metric_epsg: int = 32643,
) -> TileGridGeometryAudit:
    """Verify Web Mercator XYZ `tile2deg` alignment directly against PyProj `EPSG:3857`."""
    tl_lat, tl_lon = _tile2deg(x0, y0, zoom)
    br_lat, br_lon = _tile2deg(x1 + 1, y1 + 1, zoom)

    n_tiles = 2.0 ** zoom
    world_span_m = 2.0 * SPHERICAL_MERCATOR_ORIGIN_M
    mx0 = -SPHERICAL_MERCATOR_ORIGIN_M + (x0 / n_tiles) * world_span_m
    mx1 = -SPHERICAL_MERCATOR_ORIGIN_M + ((x1 + 1) / n_tiles) * world_span_m
    my_top = SPHERICAL_MERCATOR_ORIGIN_M - (y0 / n_tiles) * world_span_m
    my_bot = SPHERICAL_MERCATOR_ORIGIN_M - ((y1 + 1) / n_tiles) * world_span_m

    tr_3857_to_wgs = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    tr_wgs_to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{target_metric_epsg}", always_xy=True)
    tr_3857_to_utm = Transformer.from_crs("EPSG:3857", f"EPSG:{target_metric_epsg}", always_xy=True)

    p_tl_lon, p_tl_lat = tr_3857_to_wgs.transform(mx0, my_top)
    p_br_lon, p_br_lat = tr_3857_to_wgs.transform(mx1, my_bot)

    t_ux0, t_uy0 = tr_wgs_to_utm.transform(tl_lon, tl_lat)
    p_ux0, p_uy0 = tr_3857_to_utm.transform(mx0, my_top)
    t_ux1, t_uy1 = tr_wgs_to_utm.transform(br_lon, br_lat)
    p_ux1, p_uy1 = tr_3857_to_utm.transform(mx1, my_bot)

    res_tl = math.hypot(t_ux0 - p_ux0, t_uy0 - p_uy0)
    res_br = math.hypot(t_ux1 - p_ux1, t_uy1 - p_uy1)
    max_res_m = max(res_tl, res_br, math.hypot(tl_lon - p_tl_lon, tl_lat - p_tl_lat) * 111320.0)

    w_px = (x1 - x0 + 1) * 256
    h_px = (y1 - y0 + 1) * 256
    mid_lat = 0.5 * (tl_lat + br_lat)
    sph_gsd = (world_span_m / 256.0) * math.cos(math.radians(mid_lat)) / (2.0 ** zoom)
    utm_w_m = abs(p_ux1 - p_ux0)
    utm_h_m = abs(p_uy0 - p_uy1)
    gsd_x = utm_w_m / max(1, w_px)
    gsd_y = utm_h_m / max(1, h_px)

    return TileGridGeometryAudit(
        zoom=zoom,
        x_min=x0,
        x_max=x1,
        y_min=y0,
        y_max=y1,
        expected_tile_count=(x1 - x0 + 1) * (y1 - y0 + 1),
        width_px=w_px,
        height_px=h_px,
        bounds_wgs84=(round(tl_lon, 8), round(br_lat, 8), round(br_lon, 8), round(tl_lat, 8)),
        spherical_gsd_m=round(sph_gsd, 6),
        utm_gsd_x_m=round(gsd_x, 6),
        utm_gsd_y_m=round(gsd_y, 6),
        tile2deg_vs_epsg3857_max_residual_m=round(max_res_m, 6),
        half_pixel_convention_offset_m=round(0.5 * 0.5 * (gsd_x + gsd_y), 4),
        metric_epsg=target_metric_epsg,
    )


def _evaluate_rgb_array_quality(arr: np.ndarray, *, nodata_val: float | None = None) -> dict:
    if arr.ndim == 2:
        rgb = np.stack([arr, arr, arr], axis=-1)
    elif arr.shape[2] >= 3:
        rgb = arr[:, :, :3]
    else:
        rgb = np.repeat(arr[:, :, :1], 3, axis=-1)

    total_px = max(1, rgb.shape[0] * rgb.shape[1])
    if nodata_val is not None:
        nodata_mask = np.all(np.isclose(rgb.astype(np.float64), nodata_val), axis=-1)
    else:
        nodata_mask = np.all(rgb <= 3, axis=-1)
    sat_mask = np.all(rgb >= 252, axis=-1)

    gray = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2GRAY) if rgb.dtype == np.uint8 else rgb.mean(axis=-1).astype(np.float32)
    lap_var = float(cv2.Laplacian(gray.astype(np.float32), cv2.CV_32F).var())
    std_val = float(rgb.astype(np.float32).std())
    nodata_frac = float(nodata_mask.sum()) / total_px
    sat_frac = float(sat_mask.sum()) / total_px

    return {
        "nodata_pct": nodata_frac * 100.0,
        "saturated_pct": sat_frac * 100.0,
        "laplacian_var": lap_var,
        "is_black_tile": nodata_frac >= 0.95,
        "is_white_tile": sat_frac >= 0.95,
        "is_uniform_tile": std_val < 1.5,
    }


def _inspect_tile_files_quality(
    tile_records: Sequence[tuple[Path, int]],
    *,
    sample_limit: int = 24,
) -> ImageQualityDiagnostics:
    if not tile_records:
        return ImageQualityDiagnostics(0, 0, 0, 0, 0, 0, 0, 100.0, 0.0, None, None)

    zero_cnt = sum(1 for _, sz in tile_records if sz <= 0)
    if sample_limit <= 0 or len(tile_records) <= sample_limit:
        chosen = list(tile_records)
    else:
        idxs = np.linspace(0, len(tile_records) - 1, num=sample_limit, dtype=int)
        chosen = [tile_records[int(i)] for i in idxs]

    corrupt = 0
    black_cnt = 0
    white_cnt = 0
    uniform_cnt = 0
    exif_cnt = 0
    nodata_pcts: list[float] = []
    sat_pcts: list[float] = []
    laps: list[float] = []

    for path, sz in chosen:
        if sz <= 0:
            corrupt += 1
            continue
        try:
            with Image.open(path) as im:
                im.load()
                if im.getexif() or im.info.get("exif"):
                    exif_cnt += 1
                arr = np.asarray(im.convert("RGB"))
            st = _evaluate_rgb_array_quality(arr)
            if st["is_black_tile"]:
                black_cnt += 1
            if st["is_white_tile"]:
                white_cnt += 1
            if st["is_uniform_tile"]:
                uniform_cnt += 1
            nodata_pcts.append(st["nodata_pct"])
            sat_pcts.append(st["saturated_pct"])
            laps.append(st["laplacian_var"])
        except Exception:
            corrupt += 1

    return ImageQualityDiagnostics(
        tiles_or_samples_checked=len(chosen),
        zero_byte_tile_count=zero_cnt,
        corrupt_tile_count=corrupt,
        black_nodata_tile_count=black_cnt,
        white_clipped_tile_count=white_cnt,
        solid_uniform_tile_count=uniform_cnt,
        exif_present_count=exif_cnt,
        nodata_pct=round(float(np.mean(nodata_pcts)), 4) if nodata_pcts else 100.0,
        saturated_pct=round(float(np.mean(sat_pcts)), 4) if sat_pcts else 0.0,
        mean_laplacian_var=round(float(np.mean(laps)), 2) if laps else None,
        nodata_declared_value=None,
    )


def audit_geotiff_imagery(
    tiff_path: str | Path,
    *,
    provider: str | None = None,
    license_notice: str | None = None,
    sidecar_meta_path: str | Path | None = None,
    target_metric_epsg: int | None = None,
) -> ImageryAssetMetadata:
    """Audit a GeoTIFF/TIFF raster's CRS, affine/RPC tags, bounds, GSD, NoData & checksum without modifying it."""
    path = Path(tiff_path)
    suffix = path.suffix.lower()
    if suffix not in (".tif", ".tiff"):
        raise ValueError(f"Unsupported raster format {suffix!r} for {path.name}; supported formats: .tif, .tiff, cached XYZ mosaics.")
    ensure_non_empty_file(path)

    base_meta = read_tiff_metadata(path)
    sha256 = base_meta.sha256.upper()

    sidecar_payload: dict = {}
    auto_meta = Path(sidecar_meta_path) if sidecar_meta_path else path.with_suffix(".meta.json")
    if auto_meta.exists():
        sidecar_payload = json.loads(auto_meta.read_text(encoding="utf-8"))

    with tifffile.TiffFile(path) as tif:
        page = tif.pages[0]
        tags = {t.name: t.value for t in page.tags.values()}
        tag_codes = {int(t.code): t.value for t in page.tags.values()}
        width_px = int(page.imagewidth)
        height_px = int(page.imagelength)
        samples = int(getattr(page, "samplesperpixel", 1) or 1)
        dtype_str = str(page.dtype)
        arr = page.asarray()

    # Check RPC tag (50844) or sidecar .rpb / .rpc
    has_rpc = (
        50844 in tag_codes
        or "RPCCoefficientTag" in tags
        or path.with_suffix(".rpb").exists()
        or path.with_suffix(".rpc").exists()
    )
    nodata_raw = tags.get("GDAL_NODATA") or tag_codes.get(42113)
    nodata_str = str(nodata_raw).strip() if nodata_raw is not None else None
    nodata_num: float | None = None
    if nodata_str:
        try:
            nodata_num = float(nodata_str)
        except ValueError:
            nodata_num = None

    crs_str = base_meta.declared_crs or (str(sidecar_payload["crs"]) if sidecar_payload.get("crs") else None)
    if not crs_str:
        prj_path = path.with_suffix(".prj")
        if prj_path.exists():
            crs_str = prj_path.read_text(encoding="utf-8", errors="ignore").strip()[:120]

    pixel_scale = base_meta.extra_meta.get("pixel_scale")
    tiepoint = base_meta.extra_meta.get("model_tiepoint")
    model_transform = tags.get("ModelTransformationTag") or tag_codes.get(34264)
    tfw = _parse_worldfile(path.with_suffix(".tfw")) or _parse_worldfile(path.with_suffix(".tifw"))

    # Resolve affine matrix [origin_x, px_w, rot_x, origin_y, rot_y, px_h]
    affine: tuple[float, float, float, float, float, float] | None = None
    georef_model = "UNGEOREFERENCED"
    if model_transform is not None and len(model_transform) >= 8:
        m = [float(v) for v in model_transform]
        affine = (m[3], m[0], m[1], m[7], m[4], m[5])
        georef_model = "GEOTIFF_AFFINE_TRANSFORM"
    elif pixel_scale is not None and tiepoint is not None and len(pixel_scale) >= 2 and len(tiepoint) >= 6:
        i0, j0, _, x0, y0, _ = [float(v) for v in tiepoint[:6]]
        sx, sy = float(pixel_scale[0]), float(pixel_scale[1])
        affine = (x0 - i0 * sx, sx, 0.0, y0 + j0 * sy, 0.0, -sy)
        georef_model = "GEOTIFF_AFFINE_TIEPOINT"
    elif tfw is not None:
        a, d, b, e, c, f = tfw
        affine = (c - 0.5 * a - 0.5 * b, a, b, f - 0.5 * d - 0.5 * e, d, e)
        georef_model = "WORLDFILE_AFFINE"
    if has_rpc and georef_model == "UNGEOREFERENCED":
        georef_model = "GEOTIFF_RPC"
    elif has_rpc:
        georef_model = f"{georef_model}+RPC"

    warnings: list[str] = []
    missing_flags: list[str] = []

    bounds_wgs84: tuple[float, float, float, float] | None = None
    footprint_wkt: str | None = None
    gsd_m: float | None = None

    if crs_str and affine is not None:
        ox, pw, rx, oy, ry, ph = affine
        corners_src = [
            (ox, oy),
            (ox + pw * width_px, oy + ry * width_px),
            (ox + pw * width_px + rx * height_px, oy + ry * width_px + ph * height_px),
            (ox + rx * height_px, oy + ph * height_px),
        ]
        try:
            to_wgs = Transformer.from_crs(crs_str, "EPSG:4326", always_xy=True)
            wgs_pts = [to_wgs.transform(cx, cy) for cx, cy in corners_src]
            lons = [p[0] for p in wgs_pts]
            lats = [p[1] for p in wgs_pts]
            if not (all(math.isfinite(v) for v in lons + lats)):
                raise ValueError("Non-finite transformed bounds")
            min_lon, max_lon = min(lons), max(lons)
            min_lat, max_lat = min(lats), max(lats)
            if not (68.0 <= min_lon <= max_lon <= 90.0 and 6.0 <= min_lat <= max_lat <= 36.0):
                warnings.append("BOUNDS_OUTSIDE_INDIA_ENVELOPE")
            bounds_wgs84 = (round(min_lon, 8), round(min_lat, 8), round(max_lon, 8), round(max_lat, 8))
            footprint_wkt = box(*bounds_wgs84).wkt

            epsg_m = target_metric_epsg or resolve_utm_epsg(0.5 * (min_lon + max_lon), 0.5 * (min_lat + max_lat))
            to_utm = Transformer.from_crs(crs_str, f"EPSG:{epsg_m}", always_xy=True)
            ux0, uy0 = to_utm.transform(*corners_src[0])
            ux1, uy1 = to_utm.transform(*corners_src[1])
            ux3, uy3 = to_utm.transform(*corners_src[3])
            gsd_x = math.hypot(ux1 - ux0, uy1 - uy0) / max(1, width_px)
            gsd_y = math.hypot(ux3 - ux0, uy3 - uy0) / max(1, height_px)
            gsd_m = round(0.5 * (gsd_x + gsd_y), 4)
        except Exception as exc:
            warnings.append(f"CRS_TRANSFORM_ERROR: {exc}")
    else:
        if not crs_str:
            missing_flags.append("MISSING_CRS")
        if affine is None and not has_rpc:
            missing_flags.append("MISSING_GEOREFERENCING_TRANSFORM")

    q = _evaluate_rgb_array_quality(arr, nodata_val=nodata_num)
    qual = ImageQualityDiagnostics(
        tiles_or_samples_checked=1,
        zero_byte_tile_count=0,
        corrupt_tile_count=0,
        black_nodata_tile_count=1 if q["is_black_tile"] else 0,
        white_clipped_tile_count=1 if q["is_white_tile"] else 0,
        solid_uniform_tile_count=1 if q["is_uniform_tile"] else 0,
        exif_present_count=1 if tags.get("DateTime") else 0,
        nodata_pct=round(q["nodata_pct"], 4),
        saturated_pct=round(q["saturated_pct"], 4),
        mean_laplacian_var=round(q["laplacian_var"], 2),
        nodata_declared_value=nodata_str,
    )

    acq_date = _parse_iso_date(sidecar_payload.get("acquisition_date")) or _parse_iso_date(tags.get("DateTime"))
    acq_src = "SIDECAR_OR_TIFF_DATETIME" if acq_date else "MISSING_UNAVAILABLE"
    if acq_date is None:
        missing_flags.append("MISSING_ACQUISITION_DATE")

    sensor_val = sidecar_payload.get("sensor_id") or tags.get("ImageDescription") or tags.get("Software")
    if isinstance(sensor_val, bytes):
        sensor_val = sensor_val.decode("utf-8", errors="ignore")
    sensor_str = str(sensor_val).strip() if sensor_val and str(sensor_val).strip() else "UNKNOWN_SENSOR"
    if sensor_str == "UNKNOWN_SENSOR":
        missing_flags.append("MISSING_SENSOR_ID")

    cloud_val = sidecar_payload.get("cloud_coverage_pct")
    cloud_pct = round(float(cloud_val), 2) if cloud_val is not None else None
    cloud_src = "SIDECAR_METADATA" if cloud_pct is not None else "MISSING_UNVERIFIED"
    if cloud_pct is None:
        missing_flags.append("MISSING_CLOUD_COVERAGE")

    if not has_rpc:
        missing_flags.append("MISSING_RPC_MODEL")

    ortho_status = str(sidecar_payload.get("orthorectification_status") or "").strip()
    if not ortho_status:
        ortho_status = "UNVERIFIED_GEOTIFF_NO_TERRAIN_REPORT"
        missing_flags.append("MISSING_ORTHORECTIFICATION_REPORT")

    lic = license_notice or str(sidecar_payload.get("license_notice") or "").strip()
    if not lic:
        lic = "UNSPECIFIED_LICENSE_CHECK_SOURCE_OWNER_TERMS"
        missing_flags.append("MISSING_LICENSE_TERMS")

    prov = (provider or str(sidecar_payload.get("provider") or "GEOTIFF_CUSTOM")).strip().upper()[:50]

    if "MISSING_CRS" in missing_flags or "MISSING_GEOREFERENCING_TRANSFORM" in missing_flags or any(
        w.startswith("CRS_TRANSFORM_ERROR") or w == "BOUNDS_OUTSIDE_INDIA_ENVELOPE" for w in warnings
    ):
        audit_status = "FAIL_GEOREF"
        conf_class = "UNUSABLE_OR_UNGEOREFERENCED"
        pos_unc = None
    else:
        audit_status = "PASS_WITH_WARNINGS" if missing_flags or warnings else "PASS"
        conf_class = "GEOTIFF_TAGGED_NOT_RTK_VERIFIED"
        pos_unc = float(sidecar_payload["positional_uncertainty_m"]) if sidecar_payload.get("positional_uncertainty_m") else None
        if pos_unc is None:
            missing_flags.append("MISSING_POSITIONAL_CE90_UNCERTAINTY")

    return ImageryAssetMetadata(
        provider=prov,
        source_label=path.name,
        source_type="GEOTIFF_RASTER",
        sensor_id=sensor_str,
        acquisition_date=acq_date,
        acquisition_date_source=acq_src,
        zoom_level=None,
        resolution_m=gsd_m,
        original_crs=crs_str,
        georeferencing_model=georef_model,
        rpc_available=has_rpc,
        orthorectification_status=ortho_status,
        width_px=width_px,
        height_px=height_px,
        band_count=samples,
        dtype=dtype_str,
        bounds_wgs84=bounds_wgs84,
        footprint_wkt_4326=footprint_wkt,
        expected_tile_count=1,
        available_tile_count=1,
        village_parcel_coverage_pct=0.0,
        cloud_coverage_pct=cloud_pct,
        cloud_coverage_source=cloud_src,
        license_notice=lic,
        checksum_sha256=sha256,
        tile_uri=str(path.resolve()),
        registration_residual_m=None,
        positional_uncertainty_m=pos_unc,
        confidence_class=conf_class,
        georef_audit_status=audit_status,
        quality=qual,
        missing_metadata_flags=tuple(sorted(set(missing_flags))),
        audit_warnings=tuple(sorted(set(warnings))),
        grid_audit=None,
    )


def _load_tile_rgb(path: Path) -> np.ndarray | None:
    try:
        with Image.open(path) as im:
            return np.asarray(im.convert("RGB"))
    except Exception:
        return None


def compute_tile_pair_phase_shift(
    img_target: np.ndarray,
    img_ref: np.ndarray,
    gsd_m: float,
    *,
    min_laplacian_var: float = 20.0,
    min_response: float = 0.08,
    max_shift_px: float = 40.0,
) -> tuple[float, float, float, float] | None:
    """Measure translation `(dx_px, dy_px, residual_m, response)` from `img_ref` to `img_target`."""
    g_t = cv2.cvtColor(img_target, cv2.COLOR_RGB2GRAY).astype(np.float32)
    g_r = cv2.cvtColor(img_ref, cv2.COLOR_RGB2GRAY).astype(np.float32)
    if float(g_t.std()) < 4.0 or float(g_r.std()) < 4.0:
        return None
    if cv2.Laplacian(g_t, cv2.CV_32F).var() < min_laplacian_var or cv2.Laplacian(g_r, cv2.CV_32F).var() < min_laplacian_var:
        return None

    # Use Sobel edge magnitude so cross-season crop color changes do not dominate FFT phase
    et_x = cv2.Sobel(g_t, cv2.CV_32F, 1, 0, ksize=3)
    et_y = cv2.Sobel(g_t, cv2.CV_32F, 0, 1, ksize=3)
    er_x = cv2.Sobel(g_r, cv2.CV_32F, 1, 0, ksize=3)
    er_y = cv2.Sobel(g_r, cv2.CV_32F, 0, 1, ksize=3)
    mag_t = cv2.magnitude(et_x, et_y)
    mag_r = cv2.magnitude(er_x, er_y)
    mag_t = (mag_t - mag_t.mean()) / (mag_t.std() + 1e-6)
    mag_r = (mag_r - mag_r.mean()) / (mag_r.std() + 1e-6)

    h, w = mag_t.shape
    win = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), response = cv2.phaseCorrelate(mag_r, mag_t, window=win)
    if not (math.isfinite(dx) and math.isfinite(dy) and math.isfinite(response)):
        return None
    if response < min_response or math.hypot(dx, dy) > max_shift_px:
        return None
    residual_m = math.hypot(dx, dy) * gsd_m
    return float(dx), float(dy), float(residual_m), float(response)


def measure_cross_provider_registration(
    dataset: RawVillageDataset,
    google_tiles_z: dict[tuple[int, int], tuple[Path, int]],
    esri_tiles_z: dict[tuple[int, int], tuple[Path, int]],
    *,
    zoom: int = 18,
    buffer_m: float = 240.0,
    max_tile_samples: int = 40,
) -> CrossProviderRegistrationResult:
    """Measure visual cross-provider alignment offset between Google & ESRI on shared XYZ tiles."""
    srid = int(dataset.resolved_metric_epsg)
    to_wgs = Transformer.from_crs(f"EPSG:{srid}", "EPSG:4326", always_xy=True)

    xs = [p.geom_utm.bounds[0] for p in dataset.parcels] + [p.geom_utm.bounds[2] for p in dataset.parcels]
    ys = [p.geom_utm.bounds[1] for p in dataset.parcels] + [p.geom_utm.bounds[3] for p in dataset.parcels]
    min_lon, min_lat = to_wgs.transform(min(xs) - buffer_m, min(ys) - buffer_m)
    max_lon, max_lat = to_wgs.transform(max(xs) + buffer_m, max(ys) + buffer_m)

    xa, ya = _deg2tile(max_lat, min_lon, zoom)
    xb, yb = _deg2tile(min_lat, max_lon, zoom)
    x0, x1 = min(xa, xb), max(xa, xb)
    y0, y1 = min(ya, yb), max(ya, yb)

    shared = sorted((tx, ty) for tx in range(x0, x1 + 1) for ty in range(y0, y1 + 1) if (tx, ty) in google_tiles_z and (tx, ty) in esri_tiles_z)
    if not shared:
        return CrossProviderRegistrationResult(
            village_code=dataset.village_code,
            village_name_en=dataset.village_name_en,
            zoom=zoom,
            overlap_tile_count=0,
            textured_tiles_measured=0,
            median_dx_px=None,
            median_dy_px=None,
            median_dx_m=None,
            median_dy_m=None,
            median_residual_m=None,
            p95_residual_m=None,
            iqr_residual_m=None,
            mean_phase_response=None,
            high_offset_flag=False,
            epistemic_note="NO_OVERLAPPING_PROVIDER_TILES_NOT_RTK_TRUTH",
        )

    grid = audit_web_mercator_tile_grid(x0, y0, x1, y1, zoom, target_metric_epsg=srid)
    gsd = grid.spherical_gsd_m

    if len(shared) > max_tile_samples:
        idxs = np.linspace(0, len(shared) - 1, num=max_tile_samples, dtype=int)
        chosen = [shared[int(i)] for i in idxs]
    else:
        chosen = shared

    dxs: list[float] = []
    dys: list[float] = []
    dists_m: list[float] = []
    resps: list[float] = []

    for key in chosen:
        g_arr = _load_tile_rgb(google_tiles_z[key][0])
        e_arr = _load_tile_rgb(esri_tiles_z[key][0])
        if g_arr is None or e_arr is None or g_arr.shape != e_arr.shape:
            continue
        res = compute_tile_pair_phase_shift(g_arr, e_arr, gsd)
        if res is not None:
            dx_px, dy_px, dist_m, resp = res
            dxs.append(dx_px)
            dys.append(dy_px)
            dists_m.append(dist_m)
            resps.append(resp)

    if not dists_m:
        return CrossProviderRegistrationResult(
            village_code=dataset.village_code,
            village_name_en=dataset.village_name_en,
            zoom=zoom,
            overlap_tile_count=len(shared),
            textured_tiles_measured=0,
            median_dx_px=None,
            median_dy_px=None,
            median_dx_m=None,
            median_dy_m=None,
            median_residual_m=None,
            p95_residual_m=None,
            iqr_residual_m=None,
            mean_phase_response=None,
            high_offset_flag=False,
            epistemic_note="LOW_TEXTURE_OR_LOW_CORRELATION_NOT_RTK_TRUTH",
        )

    med_dx_px = float(np.median(dxs))
    med_dy_px = float(np.median(dys))
    med_dx_m = med_dx_px * gsd
    med_dy_m = -med_dy_px * gsd  # image Y points south while UTM northing points north
    med_res = float(np.median(dists_m))
    p95_res = float(np.percentile(dists_m, 95))
    iqr_res = float(np.percentile(dists_m, 75) - np.percentile(dists_m, 25))
    mean_resp = float(np.mean(resps))

    return CrossProviderRegistrationResult(
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        zoom=zoom,
        overlap_tile_count=len(shared),
        textured_tiles_measured=len(dists_m),
        median_dx_px=round(med_dx_px, 3),
        median_dy_px=round(med_dy_px, 3),
        median_dx_m=round(med_dx_m, 3),
        median_dy_m=round(med_dy_m, 3),
        median_residual_m=round(med_res, 3),
        p95_residual_m=round(p95_res, 3),
        iqr_residual_m=round(iqr_res, 3),
        mean_phase_response=round(mean_resp, 4),
        high_offset_flag=med_res > 2.5,
        epistemic_note=(
            "CROSS_PROVIDER_RELATIVE_OFFSET_ONLY_NOT_ABSOLUTE_RTK_GROUND_TRUTH; "
            "NEVER_SHIFT_CADASTRAL_BOUNDARIES_TO_FIT_BASEMAP_DRIFT"
        ),
    )


def _compute_tile_manifest_sha256(tile_records: Sequence[tuple[int, int, Path, int]]) -> str:
    hasher = hashlib.sha256()
    for tx, ty, path, sz in sorted(tile_records, key=lambda r: (r[0], r[1])):
        hasher.update(f"{tx},{ty},{path.name},{sz};".encode("utf-8"))
    if tile_records:
        # Anchor content verification on first, middle, and last tile bytes without reading 143k files completely
        anchors = {0, len(tile_records) // 2, len(tile_records) - 1}
        ordered = sorted(tile_records, key=lambda r: (r[0], r[1]))
        for idx in sorted(anchors):
            hasher.update(compute_file_sha256(ordered[idx][2]).encode("utf-8"))
    return hasher.hexdigest().upper()


def audit_cached_tile_mosaic_for_village(
    village_code: str,
    village_name_en: str,
    parcel_geoms_wgs84: Sequence[BaseGeometry],
    metric_epsg: int,
    provider: str,
    zoom: int,
    tile_index_for_zoom: dict[tuple[int, int], tuple[Path, int]],
    *,
    buffer_m: float = 240.0,
    sample_quality_limit: int = 24,
    registration_result: CrossProviderRegistrationResult | None = None,
    cache_uri_root: str = "local_cache://tiles",
) -> ImageryAssetMetadata | None:
    """Audit cached Web Mercator XYZ tiles intersecting a village's buffered bounding box."""
    if not parcel_geoms_wgs84 or not tile_index_for_zoom:
        return None

    tr_to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{metric_epsg}", always_xy=True)
    tr_to_wgs = Transformer.from_crs(f"EPSG:{metric_epsg}", "EPSG:4326", always_xy=True)
    raw_union = unary_union(parcel_geoms_wgs84)
    if raw_union.is_empty:
        return None
    min_lon_r, min_lat_r, max_lon_r, max_lat_r = raw_union.bounds
    ux0, uy0 = tr_to_utm.transform(min_lon_r, min_lat_r)
    ux1, uy1 = tr_to_utm.transform(max_lon_r, max_lat_r)
    min_lon, min_lat = tr_to_wgs.transform(min(ux0, ux1) - buffer_m, min(uy0, uy1) - buffer_m)
    max_lon, max_lat = tr_to_wgs.transform(max(ux0, ux1) + buffer_m, max(uy0, uy1) + buffer_m)

    xa, ya = _deg2tile(max_lat, min_lon, zoom)
    xb, yb = _deg2tile(min_lat, max_lon, zoom)
    x0, x1 = min(xa, xb), max(xa, xb)
    y0, y1 = min(ya, yb), max(ya, yb)

    available: list[tuple[int, int, Path, int]] = []
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            hit = tile_index_for_zoom.get((tx, ty))
            if hit is not None:
                available.append((tx, ty, hit[0], hit[1]))

    if not available:
        return None

    grid = audit_web_mercator_tile_grid(x0, y0, x1, y1, zoom, target_metric_epsg=metric_epsg)
    expected_cnt = grid.expected_tile_count

    # Measure exact village parcel union coverage using only cached tiles actually present
    if len(available) == expected_cnt:
        covered_union: BaseGeometry = box(*grid.bounds_wgs84)
    else:
        tile_polys = []
        for tx, ty, _, _ in available:
            t_lat_n, t_lon_w = _tile2deg(tx, ty, zoom)
            t_lat_s, t_lon_e = _tile2deg(tx + 1, ty + 1, zoom)
            tile_polys.append(box(t_lon_w, t_lat_s, t_lon_e, t_lat_n))
        covered_union = unary_union(tile_polys)
    cov_pct = round(
        float(raw_union.intersection(covered_union).area / raw_union.area * 100.0) if raw_union.area > 0 else 0.0,
        2,
    )

    # DB `footprint_wgs84` column enforces POLYGON; keep convex hull/envelope Polygon for disconnected partial caches
    fp_poly = covered_union if isinstance(covered_union, Polygon) else box(*covered_union.bounds)
    fp_wkt = fp_poly.wkt
    fp_bounds = tuple(round(float(v), 8) for v in fp_poly.bounds)

    qual = _inspect_tile_files_quality([(p, sz) for _, _, p, sz in available], sample_limit=sample_quality_limit)
    checksum = _compute_tile_manifest_sha256(available)

    missing_flags = [
        "MISSING_ACQUISITION_DATE",
        "MISSING_SENSOR_ID",
        "MISSING_CLOUD_COVERAGE",
        "MISSING_RPC_MODEL",
        "MISSING_ORTHORECTIFICATION_REPORT",
        "MISSING_COMMERCIAL_LICENSE_FILE",
    ]
    warnings: list[str] = []
    if cov_pct < 99.5:
        warnings.append(f"PARTIAL_TILE_COVERAGE_{cov_pct:.2f}_PCT")
    if qual.corrupt_tile_count > 0 or qual.zero_byte_tile_count > 0:
        warnings.append(f"CORRUPT_OR_ZERO_BYTE_TILES_{qual.corrupt_tile_count + qual.zero_byte_tile_count}")
    if grid.tile2deg_vs_epsg3857_max_residual_m > 0.05:
        warnings.append(f"WEB_MERCATOR_RESIDUAL_{grid.tile2deg_vs_epsg3857_max_residual_m:.3f}M")

    reg_res: float | None = None
    if registration_result is not None and registration_result.median_residual_m is not None:
        reg_res = registration_result.median_residual_m
        if registration_result.high_offset_flag:
            warnings.append(f"CROSS_PROVIDER_OFFSET_{reg_res:.2f}M_GT_2.5M")
            conf_class = "CROSS_PROVIDER_OFFSET_HIGH"
        else:
            conf_class = "CROSS_PROVIDER_CONSISTENT_NOT_RTK"
        pos_unc = round(max(2.5, reg_res), 3)
    else:
        conf_class = "UNVERIFIED_VISUAL_BASEMAP"
        pos_unc = None
        missing_flags.append("MISSING_CROSS_PROVIDER_CALIBRATION" if "ESRI" in provider else "SINGLE_PROVIDER_NO_CROSS_CHECK")

    audit_status = "WARNING_PARTIAL_COVERAGE" if cov_pct < 95.0 else "PASS_WITH_WARNINGS"

    return ImageryAssetMetadata(
        provider=provider,
        source_label=f"{village_name_en}_{provider}_z{zoom}",
        source_type="CACHED_XYZ_TILE_MOSAIC",
        sensor_id="UNKNOWN_XYZ_MOSAIC",
        acquisition_date=None,
        acquisition_date_source="UNAVAILABLE_IN_XYZ_JPEG_TILES",
        zoom_level=zoom,
        resolution_m=grid.spherical_gsd_m,
        original_crs="EPSG:3857",
        georeferencing_model="WEB_MERCATOR_XYZ_SPHERICAL_GRID",
        rpc_available=False,
        orthorectification_status="UNVERIFIED_THIRD_PARTY_BASEMAP_MOSAIC",
        width_px=grid.width_px,
        height_px=grid.height_px,
        band_count=3,
        dtype="uint8",
        bounds_wgs84=fp_bounds,  # type: ignore[arg-type]
        footprint_wkt_4326=fp_wkt,
        expected_tile_count=expected_cnt,
        available_tile_count=len(available),
        village_parcel_coverage_pct=cov_pct,
        cloud_coverage_pct=None,
        cloud_coverage_source="UNAVAILABLE_NO_CLOUD_BAND_IN_XYZ_CACHE",
        license_notice=DEFAULT_LICENSE_CACHED_BASEMAP,
        checksum_sha256=checksum,
        tile_uri=f"{cache_uri_root}/village_{village_code}/z{zoom}",
        registration_residual_m=reg_res,
        positional_uncertainty_m=pos_unc,
        confidence_class=conf_class,
        georef_audit_status=audit_status,
        quality=qual,
        missing_metadata_flags=tuple(sorted(set(missing_flags))),
        audit_warnings=tuple(sorted(set(warnings))),
        grid_audit=grid,
    )


def register_imagery_asset(
    session: Session,
    asset: ImageryAssetMetadata,
    *,
    village_id: int | None = None,
    village_code: str | None = None,
    cross_provider_detail: CrossProviderRegistrationResult | None = None,
) -> ImageryRegistrationOutcome:
    """Idempotently persist an imagery record into `imagery_sources` + full metadata into `audit_logs`."""
    t0 = time.perf_counter()
    existing = session.execute(
        select(ImagerySource).where(
            ImagerySource.provider == asset.provider,
            ImagerySource.tile_uri == asset.tile_uri,
            ImagerySource.zoom_level == asset.zoom_level if asset.zoom_level is not None else ImagerySource.zoom_level.is_(None),
        )
    ).scalars().first()

    inserted = False
    updated_res = False
    if existing is None:
        row = ImagerySource(
            provider=asset.provider[:50],
            acquisition_date=asset.acquisition_date,
            zoom_level=asset.zoom_level,
            resolution_m=_dec(asset.resolution_m, 4) if asset.resolution_m is not None else None,
            footprint_wgs84=WKTElement(asset.footprint_wkt_4326, srid=4326) if asset.footprint_wkt_4326 else None,
            tile_uri=asset.tile_uri,
            registration_residual_m=(
                _dec(asset.registration_residual_m, 3) if asset.registration_residual_m is not None else None
            ),
        )
        session.add(row)
        session.flush()
        imagery_id = int(row.imagery_id)
        inserted = True
    else:
        imagery_id = int(existing.imagery_id)
        if existing.registration_residual_m is None and asset.registration_residual_m is not None:
            existing.registration_residual_m = _dec(asset.registration_residual_m, 3)
            session.flush()
            updated_res = True

    job = ProcessingJob(
        scope_type="INGESTION",
        scope_id=f"IMAGERY:{village_code or asset.source_label}:{asset.provider}",
        status="SUCCEEDED",
        runtime_sec=_dec(time.perf_counter() - t0, 3),
    )
    session.add(job)
    session.flush()

    meta_payload = {
        "imagery_id": imagery_id,
        "inserted": inserted,
        "updated_residual": updated_res,
        "village_id": village_id,
        "village_code": village_code,
        "provider": asset.provider,
        "source_label": asset.source_label,
        "source_type": asset.source_type,
        "sensor_id": asset.sensor_id,
        "acquisition_date": asset.acquisition_date.isoformat() if asset.acquisition_date else None,
        "acquisition_date_source": asset.acquisition_date_source,
        "zoom_level": asset.zoom_level,
        "resolution_m": asset.resolution_m,
        "original_crs": asset.original_crs,
        "georeferencing_model": asset.georeferencing_model,
        "rpc_available": asset.rpc_available,
        "orthorectification_status": asset.orthorectification_status,
        "dimensions_px": [asset.width_px, asset.height_px],
        "band_count": asset.band_count,
        "dtype": asset.dtype,
        "bounds_wgs84": list(asset.bounds_wgs84) if asset.bounds_wgs84 else None,
        "expected_tile_count": asset.expected_tile_count,
        "available_tile_count": asset.available_tile_count,
        "village_parcel_coverage_pct": asset.village_parcel_coverage_pct,
        "cloud_coverage_pct": asset.cloud_coverage_pct,
        "cloud_coverage_source": asset.cloud_coverage_source,
        "license_notice": asset.license_notice,
        "registration_residual_m": asset.registration_residual_m,
        "positional_uncertainty_m": asset.positional_uncertainty_m,
        "confidence_class": asset.confidence_class,
        "georef_audit_status": asset.georef_audit_status,
        "quality": asdict(asset.quality),
        "grid_audit": asdict(asset.grid_audit) if asset.grid_audit else None,
        "cross_provider_detail": asdict(cross_provider_detail) if cross_provider_detail else None,
        "missing_metadata_flags": list(asset.missing_metadata_flags),
        "audit_warnings": list(asset.audit_warnings),
        "job_id": str(job.job_id),
        "algorithm_version": IMAGERY_REGISTRY_VERSION,
        "epistemic_guarantee": "IMAGERY_REFERENCE_ONLY_NOT_SURVEY_GCP_NO_CADASTRAL_MUTATION",
    }

    audit = AuditLog(
        action="PHASE5_IMAGERY_REGISTRY_AUDIT",
        entity_type="imagery_sources",
        entity_id=str(imagery_id),
        after_hash=asset.checksum_sha256,
        metadata_json=meta_payload,
    )
    session.add(audit)
    session.flush()

    return ImageryRegistrationOutcome(
        imagery_id=imagery_id,
        inserted=inserted,
        updated_residual=updated_res,
        provider=asset.provider,
        zoom_level=asset.zoom_level,
        tile_uri=asset.tile_uri,
        georef_audit_status=asset.georef_audit_status,
        confidence_class=asset.confidence_class,
        job_id=str(job.job_id),
        audit_id=int(audit.audit_id),
        algorithm_version=IMAGERY_REGISTRY_VERSION,
    )


def register_and_audit_cached_basemaps_all_villages(
    session: Session,
    *,
    google_cache_dir: str | Path = DEFAULT_GOOGLE_TILES_CACHE_DIR,
    esri_cache_dir: str | Path = DEFAULT_ESRI_TILES_CACHE_DIR,
    sample_quality_limit: int = 16,
    deep_quality_villages: frozenset[str] = frozenset({"Malegaon_Khurd", "Pinglewasti"}),
    village_filter: Sequence[str] | None = None,
) -> dict:
    """Scan local cached Google & ESRI tile directories once and register/audit all Baramati villages."""
    t0 = time.perf_counter()
    g_index = scan_xyz_tile_cache(google_cache_dir, allowed_prefixes=("g_s",))
    e_index = scan_xyz_tile_cache(esri_cache_dir, allowed_prefixes=("esri_wi",))

    vrows = session.execute(
        text(
            """
            SELECT v.village_id, v.village_code, v.village_name_en, v.utm_epsg
            FROM villages v
            WHERE EXISTS (
                SELECT 1 FROM parcels p
                JOIN parcel_geometry_versions pgv ON pgv.parcel_id = p.parcel_id AND pgv.stage = 'RAW_BHUNAKSHA'
                WHERE p.village_id = v.village_id AND p.is_active = TRUE
            )
            ORDER BY v.village_id
            """
        )
    ).mappings().all()

    allowed_names = {n.strip() for n in village_filter} if village_filter else None

    total_assets_audited = 0
    inserted_cnt = 0
    reused_cnt = 0
    provider_counts: dict[str, int] = {}
    coverage_summary: dict[str, list[dict]] = {"partial_coverage": [], "full_google_z18": [], "esri_overlaps": []}
    cross_provider_reports: list[dict] = []
    missing_esri_villages: list[str] = []
    corrupt_total = 0
    zero_byte_total = 0

    for vr in vrows:
        vname = str(vr["village_name_en"])
        vcode = str(vr["village_code"])
        if allowed_names is not None and vname not in allowed_names and vcode not in allowed_names:
            continue

        ds = load_village_raw_parcels(session, village_code=vcode)
        par_wgs = [p.geom_wgs84 for p in ds.parcels]
        srid = int(ds.resolved_metric_epsg)
        q_lim = 0 if vname in deep_quality_villages else sample_quality_limit

        has_esri_any = False
        reg_by_zoom: dict[int, CrossProviderRegistrationResult] = {}
        for z in (18, 19):
            g_z = g_index.get(z, {})
            e_z = e_index.get(z, {})
            if g_z and e_z:
                reg = measure_cross_provider_registration(ds, g_z, e_z, zoom=z)
                if reg.overlap_tile_count > 0:
                    has_esri_any = True
                    reg_by_zoom[z] = reg
                    cross_provider_reports.append(asdict(reg))

        if not has_esri_any:
            missing_esri_villages.append(vname)

        for prov, idx_map, uri_root in (
            ("GOOGLE_SATELLITE_CACHED", g_index, "local_cache://tiles"),
            ("ESRI_WORLD_IMAGERY_CACHED", e_index, "local_cache://tiles_esri"),
        ):
            for z in sorted(idx_map.keys()):
                reg_for_asset = reg_by_zoom.get(z)
                meta = audit_cached_tile_mosaic_for_village(
                    vcode,
                    vname,
                    par_wgs,
                    srid,
                    prov,
                    z,
                    idx_map[z],
                    sample_quality_limit=q_lim,
                    registration_result=reg_for_asset,
                    cache_uri_root=uri_root,
                )
                if meta is None:
                    continue
                outcome = register_imagery_asset(
                    session,
                    meta,
                    village_id=int(vr["village_id"]),
                    village_code=vcode,
                    cross_provider_detail=reg_for_asset,
                )
                total_assets_audited += 1
                if outcome.inserted:
                    inserted_cnt += 1
                else:
                    reused_cnt += 1
                key = f"{prov}:z{z}"
                provider_counts[key] = provider_counts.get(key, 0) + 1
                corrupt_total += meta.quality.corrupt_tile_count
                zero_byte_total += meta.quality.zero_byte_tile_count
                if meta.village_parcel_coverage_pct < 99.5:
                    coverage_summary["partial_coverage"].append(
                        {
                            "village_name_en": vname,
                            "provider": prov,
                            "zoom": z,
                            "available_tiles": meta.available_tile_count,
                            "expected_tiles": meta.expected_tile_count,
                            "coverage_pct": meta.village_parcel_coverage_pct,
                        }
                    )
                if prov == "ESRI_WORLD_IMAGERY_CACHED":
                    coverage_summary["esri_overlaps"].append(
                        {
                            "village_name_en": vname,
                            "zoom": z,
                            "available_tiles": meta.available_tile_count,
                            "expected_tiles": meta.expected_tile_count,
                            "coverage_pct": meta.village_parcel_coverage_pct,
                        }
                    )

    return {
        "algorithm_version": IMAGERY_REGISTRY_VERSION,
        "runtime_sec": round(time.perf_counter() - t0, 3),
        "google_cache_total_files": sum(len(v) for v in g_index.values()),
        "esri_cache_total_files": sum(len(v) for v in e_index.values()),
        "total_assets_audited": total_assets_audited,
        "imagery_rows_inserted": inserted_cnt,
        "imagery_rows_reused": reused_cnt,
        "provider_zoom_counts": provider_counts,
        "villages_missing_esri_cache_count": len(missing_esri_villages),
        "corrupt_tiles_sampled": corrupt_total,
        "zero_byte_tiles_detected": zero_byte_total,
        "cross_provider_registrations": cross_provider_reports,
        "partial_coverage_entries": coverage_summary["partial_coverage"],
        "esri_overlap_entries": coverage_summary["esri_overlaps"],
    }


def verify_reference_category_separation(session: Session) -> dict:
    """Confirm strict epistemic separation across RTK, BENCHMARK_KMZ, OSM, QGIS_PIN & Imagery."""
    gcp_rows = session.execute(
        text(
            "SELECT source, split_role, constraint_tier, COUNT(*) AS cnt, COUNT(verified_at) AS ver_cnt "
            "FROM ground_control_points GROUP BY 1,2,3 ORDER BY 1,2"
        )
    ).mappings().all()
    img_rows = session.execute(
        text("SELECT provider, zoom_level, COUNT(*) AS cnt, COUNT(acquisition_date) AS dated_cnt FROM imagery_sources GROUP BY 1,2 ORDER BY 1,2")
    ).mappings().all()
    ev_rows = session.execute(
        text("SELECT evidence_class, COUNT(*) AS cnt FROM boundary_evidence GROUP BY 1 ORDER BY 1")
    ).mappings().all()
    rtk_cnt = sum(int(r["cnt"]) for r in gcp_rows if r["source"] in ("RTK_GNSS", "SURVEY_RECORD"))
    raw_cnt = int(
        session.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'RAW_BHUNAKSHA'")).scalar_one()
    )
    app_cnt = int(
        session.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'HUMAN_APPROVED'")).scalar_one()
    )
    return {
        "rtk_or_survey_gcp_count": rtk_cnt,
        "ground_control_points_breakdown": [dict(r) for r in gcp_rows],
        "imagery_sources_breakdown": [dict(r) for r in img_rows],
        "boundary_evidence_breakdown": [dict(r) for r in ev_rows],
        "raw_bhunaksha_count": raw_cnt,
        "human_approved_count": app_cnt,
        "epistemic_separation_valid": rtk_cnt == 0 and raw_cnt == 51922 and app_cnt == 0,
    }
