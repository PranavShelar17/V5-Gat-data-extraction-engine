"""Non-Dilated BhuNaksha WMS Corridor Recovery Engine (ACIS V6 Phase 5.3).

Strict Protection & Geometric Fidelity Guarantees:
  - Extracts corridor components directly from raw WMS interior pixels (`village_alpha & ~green_borders`)
    using ZERO morphological dilation (`cv2.dilate` is never called on corridors or border masks).
  - Applies Zhang-Suen morphological thinning & Euclidean distance transform (`cv2.distanceTransform`)
    exclusively to measure width morphology and extract centerlines without expanding or buffering polygons.
  - Never snaps, shifts, clips, or edits `RAW_BHUNAKSHA` (`SQLITE_GAT`) cadastral geometries.
  - Persists recovered polygons strictly under `stage = 'WMS_RECOVERED'`, `source_authority = 'RASTER_RECOVERED'`
    linked to non-SQLite corridor kinds (`ROAD`, `CANAL`, `RIVER`, `PUBLIC_UNNUMBERED`, `SPLIT_GAT`),
    and persists thinned centerlines into `boundary_evidence` with explicit semantic & uncertain classes.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import math
from pathlib import Path
import re
import time
from typing import Sequence

import cv2
from geoalchemy2.elements import WKTElement
import numpy as np
from PIL import Image
from pyproj import Transformer
from scipy.optimize import minimize
import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import orient, unary_union
from shapely.validation import make_valid
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.alignment.boundary_evidence import (
    ImageryObservation,
    LandCoverClassification,
    _persist_evidence_lines_idempotent,
    zhang_suen_thinning,
)
from app.alignment.gcp_ingestion import _dec
from app.core.config import ACIS_V6_ROOT
from app.gis.raw_geometry import RawVillageDataset
from app.ingestion.base import compute_file_sha256
from app.models.admin_cadastral import Parcel
from app.models.geometry_topology import ParcelGeometryVersion
from app.models.governance import AuditLog, ProcessingJob

WMS_RECOVERY_VERSION = "v6_phase5_wms_nondilated_1.0"
DEFAULT_WMS_CACHE_DIR = (
    ACIS_V6_ROOT.parent / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "data_cache" / "wms"
)


@dataclass(frozen=True)
class WmsCacheTriple:
    """Verified local BhuNaksha WMS PNG triple (`def`, `tan`, `plt`) for one village."""

    village_code: str
    def_path: Path
    tan_path: Path
    plt_path: Path
    width_px: int
    height_px: int
    source_sha256: str


@dataclass(frozen=True)
class WmsCalibrationResult:
    """Read-only raster GetMap extent calibration (zero modification to SQLite/RAW_BHUNAKSHA)."""

    bx0: float
    by0: float
    bx1: float
    by1: float
    width_px: int
    height_px: int
    resolution_m_per_px: float
    hit_rate_before: float
    hit_rate_after: float
    fitted_shift_m: float
    calibration_confidence: float
    low_georef_flag: bool


@dataclass(frozen=True)
class RecoveredWmsCorridorFeature:
    """Single non-dilated WMS recovered corridor or public polygon with full provenance."""

    parcel_kind: str
    evidence_class: str
    polygon_wgs84: Polygon
    polygon_utm: Polygon
    centerlines_utm: tuple[LineString, ...]
    area_sqm: float
    skeleton_length_m: float
    mean_width_m: float
    max_width_m: float
    width_cv: float
    elongation_ratio: float
    sinuosity_ratio: float
    veg_fraction: float
    water_fraction: float
    road_fraction: float
    plot_label_px: int
    confidence: float
    uncertainty_reason: str | None


@dataclass(frozen=True)
class WmsVillageExtractionBundle:
    """All extracted non-dilated WMS features and audit summaries for one village."""

    village_id: int
    village_code: str
    village_name_en: str
    wms_available: bool
    source_sha256: str | None
    calibration: WmsCalibrationResult | None
    features: tuple[RecoveredWmsCorridorFeature, ...]
    status_note: str


@dataclass(frozen=True)
class WmsPersistenceSummary:
    """Database persistence & idempotency metrics for one village's WMS recovery."""

    village_id: int
    village_code: str
    village_name_en: str
    wms_available: bool
    calibration_confidence: float | None
    resolution_m_per_px: float | None
    polygons_inserted: int
    polygons_reused: int
    evidence_lines_inserted: int
    evidence_lines_skipped_dup: int
    counts_by_parcel_kind: dict[str, int]
    counts_by_evidence_class: dict[str, int]
    total_recovered_area_ha: float
    status_note: str
    job_id: str
    runtime_sec: float


