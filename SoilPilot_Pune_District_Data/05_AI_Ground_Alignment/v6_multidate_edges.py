"""
SoilPilot V6 — Stage 3: Multi-Date Edge Persistence & Tree-Canopy/Shadow Masking.

Downloads ESRI World Imagery alongside Google Satellite for the same Web Mercator
tile grid (cached in data_cache/tiles_esri/), computes multi-scale structural edges
on both dates/sources, takes the temporal geometric persistence so transient crop rows
wash out, and masks ExG + low-luminance tree shadows along roads and canals.
"""

from __future__ import annotations

import io
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import cv2
import numpy as np
import requests
from PIL import Image

from bund_features import _grad_mag, _structure_coherence
from geo_utils import AI_ROOT, SatellitePatch, deg2tile, tile2deg

ESRI_CACHE_DIR = os.path.join(AI_ROOT, "data_cache", "tiles_esri")


def _fetch_esri_tile(x: int, y: int, z: int, cache_dir: str) -> tuple[int, int, Image.Image | None]:
    os.makedirs(cache_dir, exist_ok=True)
    tile_path = os.path.join(cache_dir, f"esri_wi_{z}_{x}_{y}.jpg")
    if os.path.exists(tile_path) and os.path.getsize(tile_path) > 500:
        try:
            with Image.open(tile_path) as im:
                return x, y, im.convert("RGB")
        except Exception:
            pass

    url = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
    try:
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        if resp.status_code == 200 and len(resp.content) > 500:
            im = Image.open(io.BytesIO(resp.content)).convert("RGB")
            im.save(tile_path, format="JPEG", quality=95)
            return x, y, im
    except Exception:
        pass
    return x, y, None


def download_esri_patch_matching(
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    zoom: int = 18,
    max_workers: int = 12,
) -> SatellitePatch:
    """Downloads ESRI World Imagery matching the exact tile grid of download_satellite_patch."""
    x_a, y_a = deg2tile(max_lat, min_lon, zoom)
    x_b, y_b = deg2tile(min_lat, max_lon, zoom)
    x_start, x_end = min(x_a, x_b), max(x_a, x_b)
    y_start, y_end = min(y_a, y_b), max(y_a, y_b)

    width = (x_end - x_start + 1) * 256
    height = (y_end - y_start + 1) * 256
    mosaic = Image.new("RGB", (width, height))
    tasks = [(x, y) for x in range(x_start, x_end + 1) for y in range(y_start, y_end + 1)]
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_fetch_esri_tile, x, y, zoom, ESRI_CACHE_DIR) for x, y in tasks]
        for fut in as_completed(futs):
            tx, ty, tile_im = fut.result()
            if tile_im is not None:
                mosaic.paste(tile_im, ((tx - x_start) * 256, (ty - y_start) * 256))

    tl_lat, tl_lon = tile2deg(x_start, y_start, zoom)
    br_lat, br_lon = tile2deg(x_end + 1, y_end + 1, zoom)
    return SatellitePatch(
        image=np.array(mosaic, dtype=np.uint8),
        tl_lon=tl_lon, tl_lat=tl_lat, br_lon=br_lon, br_lat=br_lat, zoom=zoom,
    )


