"""
Step 4: Two-Stage Elastic Ground Alignment & Shared-Topology Bund Snapping
Tests completely on Ambi Budruk (424 Gats) without overwriting approved deliverables.
Stage 4A: Coarse global offset -> Local window cross-correlation -> Smooth Thin-Plate Spline (RBF).
Stage 4B: Planar vertex merging -> Deterministic shared-edge densification -> Bund-Attraction Active Contour -> Topology-safe KML export.
"""

import json
import math
import os
import sys
import time
from collections import defaultdict

import cv2
import joblib
import numpy as np
from PIL import Image, ImageDraw
from scipy.interpolate import RBFInterpolator
from scipy.spatial import cKDTree
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)

from bund_features import extract_pixel_features
from geo_utils import FROM_UTM43N, TO_UTM43N, download_satellite_patch, load_village_fields

AMBI_CODE = "272500130317150000"


def utm_ring(lonlat_pts: list[tuple[float, float]]) -> np.ndarray:
    lons = [p[0] for p in lonlat_pts]
    lats = [p[1] for p in lonlat_pts]
    xs, ys = TO_UTM43N.transform(lons, lats)
    return np.column_stack([xs, ys]).astype(np.float64)


def lonlat_ring(utm_pts: np.ndarray) -> list[tuple[float, float]]:
    lons, lats = FROM_UTM43N.transform(utm_pts[:, 0], utm_pts[:, 1])
    return list(zip(lons, lats))


def compute_bund_attraction(patch_rgb: np.ndarray, model_bundle: dict) -> tuple[np.ndarray, np.ndarray]:
    """
    Runs the Malegaon-trained ground bund model over the Zoom-18 village mosaic,
    blending lightweight cross-domain linear structure so dryland/highway roads stay strong.
    Returns (p_model, p_blend) both in float32 [0, 1].
    """
    feats = extract_pixel_features(patch_rgb)
    h, w, c = feats.shape
    flat = feats.reshape(-1, c)
    model = model_bundle["model"]

    # Chunk prediction so memory stays low (~150 MB peak)
    probs = np.empty(len(flat), dtype=np.float32)
    chunk = 500_000
    for s in range(0, len(flat), chunk):
        e = min(len(flat), s + chunk)
        probs[s:e] = model.predict_proba(flat[s:e])[:, 1].astype(np.float32)
    p_model = probs.reshape(h, w)

    # Cross-domain structural cue (feature 12 = grad_lab_2, 14 = coherence_m) helps dryland edges
    grad_lab = feats[:, :, 12]
    coh_m = feats[:, :, 14]
    p95 = float(np.percentile(grad_lab, 95)) + 1e-6
    struct_cue = np.clip((grad_lab / p95) * (0.4 + 0.6 * coh_m), 0.0, 1.0).astype(np.float32)

    p_blend = np.clip(0.72 * p_model + 0.28 * struct_cue, 0.0, 1.0).astype(np.float32)
    return p_model, p_blend


def sample_utm_boundaries(utm_polys: list[list[np.ndarray]], spacing_m: float = 8.0) -> tuple[np.ndarray, np.ndarray]:
    """Samples boundary points in UTM meters along all outer/inner rings."""
    pts_list = []
    for rings in utm_polys:
        for r in rings:
            for i in range(len(r) - 1):
                p1, p2 = r[i], r[i + 1]
                d = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
                n = max(1, int(math.ceil(d / spacing_m)))
                ts = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
                seg = p1[None, :] + ts * (p2 - p1)[None, :]
                pts_list.append(seg)
    arr = np.vstack(pts_list)
    return arr[:, 0], arr[:, 1]


def utm_to_px_affine_approx(patch) -> tuple[float, float, float, float]:
    """Precomputes fast affine approximation from UTM43N (E, N) to satellite mosaic pixels (px, py)."""
    # Use 4 corners + center in tile domain for sub-0.2px accuracy across a ~4km village
    lons = np.linspace(patch.tl_lon, patch.br_lon, 5)
    lats = np.linspace(patch.br_lat, patch.tl_lat, 5)
    xs_u, ys_u, xs_p, ys_p = [], [], [], []
    for lo in lons:
        for la in lats:
            ex, ny = TO_UTM43N.transform(lo, la)
            px, py = patch.lonlat_to_px(lo, la)
            xs_u.append(ex)
            ys_u.append(ny)
            xs_p.append(px)
            ys_p.append(py)
    M = np.column_stack([np.ones(len(xs_u)), xs_u, ys_u])
    ax, _, _, _ = np.linalg.lstsq(M, np.array(xs_p), rcond=None)
    ay, _, _, _ = np.linalg.lstsq(M, np.array(ys_p), rcond=None)
    return ax, ay