def scan_wms_cache_triples(wms_cache_dir: str | Path = DEFAULT_WMS_CACHE_DIR) -> dict[str, WmsCacheTriple]:
    """Scan local WMS PNG cache cleanly, selecting highest-resolution valid `(def, tan, plt)` triples."""
    root = Path(wms_cache_dir)
    if not root.exists():
        return {}
    by_vc: dict[str, dict[tuple[int, int], dict[str, Path]]] = {}
    pat = re.compile(r"^([0-9]+)_(def|tan|plt)_(\d+)x(\d+)\.png$", re.IGNORECASE)
    for p in root.iterdir():
        if not p.is_file():
            continue
        m = pat.match(p.name)
        if not m:
            continue
        vc, kind, w, h = m.group(1), m.group(2).lower(), int(m.group(3)), int(m.group(4))
        by_vc.setdefault(vc, {}).setdefault((w, h), {})[kind] = p

    triples: dict[str, WmsCacheTriple] = {}
    for vc, res_map in sorted(by_vc.items()):
        complete = [(wh, files) for wh, files in res_map.items() if {"def", "tan", "plt"}.issubset(files)]
        if not complete:
            continue
        (w_px, h_px), files = max(complete, key=lambda item: (item[0][0] * item[0][1], item[0][0]))
        h_all = hashlib.sha256()
        for k in ("def", "tan", "plt"):
            h_all.update(compute_file_sha256(files[k]).encode("utf-8"))
        triples[vc] = WmsCacheTriple(
            village_code=vc,
            def_path=files["def"],
            tan_path=files["tan"],
            plt_path=files["plt"],
            width_px=w_px,
            height_px=h_px,
            source_sha256=h_all.hexdigest().upper(),
        )
    return triples