def compute_structural_edge_and_shadow_mask(
    rgb_uint8: np.ndarray,
    roi_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Computes multi-scale structural edge probability (LAB + Sobel + structure coherence)
    and a tree-canopy / dark-shadow suppression mask (ExG + low-luminance shadow)
    in memory-safe horizontal stripes.
    """
    h, w, _ = rgb_uint8.shape
    edge_map = np.zeros((h, w), dtype=np.float32)
    shadow_weight = np.ones((h, w), dtype=np.float32)

    stripe_h, halo = 1024, 24
    for y0 in range(0, h, stripe_h):
        y1 = min(h, y0 + stripe_h)
        if roi_mask is not None:
            _, xs_roi = np.where(roi_mask[y0:y1])
            if len(xs_roi) == 0:
                continue
            sx0 = max(0, int(xs_roi.min()) - halo)
            sx1 = min(w, int(xs_roi.max()) + 1 + halo)
        else:
            sx0, sx1 = 0, w

        pt = min(y0, halo)
        pb = min(h - y1, halo)
        sub = rgb_uint8[y0 - pt : y1 + pb, sx0:sx1]
        rgb = sub.astype(np.float32) / 255.0
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

        gray = cv2.cvtColor(sub, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0
        lab = cv2.cvtColor(sub, cv2.COLOR_RGB2LAB).astype(np.float32) / 255.0
        hsv = cv2.cvtColor(sub, cv2.COLOR_RGB2HSV).astype(np.float32) / 255.0

        g1 = _grad_mag(gray, 1.2)
        glab = np.hypot(_grad_mag(lab[:, :, 1], 1.8), _grad_mag(lab[:, :, 2], 1.8))
        coh = _structure_coherence(gray * 255.0, 1.2, 4.0)
        g_comb = np.hypot(g1, 0.85 * glab) * (0.45 + 0.55 * coh)
        e_sub = np.clip(g_comb / 0.22, 0.0, 1.0)

        # ExG + low-luminance shadow mask: suppress edges caused by tall tree shadows along canals/roads
        exg = 2.0 * g - r - b
        val = hsv[:, :, 2]
        dense_tree = cv2.GaussianBlur((exg > 0.14).astype(np.float32), (15, 15), 4.0)
        dark_shadow = (val < 0.26).astype(np.float32)
        shad_pen = np.clip(1.0 - 0.65 * dark_shadow * np.clip(dense_tree * 2.5, 0.0, 1.0), 0.25, 1.0)

        valid_slice = slice(pt, sub.shape[0] - pb)
        edge_map[y0:y1, sx0:sx1] = e_sub[valid_slice]
        shadow_weight[y0:y1, sx0:sx1] = shad_pen[valid_slice]

    return edge_map, shadow_weight


def resample_patch_to_target(src_patch: SatellitePatch, tgt_patch: SatellitePatch) -> np.ndarray:
    """Resamples src_patch.image (e.g. ESRI z18) to exact pixel grid of tgt_patch (e.g. Google z19)."""
    if (
        src_patch.width == tgt_patch.width
        and src_patch.height == tgt_patch.height
        and abs(src_patch.tl_lon - tgt_patch.tl_lon) < 1e-7
        and abs(src_patch.tl_lat - tgt_patch.tl_lat) < 1e-7
    ):
        return src_patch.image
    # Map target corners into source pixel coordinates (affine in Web Mercator space)
    sx0, sy0 = src_patch.lonlat_to_px(tgt_patch.tl_lon, tgt_patch.tl_lat)
    sx1, sy1 = src_patch.lonlat_to_px(tgt_patch.br_lon, tgt_patch.br_lat)
    tw, th = tgt_patch.width, tgt_patch.height
    M = np.array([
        [(sx1 - sx0) / tw, 0.0, sx0],
        [0.0, (sy1 - sy0) / th, sy0],
    ], dtype=np.float32)
    return cv2.warpAffine(src_patch.image, M, (tw, th), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)


def build_multidate_persistent_fields(
    google_rgb: np.ndarray,
    esri_rgb: np.ndarray,
    p_bund_v4: np.ndarray,
    c_wall_v4: np.ndarray,
    roi_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, dict[str, float]]:
    """
    Combines Google Satellite V4 detections with ESRI World Imagery multi-date structural edges
    plus ExG/shadow masking so transient seasonal crop rows wash out while permanent
    field bunds, roads, and stone walls stay bright.
    """
    e_g, shad_g = compute_structural_edge_and_shadow_mask(google_rgb, roi_mask=roi_mask)
    e_e, shad_e = compute_structural_edge_and_shadow_mask(esri_rgb, roi_mask=roi_mask)

    # Temporal persistence: geometric mean rewards edges visible in BOTH dates/sources
    persist_edge = np.sqrt(np.clip(e_g * e_e, 0.0, 1.0)).astype(np.float32)
    shad_mask = np.minimum(shad_g, shad_e).astype(np.float32)

    # Blend persistent multi-date evidence with shadow-masked V4 bund/wall probabilities
    p_bund_v6 = (0.55 * p_bund_v4 + 0.45 * persist_edge) * shad_mask
    c_wall_v6 = (0.50 * c_wall_v4 + 0.50 * persist_edge) * shad_mask
    np.clip(p_bund_v6, 0.0, 1.0, out=p_bund_v6)
    np.clip(c_wall_v6, 0.0, 1.0, out=c_wall_v6)

    stats = {
        "mean_google_edge": round(float(e_g[roi_mask].mean()) if roi_mask is not None else float(e_g.mean()), 4),
        "mean_esri_edge": round(float(e_e[roi_mask].mean()) if roi_mask is not None else float(e_e.mean()), 4),
        "mean_persistent_edge": round(float(persist_edge[roi_mask].mean()) if roi_mask is not None else float(persist_edge.mean()), 4),
        "shadow_masked_pct": round(float(np.mean(shad_mask < 0.85) * 100.0), 2),
    }
    return p_bund_v6, c_wall_v6, stats