def eval_score(field: np.ndarray, ex: np.ndarray, ny: np.ndarray, ax: np.ndarray, ay: np.ndarray) -> float:
    h, w = field.shape
    px = np.rint(ax[0] + ax[1] * ex + ax[2] * ny).astype(np.int32)
    py = np.rint(ay[0] + ay[1] * ex + ay[2] * ny).astype(np.int32)
    valid = (px >= 0) & (px < w) & (py >= 0) & (py < h)
    if not valid.any():
        return -1.0
    return float(field[py[valid], px[valid]].mean())


def stage4a_elastic_warp(
    utm_polys: list[list[np.ndarray]],
    p_blend: np.ndarray,
    patch,
) -> tuple[list[list[np.ndarray]], list[dict]]:
    """
    Stage 4A: Coarse global shift + overlapping grid block registration + smooth RBF/TPS warp.
    """
    ax, ay = utm_to_px_affine_approx(patch)
    s_wide = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=20.0)
    s_mid = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=7.5)
    s_coarse = (0.55 * s_wide + 0.45 * s_mid).astype(np.float32)

    ex_all, ny_all = sample_utm_boundaries(utm_polys, spacing_m=10.0)

    # 1. Global alignment scan [-85m, +85m] step 7m
    best_g_score = -1.0
    g_dx, g_dy = 0.0, 0.0
    for dx in range(-84, 85, 7):
        for dy in range(-84, 85, 7):
            sc = eval_score(s_coarse, ex_all + dx, ny_all + dy, ax, ay)
            if sc > best_g_score:
                best_g_score = sc
                g_dx, g_dy = float(dx), float(dy)
    # Fine global refine +-8m step 2m
    for dx in np.arange(g_dx - 8, g_dx + 8.5, 2.0):
        for dy in np.arange(g_dy - 8, g_dy + 8.5, 2.0):
            sc = eval_score(s_mid, ex_all + dx, ny_all + dy, ax, ay)
            if sc > best_g_score:
                best_g_score = sc
                g_dx, g_dy = float(dx), float(dy)

    print(f"  [Stage 4A.1] Best Global Offset: dE={g_dx:+.1f}m, dN={g_dy:+.1f}m (score={best_g_score:.4f})")

    ex_g = ex_all + g_dx
    ny_g = ny_all + g_dy

    # 2. Local overlapping block registration grid (every 420m, 780m window radius=390m)
    min_e, max_e = float(ex_g.min()), float(ex_g.max())
    min_n, max_n = float(ny_g.min()), float(ny_g.max())
    grid_e = np.arange(min_e + 200, max_e - 100, 420.0)
    grid_n = np.arange(min_n + 200, max_n - 100, 420.0)

    raw_nodes = []
    for ge in grid_e:
        for gn in grid_n:
            in_win = (np.abs(ex_g - ge) <= 390.0) & (np.abs(ny_g - gn) <= 390.0)
            if int(in_win.sum()) < 80:
                continue
            we, wn = ex_g[in_win], ny_g[in_win]

            # Search [-60m, +60m] step 5m on s_coarse
            scores = []
            for dx in range(-60, 61, 5):
                for dy in range(-60, 61, 5):
                    sc = eval_score(s_coarse, we + dx, wn + dy, ax, ay)
                    scores.append((sc, float(dx), float(dy)))
            scores.sort(key=lambda t: t[0], reverse=True)
            best_sc, ldx, ldy = scores[0]
            med_sc = float(np.median([t[0] for t in scores]))
            mad_sc = float(np.median([abs(t[0] - med_sc) for t in scores])) + 1e-5
            z_conf = (best_sc - med_sc) / mad_sc

            # Local refine +-6m step 1.5m on s_mid
            for dx in np.arange(ldx - 6, ldx + 6.5, 1.5):
                for dy in np.arange(ldy - 6, ldy + 6.5, 1.5):
                    sc = eval_score(s_mid, we + dx, wn + dy, ax, ay)
                    if sc > best_sc:
                        best_sc = sc
                        ldx, ldy = float(dx), float(dy)

            raw_nodes.append({
                "e": float(ge),
                "n": float(gn),
                "dx": ldx,
                "dy": ldy,
                "z_conf": float(z_conf),
                "n_pts": int(in_win.sum()),
            })

    print(f"  [Stage 4A.2] Evaluated {len(raw_nodes)} local 780m control blocks.")

    # Spatial consistency outlier filtering (reject isolated wild jumps vs nearby neighbors)
    accepted = []
    coords_nodes = np.array([[nd["e"], nd["n"]] for nd in raw_nodes])
    for i, nd in enumerate(raw_nodes):
        if nd["z_conf"] < 2.2:
            continue
        dists = np.hypot(coords_nodes[:, 0] - nd["e"], coords_nodes[:, 1] - nd["n"])
        nbr_idx = np.where((dists > 10.0) & (dists <= 1150.0))[0]
        if len(nbr_idx) >= 3:
            nbr_dx = np.median([raw_nodes[j]["dx"] for j in nbr_idx])
            nbr_dy = np.median([raw_nodes[j]["dy"] for j in nbr_idx])
            dev = math.hypot(nd["dx"] - nbr_dx, nd["dy"] - nbr_dy)
            if dev > 28.0 and nd["z_conf"] < 5.0:
                continue
        accepted.append(nd)

    if len(accepted) < 4:
        print("  [Warn] Few confident local nodes; keeping top-z nodes safely.")
        accepted = sorted(raw_nodes, key=lambda x: x["z_conf"], reverse=True)[:max(4, len(raw_nodes) // 2)]

    print(f"  [Stage 4A.3] Accepted {len(accepted)}/{len(raw_nodes)} spatially coherent TPS control nodes.")

    ctrl_xy = np.array([[nd["e"], nd["n"]] for nd in accepted])
    ctrl_dxy = np.array([[g_dx + nd["dx"], g_dy + nd["dy"]] for nd in accepted])

    # Smooth Thin-Plate Spline (smoothing prevents artificial high-frequency pinching)
    rbf = RBFInterpolator(ctrl_xy, ctrl_dxy, kernel="thin_plate_spline", smoothing=1.5e7)

    warped_polys = []
    for rings in utm_polys:
        new_rings = []
        for r in rings:
            disp = rbf(r)
            new_rings.append(r + disp)
        warped_polys.append(new_rings)

    return warped_polys, accepted


def stage4b_shared_topology_snap(
    warped_polys: list[list[np.ndarray]],
    p_blend: np.ndarray,
    patch,
    max_snap_m: float = 8.5,
    densify_m: float = 16.0,
) -> list[list[np.ndarray]]:
    """
    Stage 4B: Planar vertex welding + shared-edge densification + active-contour snap + shared Douglas-Peucker.
    Because adjacent Gats share canonical vertex indices and edge chains, gaps/tears are mathematically impossible.
    """
    ax, ay = utm_to_px_affine_approx(patch)
    s_fine = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=2.2)
    s_med = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=5.0)
    field = (0.65 * s_fine + 0.35 * s_med).astype(np.float32)

    # Spatial gradient pointing uphill toward maximum ground bund probability (in image px, then convert to meters/px)
    gy_px, gx_px = np.gradient(field)
    m_per_px = patch.meters_per_pixel

    # 1. Weld close vertices within 1.4m across all polygons so corners unite
    all_raw_pts = np.vstack([r[:-1] for rings in warped_polys for r in rings])
    tree = cKDTree(all_raw_pts)
    groups = tree.query_ball_tree(tree, r=1.4)

    n_raw = len(all_raw_pts)
    raw_to_canon = np.full(n_raw, -1, dtype=np.int32)
    canon_pts = []
    for i in range(n_raw):
        if raw_to_canon[i] != -1:
            continue
        # Connected component BFS up to 1.4m chaining limit (max cluster radius ~2.5m)
        cluster = [i]
        raw_to_canon[i] = len(canon_pts)
        for nb in groups[i]:
            if raw_to_canon[nb] == -1:
                raw_to_canon[nb] = len(canon_pts)
                cluster.append(nb)
        canon_pts.append(all_raw_pts[cluster].mean(axis=0))

    # Map every polygon ring vertex -> canonical node ID
    ring_node_ids = []
    offset = 0
    for rings in warped_polys:
        p_rings = []
        for r in rings:
            m = len(r) - 1
            ids = [int(raw_to_canon[offset + k]) for k in range(m)]
            offset += m
            # Remove consecutive duplicates if short segment collapsed
            cleaned = []
            for nid in ids:
                if not cleaned or cleaned[-1] != nid:
                    cleaned.append(nid)
            if len(cleaned) >= 2 and cleaned[0] == cleaned[-1]:
                cleaned.pop()
            if len(cleaned) >= 3:
                p_rings.append(cleaned)
        ring_node_ids.append(p_rings)

    # 2. Extract canonical undirected edges & deterministically densify long edges (> densify_m)
    nodes = list(canon_pts)
    edge_chains: dict[tuple[int, int], list[int]] = {}
    node_degree: defaultdict[int, int] = defaultdict(int)

    for p_rings in ring_node_ids:
        for r_ids in p_rings:
            k = len(r_ids)
            for idx in range(k):
                a, b = r_ids[idx], r_ids[(idx + 1) % k]
                if a == b:
                    continue
                ekey = (a, b) if a < b else (b, a)
                if ekey not in edge_chains:
                    pa, pb = nodes[ekey[0]], nodes[ekey[1]]
                    dist = float(np.hypot(pb[0] - pa[0], pb[1] - pa[1]))
                    n_sub = max(1, int(math.ceil(dist / densify_m)))
                    chain = [ekey[0]]
                    for s in range(1, n_sub):
                        f = s / float(n_sub)
                        new_pt = pa + f * (pb - pa)
                        nid = len(nodes)
                        nodes.append(new_pt)
                        chain.append(nid)
                    chain.append(ekey[1])
                    edge_chains[ekey] = chain

    # Rebuild densified polygons pointing to shared edge chains & count neighbors per node
    dens_polys = []
    for p_rings in ring_node_ids:
        d_rings = []
        for r_ids in p_rings:
            d_ring = []
            k = len(r_ids)
            for idx in range(k):
                a, b = r_ids[idx], r_ids[(idx + 1) % k]
                if a == b:
                    continue
                ekey = (a, b) if a < b else (b, a)
                chain = edge_chains[ekey]
                pts_seq = chain if a < b else list(reversed(chain))
                d_ring.extend(pts_seq[:-1])
            d_rings.append(d_ring)
        dens_polys.append(d_rings)

    # Track node neighbors for Laplacian smoothing (unique adjacency)
    neighbors: defaultdict[int, set[int]] = defaultdict(set)
    for d_rings in dens_polys:
        for dr in d_rings:
            k = len(dr)
            for idx in range(k):
                u, v = dr[idx], dr[(idx + 1) % k]
                neighbors[u].add(v)
                neighbors[v].add(u)

    coords = np.array(nodes, dtype=np.float64)
    orig_coords = coords.copy()
    is_junction = np.array([len(neighbors[i]) >= 3 for i in range(len(coords))], dtype=bool)
    nbr_lists = [list(neighbors[i]) for i in range(len(coords))]

    h_img, w_img = field.shape

    # Adaptive anti-pinch snap limit: narrow strip plots cannot cross/pinch opposite edges
    node_tree = cKDTree(orig_coords)
    dists_k, idxs_k = node_tree.query(orig_coords, k=min(10, len(orig_coords)))
    local_max_snap = np.full(len(coords), max_snap_m, dtype=np.float64)
    for i in range(len(coords)):
        excl = set(nbr_lists[i])
        excl.add(i)
        # Also exclude 2-hop neighbors along the same edge so short segments along a strip don't cap normal snapping
        for nb in nbr_lists[i]:
            excl.update(nbr_lists[nb])
        opp_d = max_snap_m * 4.0
        for d_val, j_idx in zip(dists_k[i], idxs_k[i]):
            if int(j_idx) not in excl and d_val > 1.0:
                opp_d = float(d_val)
                break
        local_max_snap[i] = min(max_snap_m, max(1.8, 0.30 * opp_d))

    # 3. Damped Active-Contour Snake optimization directly on shared vertices!
    # Every vertex moves ONCE in the shared vertex array -> neighboring polygons stay 100% glued!
    print(f"  [Stage 4B] Running shared-edge active contour optimization on {len(coords):,} nodes ({int(is_junction.sum()):,} junctions)...")
    n_iters = 26
    for it in range(n_iters):
        px = ax[0] + ax[1] * coords[:, 0] + ax[2] * coords[:, 1]
        py = ay[0] + ay[1] * coords[:, 0] + ay[2] * coords[:, 1]
        ix = np.clip(np.rint(px).astype(np.int32), 1, w_img - 2)
        iy = np.clip(np.rint(py).astype(np.int32), 1, h_img - 2)

        # Notice image y increases south (down), UTM N increases north (up) -> invert dy!
        gx_val = gx_px[iy, ix]
        gy_val = -gy_px[iy, ix]
        g_norm = np.hypot(gx_val, gy_val) + 1e-5
        step_dir_e = gx_val / (g_norm + 0.015)
        step_dir_n = gy_val / (g_norm + 0.015)

        img_force = np.column_stack([step_dir_e, step_dir_n]) * (1.05 if it < 15 else 0.65)
        img_force[is_junction] *= 0.65

        lap = np.zeros_like(coords)
        for i in range(len(coords)):
            nbs = nbr_lists[i]
            if len(nbs) == 2:
                lap[i] = 0.5 * (coords[nbs[0]] + coords[nbs[1]]) - coords[i]
            elif len(nbs) > 2:
                lap[i] = coords[nbs].mean(axis=0) - coords[i]

        anchor_pull = orig_coords - coords
        update = 0.62 * img_force + 0.32 * lap + 0.07 * anchor_pull
        coords += update

        # Per-node adaptive trust-region clamp
        disp = coords - orig_coords
        dnorm = np.hypot(disp[:, 0], disp[:, 1])
        too_far = dnorm > local_max_snap
        if too_far.any():
            coords[too_far] = orig_coords[too_far] + disp[too_far] * (local_max_snap[too_far, None] / dnorm[too_far, None])

    # 4. Canonical shared-edge simplification (keep junctions intact, crisp ArcGIS-like vertices)
    from shapely.geometry import LineString

    simp_chains: dict[tuple[int, int], np.ndarray] = {}
    for ekey, chain in edge_chains.items():
        pts = coords[chain]
        if len(pts) > 2:
            ls = LineString(pts).simplify(1.1, preserve_topology=True)
            simp_chains[ekey] = np.array(ls.coords, dtype=np.float64)
        else:
            simp_chains[ekey] = pts

    final_utm_polys = []
    for p_rings in ring_node_ids:
        out_rings = []
        for r_ids in p_rings:
            ring_pts = []
            k = len(r_ids)
            for idx in range(k):
                a, b = r_ids[idx], r_ids[(idx + 1) % k]
                if a == b:
                    continue
                ekey = (a, b) if a < b else (b, a)
                seg = simp_chains[ekey]
                ordered = seg if a < b else seg[::-1]
                ring_pts.extend(ordered[:-1])
            if len(ring_pts) >= 3:
                ring_pts.append(ring_pts[0])
                out_rings.append(np.array(ring_pts, dtype=np.float64))
        final_utm_polys.append(out_rings)

    return final_utm_polys