def calibrate_wms_georef_readonly(
    wms_def: np.ndarray,
    wms_tan: np.ndarray,
    dataset: RawVillageDataset,
    *,
    pad_deg: float = 0.0012,
) -> WmsCalibrationResult:
    """Recover ungeoreferenced GeoServer WMS GetMap bbox without touching RAW_BHUNAKSHA coordinates."""
    H, W = wms_def.shape[:2]
    bnds = [p.geom_wgs84.bounds for p in dataset.parcels]
    xmin = min(b[0] for b in bnds)
    ymin = min(b[1] for b in bnds)
    xmax = max(b[2] for b in bnds)
    ymax = max(b[3] for b in bnds)

    bx0_init, by0_init = xmin - pad_deg, ymin - pad_deg
    bx1_init, by1_init = xmax + pad_deg, ymax + pad_deg
    cos_lat = math.cos(math.radians(0.5 * (by0_init + by1_init)))
    width_m = (bx1_init - bx0_init) * 111320.0 * cos_lat
    height_m = (by1_init - by0_init) * 110680.0
    res_m = round(0.5 * (width_m / W + height_m / H), 4)

    green_raw = (
        (wms_def[:, :, 3] > 100)
        & (wms_def[:, :, 1] > 140)
        & (wms_def[:, :, 0] < 130)
        & (wms_def[:, :, 2] < 130)
    ).astype(np.uint8)
    # Blur used purely as a scalar similarity score during image-box fitting (never exported/saved!)
    bg_m = cv2.GaussianBlur(green_raw.astype(np.float32), (0, 0), sigmaX=2.5)
    bg_f = cv2.GaussianBlur(green_raw.astype(np.float32), (0, 0), sigmaX=1.5)
    # Euclidean distance <= 3.0 px evaluation tolerance without using morphological dilation
    inv_green = (1 - green_raw).astype(np.uint8)
    g_hit_3px = cv2.distanceTransform(inv_green, cv2.DIST_L2, 3) <= 3.0

    sample_pts: list[tuple[float, float]] = []
    for p in dataset.parcels:
        g = p.geom_wgs84
        poly = max(g.geoms, key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
        coords = list(poly.exterior.coords)
        step = max(1, len(coords) // 10)
        sample_pts.extend(coords[::step])
    b_pts = np.asarray(sample_pts, dtype=np.float64)

    def _hit_rate(cx0: float, cy1: float, slon: float, slat: float) -> float:
        px = np.rint((b_pts[:, 0] - cx0) / slon * W).astype(np.int32)
        py = np.rint((cy1 - b_pts[:, 1]) / slat * H).astype(np.int32)
        ok = (px >= 0) & (px < W) & (py >= 0) & (py < H)
        if not np.any(ok):
            return 0.0
        return float(g_hit_3px[py[ok], px[ok]].sum()) / float(len(b_pts))

    slon_sql = (xmax - xmin) + 2.0 * pad_deg
    slat_sql = (ymax - ymin) + 2.0 * pad_deg
    hit_before = _hit_rate(bx0_init, by1_init, slon_sql, slat_sql)

    if hit_before >= 0.85:
        return WmsCalibrationResult(
            bx0=bx0_init,
            by0=by0_init,
            bx1=bx1_init,
            by1=by1_init,
            width_px=W,
            height_px=H,
            resolution_m_per_px=res_m,
            hit_rate_before=round(hit_before, 4),
            hit_rate_after=round(hit_before, 4),
            fitted_shift_m=0.0,
            calibration_confidence=round(hit_before, 4),
            low_georef_flag=False,
        )

    span_cands = [(slon_sql, slat_sql)]
    ys_t, xs_t = np.where(wms_tan[:, :, 3] > 180)
    if len(xs_t) > 0:
        left, right = float(xs_t.min()), float(W - 1 - xs_t.max())
        top, bot = float(ys_t.min()), float(H - 1 - ys_t.max())
        if abs(left - right) <= 10.0 and abs(top - bot) <= 10.0 and min(left, right, top, bot) >= 10.0:
            span_cands.insert(0, (pad_deg * W / (0.5 * (left + right)), pad_deg * H / (0.5 * (top + bot))))

    best_score = -1.0
    best_cfg = (bx0_init, by1_init, slon_sql, slat_sql)
    for slon_c, slat_c in span_cands:
        for dx_m in range(-150, 151, 10):
            cx0 = xmin - pad_deg + dx_m / (111320.0 * cos_lat)
            px = np.clip(np.rint((b_pts[:, 0] - cx0) / slon_c * W).astype(np.int32), 0, W - 1)
            for dy_m in range(-150, 151, 10):
                cy1 = ymax + pad_deg + dy_m / 110680.0
                py = np.clip(np.rint((cy1 - b_pts[:, 1]) / slat_c * H).astype(np.int32), 0, H - 1)
                sc = float(bg_m[py, px].mean())
                if sc > best_score:
                    best_score = sc
                    best_cfg = (cx0, cy1, slon_c, slat_c)

    cx0_b, cy1_b, slon_b, slat_b = best_cfg
    res_opt = minimize(
        lambda pr: -float(
            bg_f[
                np.clip(np.rint((pr[1] - b_pts[:, 1]) / slat_b * H).astype(np.int32), 0, H - 1),
                np.clip(np.rint((b_pts[:, 0] - pr[0]) / slon_b * W).astype(np.int32), 0, W - 1),
            ].mean()
        ),
        [cx0_b, cy1_b],
        method="Nelder-Mead",
        options={"maxiter": 120},
    )
    bx0_f, by1_f = float(res_opt.x[0]), float(res_opt.x[1])
    bx1_f, by0_f = bx0_f + slon_b, by1_f - slat_b
    hit_after = _hit_rate(bx0_f, by1_f, slon_b, slat_b)

    shift_x_m = (bx0_f - bx0_init) * 111320.0 * cos_lat
    shift_y_m = (by1_f - by1_init) * 110680.0
    fitted_shift = round(math.hypot(shift_x_m, shift_y_m), 3)
    res_m_f = round(0.5 * (slon_b * 111320.0 * cos_lat / W + slat_b * 110680.0 / H), 4)

    return WmsCalibrationResult(
        bx0=bx0_f,
        by0=by0_f,
        bx1=bx1_f,
        by1=by1_f,
        width_px=W,
        height_px=H,
        resolution_m_per_px=res_m_f,
        hit_rate_before=round(hit_before, 4),
        hit_rate_after=round(hit_after, 4),
        fitted_shift_m=fitted_shift,
        calibration_confidence=round(hit_after, 4),
        low_georef_flag=hit_after < 0.55,
    )


def _trace_skeleton_lines_utm(
    skel: np.ndarray,
    *,
    x_off: int,
    y_off: int,
    bx0: float,
    by1: float,
    slon: float,
    slat: float,
    W: int,
    H: int,
    to_utm: Transformer,
    min_len_m: float = 10.0,
) -> tuple[LineString, ...]:
    """Trace unique non-doubled skeleton centerlines splitting at junctions."""
    sk = (skel > 0).astype(np.uint8)
    if int(sk.sum()) < 4:
        return ()
    # Count 8-connected neighbors; split at junctions (deg >= 3) so branches trace linearly without loops
    nb = cv2.filter2D(sk, cv2.CV_8U, np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], dtype=np.uint8))
    branches = ((sk > 0) & (nb <= 2)).astype(np.uint8)
    n_br, br_lbl, br_stats, _ = cv2.connectedComponentsWithStats(branches, connectivity=8)

    lines: list[LineString] = []
    for bid in range(1, n_br):
        if int(br_stats[bid, cv2.CC_STAT_AREA]) < 6:
            continue
        ys_b, xs_b = np.where(br_lbl == bid)
        # Nearest-neighbor ordered greedy chain walk starting from a degree-1 endpoint if available
        pts_rc = list(zip(xs_b.tolist(), ys_b.tolist()))
        pt_set = set(pts_rc)
        endpoints = [
            p
            for p in pts_rc
            if sum(1 for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx or dy) and (p[0] + dx, p[1] + dy) in pt_set) <= 1
        ]
        cur = endpoints[0] if endpoints else pts_rc[0]
        ordered = [cur]
        pt_set.remove(cur)
        while pt_set:
            px, py = cur
            nxt = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    cand = (px + dx, py + dy)
                    if cand in pt_set:
                        nxt = cand
                        break
                if nxt is not None:
                    break
            if nxt is None:
                # Jump to closest remaining point within small 3px gap or finish chain
                best = min(pt_set, key=lambda q: (q[0] - px) ** 2 + (q[1] - py) ** 2)
                if (best[0] - px) ** 2 + (best[1] - py) ** 2 > 16:
                    break
                nxt = best
            ordered.append(nxt)
            pt_set.remove(nxt)
            cur = nxt

        if len(ordered) < 4:
            continue
        arr = np.asarray(ordered, dtype=np.float64) - 2.0 + np.array([x_off + 0.5, y_off + 0.5])
        lons = bx0 + (arr[:, 0] / W) * slon
        lats = by1 - (arr[:, 1] / H) * slat
        ux, uy = to_utm.transform(lons, lats)
        ls = LineString(np.column_stack([ux, uy])).simplify(0.8, preserve_topology=False)
        if not ls.is_empty and ls.geom_type == "LineString" and ls.length >= min_len_m:
            lines.append(ls)
    return tuple(lines)


