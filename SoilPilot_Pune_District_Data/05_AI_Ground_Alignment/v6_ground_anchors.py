"""
SoilPilot V6 — Stage 2: Macro-Infrastructure Ground Control Anchors (OSM + Manual Pins).

Extracts permanent road & canal intersections/bends from OpenStreetMap (with disk caching),
matches them geometrically against BhuNaksha's road/canal corridor skeleton, and optionally
loads manual QGIS/Google Earth GCP pins.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Any

import numpy as np
import requests
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon

from alignment_core import utm_ring
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import cv2
from PIL import Image
from geo_utils import AI_ROOT, deg2tile, tile2deg
from v5_validation import ControlPoint
from v6_planar_graph import SharedPlanarGraph, zhang_suen_thinning

OSM_CACHE_DIR = os.path.join(AI_ROOT, "data_cache", "osm")
ROAD_TILE_CACHE_DIR = os.path.join(AI_ROOT, "data_cache", "tiles_roads")


def fetch_road_overlay_lines_utm(
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    zoom: int = 17,
) -> dict[str, Any]:
    """
    Fetches Google Road Overlay (lyrs=h) + ESRI World Transportation tiles at zoom 17,
    extracts road skeletons via Zhang-Suen thinning, and returns vector LineStrings +
    intersections in UTM (EPSG:32643). Fast, deterministic, and cached on disk.
    """
    os.makedirs(ROAD_TILE_CACHE_DIR, exist_ok=True)
    x_a, y_a = deg2tile(max_lat, min_lon, zoom)
    x_b, y_b = deg2tile(min_lat, max_lon, zoom)
    x0, x1 = min(x_a, x_b), max(x_a, x_b)
    y0, y1 = min(y_a, y_b), max(y_a, y_b)
    W, H = (x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256
    mask = np.zeros((H, W), dtype=np.uint8)

    def _get_tile(tx, ty):
        # Prefer ESRI World Transportation (pure road vectors, no text labels); fallback to Google lyrs=h
        for tag, url in [
            ("et", f"https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{zoom}/{ty}/{tx}"),
        ]:
            cp = os.path.join(ROAD_TILE_CACHE_DIR, f"{tag}_{zoom}_{tx}_{ty}.png")
            raw = None
            if os.path.exists(cp) and os.path.getsize(cp) > 0:
                try:
                    raw = Image.open(cp).convert("RGBA")
                except Exception:
                    raw = None
            if raw is None:
                try:
                    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
                    if r.status_code == 200 and len(r.content) > 100:
                        with open(cp, "wb") as f:
                            f.write(r.content)
                        raw = Image.open(io.BytesIO(r.content)).convert("RGBA")
                except Exception:
                    raw = None
            if raw is not None:
                arr = np.array(raw)
                alpha_m = arr[:, :, 3] > 60
                yield tx, ty, alpha_m

    tasks = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    for tx, ty in tasks:
        for _, _, am in _get_tile(tx, ty):
            px0, py0 = (tx - x0) * 256, (ty - y0) * 256
            mask[py0 : py0 + 256, px0 : px0 + 256] |= am.astype(np.uint8)

    if not np.any(mask):
        return {"lines_utm": [], "classes": [], "junctions_utm": np.empty((0, 2))}

    # Bridge tiny 1-2 px label gaps, then thin to 1px road centerlines
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k5)
    skel = zhang_suen_thinning(closed, max_iters=20)
    lines = cv2.HoughLinesP(skel * 255, rho=1.5, theta=np.pi / 180.0, threshold=15, minLineLength=22, maxLineGap=8)
    if lines is None or len(lines) == 0:
        return {"lines_utm": [], "classes": [], "junctions_utm": np.empty((0, 2))}

    tl_lat, tl_lon = tile2deg(x0, y0, zoom)
    br_lat, br_lon = tile2deg(x1 + 1, y1 + 1, zoom)

    def _px_to_ll(px, py):
        lon = tl_lon + (px / W) * (br_lon - tl_lon)
        ym_top = math.log(math.tan(math.pi / 4.0 + math.radians(tl_lat) / 2.0))
        ym_bot = math.log(math.tan(math.pi / 4.0 + math.radians(br_lat) / 2.0))
        ym = ym_top - (py / H) * (ym_top - ym_bot)
        lat = math.degrees(2.0 * math.atan(math.exp(ym)) - math.pi / 2.0)
        return lon, lat

    lines_utm = []
    endpts = []
    for ln in np.asarray(lines).reshape(-1, 4):
        ll0 = _px_to_ll(float(ln[0]), float(ln[1]))
        ll1 = _px_to_ll(float(ln[2]), float(ln[3]))
        u = utm_ring([ll0, ll1])
        if np.hypot(*(u[1] - u[0])) >= 12.0:
            lines_utm.append(LineString(u))
            endpts.extend([u[0], u[1]])

    juncs = []
    if len(endpts) >= 2:
        ep_arr = np.array(endpts, dtype=np.float64)
        ep_tree = cKDTree(ep_arr)
        grps = ep_tree.query_ball_tree(ep_tree, r=8.0)
        vis = set()
        for i, nb in enumerate(grps):
            if i in vis or len(nb) < 2:
                continue
            for n in nb:
                vis.add(n)
            juncs.append(ep_arr[nb].mean(axis=0))

    return {
        "lines_utm": lines_utm,
        "classes": ["highway"] * len(lines_utm),
        "junctions_utm": np.array(juncs, dtype=np.float64) if juncs else np.empty((0, 2)),
    }


def fetch_osm_macro_infrastructure(
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    cache_tag: str = "",
) -> dict[str, Any]:
    """
    Fetches OSM highways and canals/rivers for the village bounding box via Overpass API
    with disk caching in data_cache/osm/.
    """
    os.makedirs(OSM_CACHE_DIR, exist_ok=True)
    bbox_key = f"{min_lat:.4f}_{min_lon:.4f}_{max_lat:.4f}_{max_lon:.4f}"
    h = hashlib.md5(bbox_key.encode()).hexdigest()[:12]
    cache_file = os.path.join(OSM_CACHE_DIR, f"osm_{cache_tag}_{h}.json" if cache_tag else f"osm_{h}.json")

    data = None
    if os.path.exists(cache_file) and os.path.getsize(cache_file) > 50:
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        query = f"""
        [out:json][timeout:25];
        (
          way["highway"]({min_lat},{min_lon},{max_lat},{max_lon});
          way["waterway"]({min_lat},{min_lon},{max_lat},{max_lon});
        );
        (._;>;);
        out body;
        """
        for endpoint in (
            "https://overpass.private.coffee/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
            "https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
        ):
            try:
                resp = requests.post(
                    endpoint,
                    data={"data": query},
                    headers={"User-Agent": "SoilPilotGIS/6.0"},
                    timeout=30,
                )
                if resp.status_code == 200 and len(resp.text) > 200:
                    data = resp.json()
                    if data.get("elements"):
                        with open(cache_file, "w", encoding="utf-8") as f:
                            json.dump(data, f)
                        break
            except Exception:
                continue

    if not data or "elements" not in data:
        return {"lines_utm": [], "classes": [], "junctions_utm": np.empty((0, 2))}

    nodes_ll = {}
    ways = []
    for el in data["elements"]:
        if el.get("type") == "node":
            nodes_ll[el["id"]] = (float(el["lon"]), float(el["lat"]))
        elif el.get("type") == "way":
            ways.append(el)

    node_deg: dict[int, int] = {}
    lines_utm: list[LineString] = []
    classes: list[str] = []

    for w in ways:
        nds = w.get("nodes", [])
        pts_ll = [nodes_ll[nid] for nid in nds if nid in nodes_ll]
        if len(pts_ll) < 2:
            continue
        tags = w.get("tags", {})
        cls = "waterway" if "waterway" in tags else "highway"
        pts_u = utm_ring(pts_ll)
        lines_utm.append(LineString(pts_u))
        classes.append(cls)
        for nid in nds:
            node_deg[nid] = node_deg.get(nid, 0) + 1

    # Extract topological junctions (degree >= 2 across ways, or sharp bends > 30 deg)
    junc_pts_ll = [nodes_ll[nid] for nid, deg in node_deg.items() if deg >= 2 and nid in nodes_ll]
    junc_utm = utm_ring(junc_pts_ll) if junc_pts_ll else np.empty((0, 2), dtype=np.float64)

    # Also add sharp bends along long OSM lines
    bends = []
    for ls in lines_utm:
        coords = np.array(ls.coords, dtype=np.float64)
        for i in range(1, len(coords) - 1):
            v1 = coords[i] - coords[i - 1]
            v2 = coords[i + 1] - coords[i]
            n1, n2 = np.hypot(*v1), np.hypot(*v2)
            if n1 > 8.0 and n2 > 8.0:
                cos_a = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
                if math.degrees(math.acos(cos_a)) > 28.0:
                    bends.append(coords[i])
    if bends:
        b_arr = np.array(bends, dtype=np.float64)
        junc_utm = np.vstack([junc_utm, b_arr]) if len(junc_utm) > 0 else b_arr

    return {
        "lines_utm": lines_utm,
        "classes": classes,
        "junctions_utm": junc_utm,
    }


def compute_macro_corridor_anchors(
    graph: SharedPlanarGraph,
    osm_data: dict[str, Any],
    search_range_m: float = 130.0,
    grid_step_m: float = 8.0,
) -> dict[str, Any]:
    """
    Aligns BhuNaksha's road/canal corridor faces against OSM highways & waterways
    to compute a village-specific coarse shift AND high-confidence macro GCPs
    (independent of repeating agricultural crop rows).
    """
    osm_lines: list[LineString] = osm_data.get("lines_utm", [])
    if not osm_lines:
        return {"coarse_shift": [0.0, 0.0], "anchors": [], "osm_lines_count": 0}

    # Sample points along BhuNaksha corridor/road faces (or junction nodes if no corridor faces)
    corr_pts = []
    V = graph.vertices
    for f in graph.faces:
        if f["record"].get("kind") == "UNNUMBERED_WMS_PARCEL":
            pts = V[f["ext_idx"]]
            corr_pts.append(pts)
    if corr_pts:
        src_pts = np.vstack(corr_pts)
    else:
        src_pts = V[graph.junction_mask] if np.any(graph.junction_mask) else V

    if len(src_pts) > 1200:
        src_pts = src_pts[:: max(1, len(src_pts) // 1200)]

    # Sample OSM lines densely (every ~6 m) for fast cKDTree chamfer matching
    osm_samp = []
    for ls in osm_lines:
        L = ls.length
        n = max(2, int(math.ceil(L / 6.0)))
        for s in np.linspace(0.0, L, n):
            pt = ls.interpolate(float(s))
            osm_samp.append([pt.x, pt.y])
    if not osm_samp:
        return {"coarse_shift": [0.0, 0.0], "anchors": [], "osm_lines_count": len(osm_lines)}

    osm_arr = np.array(osm_samp, dtype=np.float64)
    osm_tree = cKDTree(osm_arr)

    # Coarse grid search (no hardcoded Baramati prior!) minimizing truncated Chamfer distance to OSM
    gx, gy = np.meshgrid(
        np.arange(-search_range_m, search_range_m + 0.1, grid_step_m),
        np.arange(-search_range_m, search_range_m + 0.1, grid_step_m),
    )
    best_score = -1.0
    best_dx, best_dy = 0.0, 0.0
    for dx, dy in zip(gx.ravel(), gy.ravel()):
        shifted = src_pts + np.array([dx, dy])
        dists, _ = osm_tree.query(shifted, distance_upper_bound=18.0)
        # Truncated Gaussian score: rewards points landing within ~12 m of OSM roads/canals
        valid = np.isfinite(dists)
        if not np.any(valid):
            continue
        sc = float(np.sum(np.exp(-(dists[valid] ** 2) / (2.0 * 7.0 ** 2))))
        if sc > best_score:
            best_score = sc
            best_dx, best_dy = float(dx), float(dy)

    # Fine 2m refinement around (best_dx, best_dy)
    fx, fy = np.meshgrid(
        np.arange(best_dx - 8.0, best_dx + 8.1, 2.0),
        np.arange(best_dy - 8.0, best_dy + 8.1, 2.0),
    )
    for dx, dy in zip(fx.ravel(), fy.ravel()):
        shifted = src_pts + np.array([dx, dy])
        dists, _ = osm_tree.query(shifted, distance_upper_bound=12.0)
        valid = np.isfinite(dists)
        if not np.any(valid):
            continue
        sc = float(np.sum(np.exp(-(dists[valid] ** 2) / (2.0 * 5.0 ** 2))))
        if sc > best_score:
            best_score = sc
            best_dx, best_dy = float(dx), float(dy)

    # Match BhuNaksha corridor junctions to OSM junctions/lines for local anchors
    anchors: list[ControlPoint] = []
    junc_src = V[graph.junction_mask & graph.corridor_vertex_mask]
    if len(junc_src) < 10:
        junc_src = V[graph.junction_mask]
    osm_juncs = osm_data.get("junctions_utm", np.empty((0, 2)))
    target_pool = osm_juncs if len(osm_juncs) >= 6 else osm_arr
    t_tree = cKDTree(target_pool)
    coarse_vec = np.array([best_dx, best_dy], dtype=np.float64)
    dists, idxs = t_tree.query(junc_src + coarse_vec, k=2, distance_upper_bound=14.0)

    for i, s_xy in enumerate(junc_src):
        d0 = float(dists[i, 0])
        d1 = float(dists[i, 1]) if dists.ndim == 2 else float("inf")
        if not np.isfinite(d0):
            continue
        # Only accept unambiguous matches
        if np.isfinite(d1) and (d1 - d0) < 2.0 and len(osm_juncs) >= 6:
            continue
        t_xy = target_pool[int(idxs[i, 0] if dists.ndim == 2 else idxs[i])]
        anchors.append(
            ControlPoint(
                cp_id=f"osm_{i}",
                orig_xy=(float(s_xy[0]), float(s_xy[1])),
                target_xy=(float(t_xy[0]), float(t_xy[1])),
                source="OSM_macro_infrastructure",
                uncertainty_m=4.0,
                confidence=round(float(math.exp(-(d0 ** 2) / (2.0 * 7.0 ** 2))), 3),
            )
        )

    return {
        "coarse_shift": [round(best_dx, 2), round(best_dy, 2)],
        "anchors": anchors,
        "osm_lines_count": len(osm_lines),
        "osm_junctions_count": len(osm_juncs),
    }