def validate_and_export_kml(
    fields: list[dict],
    final_utm_polys: list[list[np.ndarray]],
    out_kml_path: str,
) -> dict:
    """Validates all polygons in UTM, exports crisp KML preserving 7/12 owners, returns geometry audit metrics."""
    valid_polys_shapely = []
    repaired_count = 0
    area_changes = []
    vertex_counts = []

    kml_header = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>Ambi_Budruk AI Ground-Matched Gat Boundaries (Test)</name>
    <description>Generated by SoilPilot Model-Guided Elastic Registration + Topology-Safe Bund Snapping.</description>
    <Style id="yellowBoundary">
      <LineStyle>
        <color>ff00ffff</color>
        <width>2.5</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>
        <outline>1</outline>
      </PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
      <BalloonStyle>
        <text><![CDATA[
          <div style="font-family: Arial, sans-serif; font-size: 13px; line-height: 1.4;">
            <h3 style="margin: 0 0 6px 0; color: #b8860b;">Gat No: $[name]</h3>
            $[description]
          </div>
        ]]></text>
      </BalloonStyle>
    </Style>
"""
    placemarks = []

    for f, utm_rings in zip(fields, final_utm_polys):
        if not utm_rings:
            continue
        poly = Polygon(utm_rings[0], utm_rings[1:] if len(utm_rings) > 1 else None)
        if not poly.is_valid:
            repaired_count += 1
            poly = make_valid(poly)
            if poly.geom_type == "MultiPolygon":
                poly = max(poly.geoms, key=lambda g: g.area)
        valid_polys_shapely.append(poly)

        raw_utm_poly = Polygon(utm_ring(f["rings"][0]))
        if raw_utm_poly.area > 0:
            area_changes.append(abs(poly.area - raw_utm_poly.area) / raw_utm_poly.area * 100.0)

        ext_utm = np.array(poly.exterior.coords, dtype=np.float64)
        vertex_counts.append(len(ext_utm))
        ext_ll = lonlat_ring(ext_utm)
        outer_str = " ".join(f"{x:.7f},{y:.7f},0" for x, y in ext_ll)

        poly_xml = [
            f"""      <Polygon>
        <extrude>0</extrude>
        <tessellate>1</tessellate>
        <altitudeMode>clampToGround</altitudeMode>
        <outerBoundaryIs><LinearRing><coordinates>{outer_str}</coordinates></LinearRing></outerBoundaryIs>"""
        ]
        for interior in poly.interiors:
            in_ll = lonlat_ring(np.array(interior.coords, dtype=np.float64))
            in_str = " ".join(f"{x:.7f},{y:.7f},0" for x, y in in_ll)
            poly_xml.append(f"        <innerBoundaryIs><LinearRing><coordinates>{in_str}</coordinates></LinearRing></innerBoundaryIs>")
        poly_xml.append("      </Polygon>")

        calc_ha = poly.area / 10000.0
        holders = f["owners"]
        if holders:
            h_lines = [
                f"• {h['name']}" + (f" (Khata: {h['khata']})" if h["khata"] else "") + (f" - {h['area']} Ha" if h["area"] else "")
                for h in holders
            ]
            holders_html = f"<br/><b>7/12 Landholders ({len(holders)}):</b><br/>" + "<br/>".join(h_lines)
        else:
            holders_html = "<br/><b>7/12 Landholders:</b> <i>Government / Public / Pending</i>"

        pm = f"""    <Placemark>
      <name>{f['gat_no']}</name>
      <styleUrl>#yellowBoundary</styleUrl>
      <description><![CDATA[
        <b>Village:</b> आंबी बुद्रुक (Ambi_Budruk)<br/>
        <b>Gat No:</b> {f['gat_no']}<br/>
        <b>AI Aligned Area:</b> {poly.area:.1f} m² ({calc_ha:.4f} Ha)<br/>
        <b>Alignment Method:</b> AI Bund Model + TPS Elastic Warp + Shared-Topology Snap<br/>
        {holders_html}
      ]]></description>
{chr(10).join(poly_xml)}
    </Placemark>"""
        placemarks.append(pm)

    with open(out_kml_path, "w", encoding="utf-8") as fout:
        fout.write(kml_header + "\n".join(placemarks) + "\n  </Document>\n</kml>\n")

    # Compute exact overlap ratio = (sum(area_i) - union_area) / sum(area_i)
    sum_area = sum(p.area for p in valid_polys_shapely)
    union_area = unary_union(valid_polys_shapely).area
    overlap_pct = max(0.0, (sum_area - union_area) / sum_area * 100.0) if sum_area > 0 else 0.0

    return {
        "total_exported_gats": len(placemarks),
        "repaired_invalid_polygons": repaired_count,
        "all_valid_after_export": all(p.is_valid for p in valid_polys_shapely),
        "overlap_pct": round(overlap_pct, 4),
        "mean_abs_area_change_pct": round(float(np.mean(area_changes)), 2),
        "avg_vertices_per_gat": round(float(np.mean(vertex_counts)), 1),
    }


def render_zone_panels(
    patch,
    p_blend: np.ndarray,
    raw_utm: list[list[np.ndarray]],
    final_utm: list[list[np.ndarray]],
    ax: np.ndarray,
    ay: np.ndarray,
    zones: list[dict],
) -> None:
    """Renders crisp side-by-side Before (Raw Red) vs AI Aligned (Yellow) + AI Bund Map panels directly for chat."""
    # Pre-project polylines into image pixel space
    def poly_list_to_px(utm_list):
        px_polys = []
        for rings in utm_list:
            for r in rings:
                px = ax[0] + ax[1] * r[:, 0] + ax[2] * r[:, 1]
                py = ay[0] + ay[1] * r[:, 0] + ay[2] * r[:, 1]
                px_polys.append(list(zip(px, py)))
        return px_polys

    raw_px = poly_list_to_px(raw_utm)
    ai_px = poly_list_to_px(final_utm)

    for z in zones:
        tlx, tly = patch.lonlat_to_px(z["min_lon"], z["max_lat"])
        brx, bry = patch.lonlat_to_px(z["max_lon"], z["min_lat"])
        x0, x1 = max(0, int(tlx)), min(patch.width, int(brx))
        y0, y1 = max(0, int(tly)), min(patch.height, int(bry))
        sub_sat = patch.image[y0:y1, x0:x1]
        sh, sw = sub_sat.shape[:2]

        # Panel 1: Raw Mahabhumi (Red) vs AI Aligned (Bright Yellow)
        im_cmp = Image.fromarray(sub_sat.copy())
        d1 = ImageDraw.Draw(im_cmp)
        for pts in raw_px:
            if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pts):
                d1.line([(p[0] - x0, p[1] - y0) for p in pts], fill=(255, 65, 65), width=2)
        for pts in ai_px:
            if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pts):
                d1.line([(p[0] - x0, p[1] - y0) for p in pts], fill=(255, 225, 0), width=3)

        # Panel 2: Clean AI Output Alone (Bright Yellow just like Google Earth!)
        im_clean = Image.fromarray(sub_sat.copy())
        d2 = ImageDraw.Draw(im_clean)
        for pts in ai_px:
            if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pts):
                d2.line([(p[0] - x0, p[1] - y0) for p in pts], fill=(255, 225, 0), width=3)

        # Panel 3: AI Bund Probability Map
        sub_p = np.clip(p_blend[y0:y1, x0:x1] * 255.0, 0, 255).astype(np.uint8)
        sub_heat = cv2.cvtColor(cv2.applyColorMap(sub_p, cv2.COLORMAP_INFERNO), cv2.COLOR_BGR2RGB)
        im_heat = Image.fromarray(sub_heat)

        board = Image.new("RGB", (sw * 3 + 20, sh + 50), (20, 20, 20))
        board.paste(im_cmp, (0, 50))
        board.paste(im_clean, (sw + 10, 50))
        board.paste(im_heat, (sw * 2 + 20, 50))
        db = ImageDraw.Draw(board)
        db.text((12, 16), f"{z['label']} | RED=Raw Mahabhumi | YELLOW=AI Aligned", fill=(255, 255, 255))
        db.text((sw + 22, 16), "Clean Google-Earth Style AI Boundaries", fill=(255, 225, 0))
        db.text((sw * 2 + 32, 16), "Learned Bund/Road Probability Map", fill=(255, 180, 90))

        out_img = os.path.join(AI_ROOT, "visuals", f"ambi_{z['slug']}_ai_check.png")
        board.save(out_img)
        print(f"  Saved zone verification image: {out_img}")


def main() -> None:
    print("=" * 72)
    print("STEP 4: AMBI BUDRUK AI ELASTIC ALIGNMENT & TOPOLOGY BUND SNAPPING")
    print("=" * 72)
    t0 = time.time()

    model_bundle = joblib.load(os.path.join(AI_ROOT, "models", "bund_detector_best.joblib"))
    print(f"Loaded model bundle: {model_bundle['model_name']}")

    vname, fields = load_village_fields(AMBI_CODE)
    print(f"Loaded {len(fields)} untouched raw Gats for {vname} ({AMBI_CODE}).")

    utm_polys = [[utm_ring(r) for r in f["rings"]] for f in fields]
    raw_ex, raw_ny = sample_utm_boundaries(utm_polys, spacing_m=10.0)

    all_lons = [p[0] for f in fields for r in f["rings"] for p in r]
    all_lats = [p[1] for f in fields for r in f["rings"] for p in r]
    pad = 0.0020
    patch = download_satellite_patch(min(all_lons) - pad, min(all_lats) - pad, max(all_lons) + pad, max(all_lats) + pad, zoom=18)
    print(f"Ambi Budruk Zoom-18 mosaic: {patch.width}x{patch.height} px (~{patch.meters_per_pixel:.3f} m/px)")

    print("Running Bund Detector Model across full Ambi Budruk mosaic...")
    _, p_blend = compute_bund_attraction(patch.image, model_bundle)
    ax, ay = utm_to_px_affine_approx(patch)

    # Quantitative score BEFORE alignment (on fine 2px scale)
    s_fine = cv2.GaussianBlur(p_blend, (0, 0), sigmaX=2.2)
    raw_score = eval_score(s_fine, raw_ex, raw_ny, ax, ay)

    print("\nRunning Stage 4A (Coarse-to-Fine Automatic Elastic De-Warp)...")
    warped_utm, ctrl_nodes = stage4a_elastic_warp(utm_polys, p_blend, patch)
    w_ex, w_ny = sample_utm_boundaries(warped_utm, spacing_m=10.0)
    warped_score = eval_score(s_fine, w_ex, w_ny, ax, ay)

    print("\nRunning Stage 4B (Shared-Topology Active-Contour Bund Snapping)...")
    final_utm = stage4b_shared_topology_snap(warped_utm, p_blend, patch)
    f_ex, f_ny = sample_utm_boundaries(final_utm, spacing_m=10.0)
    final_score = eval_score(s_fine, f_ex, f_ny, ax, ay)

    out_kml = os.path.join(AI_ROOT, "outputs", "Ambi_Budruk_AI_Aligned_Test.kml")
    audit = validate_and_export_kml(fields, final_utm, out_kml)

    improvement_pct = ((final_score - raw_score) / max(raw_score, 1e-6)) * 100.0
    summary = {
        "village": vname,
        "village_code": AMBI_CODE,
        "edge_match_score_raw": round(raw_score, 4),
        "edge_match_score_after_4a_tps": round(warped_score, 4),
        "edge_match_score_after_4b_snap": round(final_score, 4),
        "edge_match_gain_pct": round(improvement_pct, 1),
        "accepted_tps_control_nodes": len(ctrl_nodes),
        "runtime_sec": round(time.time() - t0, 1),
        **audit,
    }
    print("\n--- QUANTITATIVE AUDIT SUMMARY (AMBI BUDRUK) ---")
    print(json.dumps(summary, indent=2))
    with open(os.path.join(AI_ROOT, "outputs", "ambi_budruk_ai_audit.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    # Render all 3 user-checked zones directly!
    zones = [
        {
            "slug": "zone1_ghumai_devi",
            "label": "ZONE 1 (North): Ghumai Devi & Jagtap Properties",
            "min_lon": 74.2775, "max_lon": 74.2855, "min_lat": 18.2855, "max_lat": 18.2925,
        },
        {
            "slug": "zone2_hotel_yashoda",
            "label": "ZONE 2 (South-West): Hotel Yashoda & Salunkhe Poultry",
            "min_lon": 74.2705, "max_lon": 74.2785, "min_lat": 18.2755, "max_lat": 18.2820,
        },
        {
            "slug": "zone3_gopal_baug",
            "label": "ZONE 3 (South-East): Gopal Baug & Stream V-Tip",
            "min_lon": 74.2760, "max_lon": 74.2875, "min_lat": 18.2695, "max_lat": 18.2785,
        },
    ]
    print("\nRendering 3 visual verification panels...")
    render_zone_panels(patch, p_blend, utm_polys, final_utm, ax, ay, zones)
    print(f"Done cleanly in {time.time() - t0:.1f}s! KML saved to: {out_kml}")


if __name__ == "__main__":
    main()