def _sample_satellite_cues_in_box(
    obs: ImageryObservation,
    lc: LandCoverClassification,
    lon0: float,
    lat0: float,
    lon1: float,
    lat1: float,
) -> tuple[float, float, float] | None:
    if lon1 <= obs.tl_lon or lon0 >= obs.br_lon or lat1 <= obs.br_lat or lat0 >= obs.tl_lat:
        return None
    h, w = obs.rgb_uint8.shape[:2]

    def _merc_y(lat_d: float) -> float:
        return math.log(math.tan(math.pi / 4.0 + math.radians(lat_d) / 2.0))

    ym_top, ym_bot = _merc_y(obs.tl_lat), _merc_y(obs.br_lat)
    px0 = max(0, min(w - 1, int((lon0 - obs.tl_lon) / max(1e-12, obs.br_lon - obs.tl_lon) * w)))
    px1 = max(px0 + 1, min(w, int(math.ceil((lon1 - obs.tl_lon) / max(1e-12, obs.br_lon - obs.tl_lon) * w))))
    py0 = max(0, min(h - 1, int((ym_top - _merc_y(lat1)) / max(1e-12, ym_top - ym_bot) * h)))
    py1 = max(py0 + 1, min(h, int(math.ceil((ym_top - _merc_y(lat0)) / max(1e-12, ym_top - ym_bot) * h))))

    vm = obs.valid_mask[py0:py1, px0:px1]
    if not np.any(vm):
        return None
    veg = float(lc.vegetation_mask[py0:py1, px0:px1][vm].mean())
    wat = float(lc.water_cue_mask[py0:py1, px0:px1][vm].mean())
    rd = float(lc.road_cue_mask[py0:py1, px0:px1][vm].mean())
    return veg, wat, rd


def _classify_corridor_feature(
    *,
    mean_width_m: float,
    max_width_m: float,
    width_cv: float,
    elongation: float,
    sinuosity: float,
    area_sqm: float,
    plot_label_px: int,
    sat_cues: tuple[float, float, float] | None,
    low_georef_flag: bool,
) -> tuple[str, str, float, str | None]:
    """Classify extracted non-dilated WMS feature explicitly into road, canal, river, vegetation, split, or uncertain."""
    veg_f, wat_f, rd_f = sat_cues if sat_cues is not None else (0.0, 0.0, 0.0)

    if low_georef_flag:
        return "PUBLIC_UNNUMBERED", "WMS_UNCERTAIN_CORRIDOR", 0.35, "LOW_WMS_BBOX_GEOREF_CONFIDENCE"

    if plot_label_px >= 14 and elongation < 3.0:
        return "SPLIT_GAT", "WMS_UNCERTAIN_CORRIDOR", 0.62, "WHITE_PLOT_TEXT_DETECTED_NEEDS_LABEL_CHECK"

    is_linear = elongation >= 2.0
    if not is_linear:
        if sat_cues is not None and veg_f >= 0.45:
            return "PUBLIC_UNNUMBERED", "WMS_VEGETATION_CORRIDOR", 0.55, "NON_LINEAR_VEGETATED_PUBLIC_PARCEL"
        return "PUBLIC_UNNUMBERED", "WMS_UNCERTAIN_CORRIDOR", 0.45, "COMPACT_PUBLIC_PARCEL_NOT_LINEAR_CORRIDOR"

    # River / major drainage stream: genuinely wide channel (>24m mean or >42m max width) with water or high irregularity
    if mean_width_m > 24.0 or (max_width_m > 42.0 and (wat_f >= 0.04 or width_cv >= 0.40)):
        conf = 0.72 if sat_cues and wat_f >= 0.04 else 0.58
        return "RIVER", "WMS_RIVER_CORRIDOR", conf, None if sat_cues else "CLASSIFIED_BY_MORPHOLOGY_ONLY"

    # Canal: constant-width waterway / canal bank cue
    if sat_cues is not None and wat_f >= 0.08 and wat_f >= rd_f and width_cv <= 0.42:
        return "CANAL", "WMS_CANAL_CORRIDOR", 0.70, None

    # Vegetated unnumbered linear greenbelt / nala without road surface
    if sat_cues is not None and veg_f >= 0.50 and rd_f < 0.06:
        return "PUBLIC_UNNUMBERED", "WMS_VEGETATION_CORRIDOR", 0.52, "LINEAR_CORRIDOR_VEGETATION_COVERED"

    # Narrow-to-medium linear transport corridor (village / shiv / MDR / highway right-of-way)
    if mean_width_m <= 22.0 and max_width_m <= 38.0:
        if sat_cues is not None and rd_f >= 0.05:
            return "ROAD", "WMS_ROAD_CORRIDOR", 0.76, None
        if width_cv <= 0.48:
            return "ROAD", "WMS_ROAD_CORRIDOR", 0.64, "MORPHOLOGICAL_ROAD_WIDTH_NO_ASPHALT_CONFIRMATION"
        return "PUBLIC_UNNUMBERED", "WMS_UNCERTAIN_CORRIDOR", 0.44, "AMBIGUOUS_LINEAR_CORRIDOR_EVIDENCE"

    return "PUBLIC_UNNUMBERED", "WMS_UNCERTAIN_CORRIDOR", 0.40, "MIXED_MORPHOLOGY_AND_SPECTRAL_CUES"


def extract_nondilated_wms_corridors(
    wms_def: np.ndarray,
    wms_tan: np.ndarray,
    wms_plt: np.ndarray,
    dataset: RawVillageDataset,
    *,
    triple_sha256: str | None = None,
    google_obs: ImageryObservation | None = None,
    landcover: LandCoverClassification | None = None,
    min_area_px: int = 35,
    max_raw_overlap_ratio: float = 0.50,
) -> WmsVillageExtractionBundle:
    """Extract non-dilated WMS polygons & thinned corridor centerlines preserving raw boundaries."""
    if wms_def.shape[:2] != wms_tan.shape[:2] or wms_def.shape[:2] != wms_plt.shape[:2]:
        return WmsVillageExtractionBundle(
            village_id=dataset.village_id,
            village_code=dataset.village_code,
            village_name_en=dataset.village_name_en,
            wms_available=False,
            source_sha256=triple_sha256,
            calibration=None,
            features=(),
            status_note="UNSUPPORTED_MISMATCHED_WMS_LAYER_DIMENSIONS",
        )

    cal = calibrate_wms_georef_readonly(wms_def, wms_tan, dataset)
    H, W = wms_def.shape[:2]
    bx0, by0, bx1, by1 = cal.bx0, cal.by0, cal.bx1, cal.by1
    slon, slat = bx1 - bx0, by1 - by0
    px_res_m = cal.resolution_m_per_px

    # Strict NO-DILATION extraction directly on raw interior pixels
    village_alpha = wms_tan[:, :, 3] > 180
    r_d, g_d, b_d, a_d = wms_def[:, :, 0], wms_def[:, :, 1], wms_def[:, :, 2], wms_def[:, :, 3]
    green_borders = (a_d > 100) & (g_d > 140) & (r_d < 130) & (b_d < 130)
    interiors = (village_alpha & (~green_borders)).astype(np.uint8)
    plot_white = (
        (wms_plt[:, :, 3] > 150) & (wms_plt[:, :, 0] > 200) & (wms_plt[:, :, 1] > 200) & (wms_plt[:, :, 2] > 200)
    )

    # Render RAW_BHUNAKSHA SQLite parcels cleanly into comparison mask without altering SQLite geometries
    sqlite_mask = np.zeros((H, W), dtype=np.uint8)
    for p in dataset.parcels:
        g = p.geom_wgs84
        polys = list(g.geoms) if g.geom_type == "MultiPolygon" else ([g] if g.geom_type == "Polygon" else [])
        for poly in polys:
            if poly.is_empty:
                continue
            pts = np.asarray(poly.exterior.coords, dtype=np.float64)
            pts_px = np.column_stack([(pts[:, 0] - bx0) / slon * W, (by1 - pts[:, 1]) / slat * H])
            cv2.fillPoly(sqlite_mask, [np.rint(pts_px).astype(np.int32)], 1)

    n_comp, labels, stats_cc, _ = cv2.connectedComponentsWithStats(interiors, connectivity=4)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{dataset.resolved_metric_epsg}", always_xy=True)

    def _px_to_wgs84_ring(arr_px: np.ndarray) -> list[tuple[float, float]]:
        xs = bx0 + (arr_px[:, 0] / W) * slon
        ys = by1 - (arr_px[:, 1] / H) * slat
        ring = [(float(x), float(y)) for x, y in zip(xs, ys)]
        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])
        return ring

    features: list[RecoveredWmsCorridorFeature] = []
    for cid in range(1, n_comp):
        area_px = int(stats_cc[cid, cv2.CC_STAT_AREA])
        if area_px < min_area_px:
            continue
        x, y, bw, bh, _ = [int(v) for v in stats_cc[cid]]
        comp_crop = (labels[y : y + bh, x : x + bw] == cid).astype(np.uint8)
        ov_ratio = int((comp_crop & sqlite_mask[y : y + bh, x : x + bw]).sum()) / float(area_px)
        if ov_ratio >= max_raw_overlap_ratio:
            continue

        # Zero-value 2px border purely so boundary contours touching crop edges close accurately (NO dilation!)
        pad_c = np.pad(comp_crop, 2, mode="constant", constant_values=0)
        cnts, hier = cv2.findContours(pad_c, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        outer_idx = max(range(len(cnts)), key=lambda idx_c: cv2.contourArea(cnts[idx_c]))
        outer_cnt = cnts[outer_idx]
        if len(outer_cnt) < 3:
            continue

        ext_px = outer_cnt[:, 0, :].astype(np.float64) - 2.0 + np.array([x + 0.5, y + 0.5])
        ext_ring = _px_to_wgs84_ring(ext_px)
        hole_rings: list[list[tuple[float, float]]] = []
        if hier is not None:
            for cidx, h_info in enumerate(hier[0]):
                if h_info[3] == outer_idx and len(cnts[cidx]) >= 4 and cv2.contourArea(cnts[cidx]) >= 25.0:
                    hp = cnts[cidx][:, 0, :].astype(np.float64) - 2.0 + np.array([x + 0.5, y + 0.5])
                    hole_rings.append(_px_to_wgs84_ring(hp))

        if len(ext_ring) < 4:
            continue
        poly_wgs = Polygon(ext_ring, hole_rings if hole_rings else None).simplify(1.1 * (slon / W), preserve_topology=True)
        if not poly_wgs.is_valid:
            mv = make_valid(poly_wgs)
            if mv.geom_type == "Polygon":
                poly_wgs = mv
            elif hasattr(mv, "geoms"):
                polys_v = [g for g in mv.geoms if g.geom_type == "Polygon" and g.area > 0]
                poly_wgs = max(polys_v, key=lambda g: g.area) if polys_v else Polygon()
        if poly_wgs.is_empty or poly_wgs.geom_type != "Polygon":
            continue
        poly_wgs = orient(poly_wgs, sign=1.0)
        poly_utm = orient(
            shapely.transform(poly_wgs, lambda c: np.column_stack(to_utm.transform(c[:, 0], c[:, 1]))),
            sign=1.0,
        )
        if poly_utm.area < max(25.0, min_area_px * px_res_m * px_res_m * 0.5):
            continue

        # Exact distance-transform width + morphological skeleton strictly for measurement & centerline
        dist_tf = cv2.distanceTransform(pad_c, cv2.DIST_L2, 5)
        skel = zhang_suen_thinning(pad_c, max_iters=18)
        skel_vals = dist_tf[skel > 0]
        if len(skel_vals) == 0:
            skel_vals = dist_tf[pad_c > 0]
        mean_w_m = float(np.mean(skel_vals) * 2.0 * px_res_m) if len(skel_vals) else px_res_m
        max_w_m = float(np.max(dist_tf) * 2.0 * px_res_m)
        w_cv = float(np.std(skel_vals) / max(float(np.mean(skel_vals)), 1e-6)) if len(skel_vals) > 1 else 0.0

        lines_utm = _trace_skeleton_lines_utm(
            skel,
            x_off=x,
            y_off=y,
            bx0=bx0,
            by1=by1,
            slon=slon,
            slat=slat,
            W=W,
            H=H,
            to_utm=to_utm,
            min_len_m=10.0,
        )
        skel_len_m = max(float(int((skel > 0).sum()) * px_res_m), sum(ls.length for ls in lines_utm))
        elongation = skel_len_m / max(mean_w_m, px_res_m)

        # True bounding span via minimum rotated rectangle rather than arbitrary branched contour endpoints
        mrr = poly_utm.minimum_rotated_rectangle
        mrr_coords = list(mrr.exterior.coords) if hasattr(mrr, "exterior") else []
        if len(mrr_coords) >= 4:
            e1 = math.hypot(mrr_coords[1][0] - mrr_coords[0][0], mrr_coords[1][1] - mrr_coords[0][1])
            e2 = math.hypot(mrr_coords[2][0] - mrr_coords[1][0], mrr_coords[2][1] - mrr_coords[1][1])
            span_m = max(1.0, max(e1, e2))
        else:
            span_m = max(1.0, max(bw, bh) * px_res_m)
        sinuosity = min(5.0, skel_len_m / span_m)

        label_px = int((plot_white[y : y + bh, x : x + bw] & (comp_crop > 0)).sum())
        sat_cues = None
        if google_obs is not None and landcover is not None:
            bnds = poly_wgs.bounds
            sat_cues = _sample_satellite_cues_in_box(google_obs, landcover, bnds[0], bnds[1], bnds[2], bnds[3])

        p_kind, ev_cls, conf, unc_reason = _classify_corridor_feature(
            mean_width_m=mean_w_m,
            max_width_m=max_w_m,
            width_cv=w_cv,
            elongation=elongation,
            sinuosity=sinuosity,
            area_sqm=float(poly_utm.area),
            plot_label_px=label_px,
            sat_cues=sat_cues,
            low_georef_flag=cal.low_georef_flag,
        )

        features.append(
            RecoveredWmsCorridorFeature(
                parcel_kind=p_kind,
                evidence_class=ev_cls,
                polygon_wgs84=poly_wgs,
                polygon_utm=poly_utm,
                centerlines_utm=lines_utm,
                area_sqm=round(float(poly_utm.area), 3),
                skeleton_length_m=round(float(skel_len_m), 3),
                mean_width_m=round(mean_w_m, 3),
                max_width_m=round(max_w_m, 3),
                width_cv=round(w_cv, 3),
                elongation_ratio=round(elongation, 3),
                sinuosity_ratio=round(sinuosity, 3),
                veg_fraction=round(sat_cues[0], 4) if sat_cues else 0.0,
                water_fraction=round(sat_cues[1], 4) if sat_cues else 0.0,
                road_fraction=round(sat_cues[2], 4) if sat_cues else 0.0,
                plot_label_px=label_px,
                confidence=round(conf, 4),
                uncertainty_reason=unc_reason,
            )
        )

    return WmsVillageExtractionBundle(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        wms_available=True,
        source_sha256=triple_sha256,
        calibration=cal,
        features=tuple(features),
        status_note="OK" if not cal.low_georef_flag else "LOW_GEOREF_CONFIDENCE_FLAGGED_UNCERTAIN",
    )


def persist_wms_corridors_and_evidence(
    session: Session,
    dataset: RawVillageDataset,
    bundle: WmsVillageExtractionBundle,
    *,
    imagery_id_hint: int | None = None,
) -> WmsPersistenceSummary:
    """Persist non-dilated WMS centerlines into `boundary_evidence` & polygons cleanly as `WMS_RECOVERED`."""
    t0 = time.perf_counter()
    if not bundle.wms_available or bundle.calibration is None:
        job = ProcessingJob(
            scope_type="VILLAGE",
            scope_id=f"WMS:{dataset.village_code}",
            status="SUCCEEDED",
            runtime_sec=_dec(time.perf_counter() - t0, 3),
        )
        session.add(job)
        session.flush()
        session.add(
            AuditLog(
                action="PHASE5_WMS_RECOVERY_AUDIT",
                entity_type="villages",
                entity_id=str(dataset.village_id),
                after_hash=bundle.source_sha256,
                metadata_json={
                    "village_code": dataset.village_code,
                    "village_name_en": dataset.village_name_en,
                    "wms_available": False,
                    "status_note": bundle.status_note,
                    "job_id": str(job.job_id),
                    "algorithm_version": WMS_RECOVERY_VERSION,
                },
            )
        )
        session.flush()
        return WmsPersistenceSummary(
            village_id=dataset.village_id,
            village_code=dataset.village_code,
            village_name_en=dataset.village_name_en,
            wms_available=False,
            calibration_confidence=None,
            resolution_m_per_px=None,
            polygons_inserted=0,
            polygons_reused=0,
            evidence_lines_inserted=0,
            evidence_lines_skipped_dup=0,
            counts_by_parcel_kind={},
            counts_by_evidence_class={},
            total_recovered_area_ha=0.0,
            status_note=bundle.status_note,
            job_id=str(job.job_id),
            runtime_sec=round(time.perf_counter() - t0, 3),
        )

    srid = int(dataset.resolved_metric_epsg)
    cal = bundle.calibration

    # Query existing WMS_RECOVERED source hashes for this village (strictly idempotent, never alters SQLITE_GAT)
    existing_pgv_hashes = {
        str(r)
        for r in session.execute(
            text(
                """
                SELECT pgv.source_hash
                FROM parcel_geometry_versions pgv
                JOIN parcels p ON p.parcel_id = pgv.parcel_id
                WHERE p.village_id = :vid AND pgv.stage = 'WMS_RECOVERED'
                """
            ),
            {"vid": dataset.village_id},
        ).scalars().all()
    }
    existing_parcel_identities = {
        (str(r["gat_no"]), str(r["parcel_kind"]), str(r["plot_id_norm"])): int(r["parcel_id"])
        for r in session.execute(
            text(
                "SELECT parcel_id, gat_no, parcel_kind, plot_id_norm FROM parcels "
                "WHERE village_id = :vid AND parcel_kind <> 'SQLITE_GAT'"
            ),
            {"vid": dataset.village_id},
        ).mappings().all()
    }

    job = ProcessingJob(
        scope_type="VILLAGE",
        scope_id=f"WMS:{dataset.village_code}",
        status="SUCCEEDED",
        runtime_sec=_dec(0.0, 3),
    )
    session.add(job)
    session.flush()

    poly_ins = 0
    poly_reused = 0
    ev_ins_tot = 0
    ev_dup_tot = 0
    by_kind: dict[str, int] = {}
    by_ev_cls: dict[str, int] = {}
    tot_area_sqm = 0.0

    # Group evidence lines by evidence_class for clean batch deduplication
    ev_buckets: dict[str, list[tuple[LineString, float]]] = {}

    sorted_feats = sorted(
        bundle.features,
        key=lambda f: (f.parcel_kind, -f.area_sqm, round(f.polygon_utm.centroid.x, 2), round(f.polygon_utm.centroid.y, 2)),
    )

    for idx, feat in enumerate(sorted_feats, start=1):
        mp_wgs = MultiPolygon([feat.polygon_wgs84])
        mp_utm = MultiPolygon([feat.polygon_utm])
        wkb_sha = hashlib.sha256(mp_wgs.wkb).hexdigest()
        tot_area_sqm += feat.area_sqm
        by_kind[feat.parcel_kind] = by_kind.get(feat.parcel_kind, 0) + 1
        by_ev_cls[feat.evidence_class] = by_ev_cls.get(feat.evidence_class, 0) + 1

        for ls in feat.centerlines_utm:
            ev_buckets.setdefault(feat.evidence_class, []).append((ls, feat.confidence))

        if wkb_sha in existing_pgv_hashes:
            poly_reused += 1
            continue

        existing_pgv_hashes.add(wkb_sha)
        kind_tag = {"ROAD": "RD", "CANAL": "CN", "RIVER": "RV", "PUBLIC_UNNUMBERED": "PB", "SPLIT_GAT": "SP"}.get(
            feat.parcel_kind, "WM"
        )
        plot_norm = f"WMS_ND_{wkb_sha[:12]}"
        gat_no = f"WMS_{kind_tag}_{wkb_sha[:10]}"
        ident = (gat_no, feat.parcel_kind, plot_norm)

        pid = existing_parcel_identities.get(ident)
        if pid is None:
            p_row = Parcel(
                village_id=dataset.village_id,
                gat_no=gat_no,
                survey_no=None,
                plot_id=plot_norm,
                plot_id_norm=plot_norm,
                parcel_kind=feat.parcel_kind,
                recorded_area_ha=_dec(feat.area_sqm / 10000.0, 6),
                pot_kharaba_ha=None,
                legacy_sqlite_field_id=None,
                is_active=True,
            )
            session.add(p_row)
            session.flush()
            pid = int(p_row.parcel_id)
            existing_parcel_identities[ident] = pid

        pgv = ParcelGeometryVersion(
            parcel_id=pid,
            job_id=job.job_id,
            batch_id=None,
            stage="WMS_RECOVERED",
            version_no=1,
            is_current=True,
            geom_wgs84=WKTElement(mp_wgs.wkt, srid=4326),
            geom_utm=WKTElement(mp_utm.wkt, srid=srid),
            source_dataset=f"BHUNAKSHA_WMS_CACHED:{bundle.village_code}",
            source_feature_id=plot_norm,
            source_crs_original="EPSG:4326_WMS_RASTER_CALIBRATED",
            target_utm_epsg=srid,
            algorithm_version=WMS_RECOVERY_VERSION,
            model_version="nondilated_zhang_suen_dt_v1",
            area_sqm=_dec(feat.area_sqm, 4),
            area_change_pct=None,
            is_valid_geom=True,
            validity_reason=feat.uncertainty_reason,
            source_authority="RASTER_RECOVERED",
            source_hash=wkb_sha,
            validation_status="UNVALIDATED",
            review_status="PENDING",
            metadata_json={
                "dilation_used": False,
                "evidence_class": feat.evidence_class,
                "skeleton_length_m": feat.skeleton_length_m,
                "mean_width_m": feat.mean_width_m,
                "max_width_m": feat.max_width_m,
                "width_cv": feat.width_cv,
                "elongation_ratio": feat.elongation_ratio,
                "sinuosity_ratio": feat.sinuosity_ratio,
                "veg_fraction": feat.veg_fraction,
                "water_fraction": feat.water_fraction,
                "road_fraction": feat.road_fraction,
                "plot_label_px": feat.plot_label_px,
                "resolution_m_per_px": cal.resolution_m_per_px,
                "calibration_confidence": cal.calibration_confidence,
                "wms_source_sha256": bundle.source_sha256,
            },
        )
        session.add(pgv)
        poly_ins += 1

    for ev_cls, lines in ev_buckets.items():
        n_ins, n_dup, _ = _persist_evidence_lines_idempotent(
            session,
            village_id=dataset.village_id,
            metric_epsg=srid,
            imagery_id=imagery_id_hint,
            evidence_class=ev_cls,
            lines_with_scores=lines,
            model_version=WMS_RECOVERY_VERSION,
            confidence_scale=1.0,
        )
        ev_ins_tot += n_ins
        ev_dup_tot += n_dup

    rt = round(time.perf_counter() - t0, 3)
    job.runtime_sec = _dec(rt, 3)
    session.add(
        AuditLog(
            action="PHASE5_WMS_RECOVERY_AUDIT",
            entity_type="villages",
            entity_id=str(dataset.village_id),
            after_hash=bundle.source_sha256,
            metadata_json={
                "village_code": dataset.village_code,
                "village_name_en": dataset.village_name_en,
                "wms_available": True,
                "dilation_used": False,
                "resolution_m_per_px": cal.resolution_m_per_px,
                "calibration_confidence": cal.calibration_confidence,
                "hit_rate_before": cal.hit_rate_before,
                "hit_rate_after": cal.hit_rate_after,
                "fitted_shift_m": cal.fitted_shift_m,
                "polygons_inserted": poly_ins,
                "polygons_reused": poly_reused,
                "evidence_lines_inserted": ev_ins_tot,
                "evidence_lines_skipped_dup": ev_dup_tot,
                "counts_by_parcel_kind": by_kind,
                "counts_by_evidence_class": by_ev_cls,
                "total_recovered_area_ha": round(tot_area_sqm / 10000.0, 4),
                "status_note": bundle.status_note,
                "job_id": str(job.job_id),
                "algorithm_version": WMS_RECOVERY_VERSION,
            },
        )
    )
    session.flush()

    return WmsPersistenceSummary(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        wms_available=True,
        calibration_confidence=cal.calibration_confidence,
        resolution_m_per_px=cal.resolution_m_per_px,
        polygons_inserted=poly_ins,
        polygons_reused=poly_reused,
        evidence_lines_inserted=ev_ins_tot,
        evidence_lines_skipped_dup=ev_dup_tot,
        counts_by_parcel_kind=by_kind,
        counts_by_evidence_class=by_ev_cls,
        total_recovered_area_ha=round(tot_area_sqm / 10000.0, 4),
        status_note=bundle.status_note,
        job_id=str(job.job_id),
        runtime_sec=rt,
    )
