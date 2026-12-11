"""
SoilPilot V5 — Advanced Ground-to-Gat Boundary Matching Engine.

Implements:
  - Task 1: verify_satellite_registration()
  - Task 2: extract_ground_boundary_network()
  - Task 3: match_gat_edges_to_ground()
  - Task 4: calculate_ground_displacement()
  - Task 5: stage5_gat_boundary_ground_alignment()
  - Task 6: reconstruct_shared_gat_edges()
  - Task 8: export_v5_visual_layers()
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Polygon

from alignment_core import (
    _extract_dominant_polygon,
    _fast_blur,
    _score_v3_grid,
    extract_classified_v3_samples,
    lonlat_ring,
    stage4a_v4_corridor_tps,
    stage4b_v4_straight_snap,
    utm_ring,
    utm_to_px_affine_approx,
)
from v5_alignment import (
    check_distortion_guards,
    fit_affine,
    fit_piecewise_affine,
    fit_similarity,
    fit_translation,
)
from v5_gat_topology import (
    build_shared_planar_network,
    close_planar_gaps_and_node_tjunctions,
    enforce_ring_orientation_and_dedup,
    reconstruct_from_planar_network,
)
from v5_validation import ControlPoint


# ---------------------------------------------------------------------------
# TASK 1: Satellite Image Registration Verification
# ---------------------------------------------------------------------------
def verify_satellite_registration(patch) -> dict[str, Any]:
    """
    Verifies satellite patch georeferencing (Web Mercator EPSG:3857 -> UTM EPSG:32643),
    pixel resolution, tile dimensions, and affine projection residual.
    Never modifies cadastral geometry to compensate for satellite misregistration.
    """
    h, w = patch.height, patch.width
    ax, ay = utm_to_px_affine_approx(patch)

    # Check 3x3 grid residual between exact Mercator->UTM and affine approximation
    px_pts = np.array(
        [[w * fx, h * fy] for fx in (0.1, 0.5, 0.9) for fy in (0.1, 0.5, 0.9)],
        dtype=np.float64,
    )
    ll_pts = [patch.px_to_lonlat(float(px), float(py)) for px, py in px_pts]
    utm_pts = utm_ring(ll_pts)
    pred_x = ax[0] + ax[1] * utm_pts[:, 0] + ax[2] * utm_pts[:, 1]
    pred_y = ay[0] + ay[1] * utm_pts[:, 0] + ay[2] * utm_pts[:, 1]
    aff_res_px = float(np.max(np.hypot(pred_x - px_pts[:, 0], pred_y - px_pts[:, 1])))

    return {
        "source_crs": "EPSG:3857",
        "target_crs": "EPSG:32643",
        "zoom": int(patch.zoom),
        "width_px": int(w),
        "height_px": int(h),
        "meters_per_pixel": round(float(patch.meters_per_pixel), 4),
        "tile_aligned": (w % 256 == 0 and h % 256 == 0),
        "affine_proj_residual_px": round(aff_res_px, 4),
        "affine_proj_residual_m": round(aff_res_px * float(patch.meters_per_pixel), 4),
        "registration_ok": (w > 0 and h > 0 and aff_res_px < 2.0),
    }


# ---------------------------------------------------------------------------
# TASK 2: Continuous Ground Boundary Extraction
# ---------------------------------------------------------------------------
@dataclass
class GroundSegment:
    seg_id: int
    p0_utm: np.ndarray  # (2,)
    p1_utm: np.ndarray  # (2,)
    mid_utm: np.ndarray  # (2,)
    theta: float  # [0, pi)
    length_m: float
    bclass: str  # field_bund | wall_curb | road_corridor | canal_water
    confidence: float


def extract_ground_boundary_network(
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
    roi_mask: np.ndarray | None = None,
    min_seg_len_m: float = 14.0,
    max_segments: int = 25000,
) -> dict[str, Any]:
    """
    Extracts continuous vector boundary segments from V4 probability maps
    (p_bund, c_wall, c_int, c_wat), classifies them (field_bund, wall_curb,
    road_corridor, canal_water), assigns confidence, and detects intersections.
    """
    mpp = float(patch.meters_per_pixel)
    bund_ridge = np.maximum(p_bund, 0.90 * c_wall).astype(np.float32)
    if roi_mask is not None:
        bund_ridge = bund_ridge * roi_mask.astype(np.float32)

    bg = cv2.GaussianBlur(bund_ridge, (0, 0), sigmaX=max(2.0, 12.0 / max(mpp, 0.2)))
    ridge_hp = np.clip(bund_ridge - 0.55 * bg, 0.0, 1.0)
    binary = (ridge_hp >= 0.22).astype(np.uint8) * 255

    k3 = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, k3)

    min_len_px = max(12, int(round(min_seg_len_m / max(mpp, 0.2))))
    lines = cv2.HoughLinesP(
        binary,
        rho=1.5,
        theta=np.pi / 180.0,
        threshold=max(20, min_len_px // 2),
        minLineLength=min_len_px,
        maxLineGap=max(4, int(round(4.0 / max(mpp, 0.2)))),
    )

    segments: list[GroundSegment] = []
    if lines is not None and len(lines) > 0:
        h, w = bund_ridge.shape
        for idx, line in enumerate(np.asarray(lines).reshape(-1, 4)):
            x0, y0, x1, y1 = int(line[0]), int(line[1]), int(line[2]), int(line[3])
            # Sample 5 points along pixel segment to classify & score confidence
            xs = np.clip(np.linspace(x0, x1, 5).astype(int), 0, w - 1)
            ys = np.clip(np.linspace(y0, y1, 5).astype(int), 0, h - 1)
            m_bund = float(np.mean(p_bund[ys, xs]))
            m_wall = float(np.mean(c_wall[ys, xs]))
            m_int = float(np.mean(c_int[ys, xs]))
            m_wat = float(np.mean(c_wat[ys, xs]))

            if m_wat >= 0.25:
                bclass = "canal_water"
            elif m_int >= 0.25 and m_wall >= 0.25:
                bclass = "road_corridor"
            elif m_wall > m_bund:
                bclass = "wall_curb"
            else:
                bclass = "field_bund"

            conf = float(np.clip(0.55 * max(m_bund, m_wall) + 0.45 * float(np.mean(ridge_hp[ys, xs])) * 2.0, 0.0, 1.0))
            if conf < 0.20:
                continue

            ll0 = patch.px_to_lonlat(float(x0), float(y0))
            ll1 = patch.px_to_lonlat(float(x1), float(y1))
            utm_pts = utm_ring([ll0, ll1])
            p0, p1 = utm_pts[0], utm_pts[1]
            length_m = float(np.hypot(p1[0] - p0[0], p1[1] - p0[1]))
            if length_m < min_seg_len_m:
                continue
            theta = float(math.atan2(p1[1] - p0[1], p1[0] - p0[0]) % math.pi)
            segments.append(
                GroundSegment(
                    seg_id=len(segments),
                    p0_utm=p0,
                    p1_utm=p1,
                    mid_utm=0.5 * (p0 + p1),
                    theta=theta,
                    length_m=length_m,
                    bclass=bclass,
                    confidence=round(conf, 3),
                )
            )

    if len(segments) > max_segments:
        segments.sort(key=lambda s: s.length_m * s.confidence, reverse=True)
        segments = segments[:max_segments]

    # Detect boundary intersections (endpoints within 4.0 m of each other)
    intersections = []
    if len(segments) >= 2:
        endpts = np.vstack([np.vstack([s.p0_utm, s.p1_utm]) for s in segments])
        tree = cKDTree(endpts)
        groups = tree.query_ball_tree(tree, r=4.0)
        visited = set()
        for i, nbrs in enumerate(groups):
            if i in visited or len(nbrs) < 2:
                continue
            for n in nbrs:
                visited.add(n)
            intersections.append(endpts[nbrs].mean(axis=0))

    mids = np.array([s.mid_utm for s in segments], dtype=np.float64) if segments else np.empty((0, 2))
    return {
        "segments": segments,
        "midpoints_utm": mids,
        "intersections_utm": np.array(intersections, dtype=np.float64) if intersections else np.empty((0, 2)),
        "class_counts": {
            c: sum(1 for s in segments if s.bclass == c)
            for c in ("field_bund", "wall_curb", "road_corridor", "canal_water")
        },
    }


# ---------------------------------------------------------------------------
# TASK 3: Gat Edge Matching to Ground Network
# ---------------------------------------------------------------------------
def _point_to_seg_vec(pt: np.ndarray, a: np.ndarray, b: np.ndarray) -> tuple[float, np.ndarray]:
    ab = b - a
    denom = float(ab[0] * ab[0] + ab[1] * ab[1])
    if denom < 1e-6:
        d = a - pt
        return float(np.hypot(d[0], d[1])), d
    t = float(np.clip(np.dot(pt - a, ab) / denom, 0.0, 1.0))
    proj = a + t * ab
    vec = proj - pt
    return float(np.hypot(vec[0], vec[1])), vec


def match_gat_edges_to_ground(
    utm_polys: list[list[np.ndarray]],
    records: list[dict],
    ground_network: dict[str, Any],
    search_radius_m: float = 40.0,
    min_edge_len_m: float = 10.0,
) -> list[dict[str, Any]]:
    """
    Matches each Gat's boundary segments against candidate ground boundaries using
    orientation similarity, perpendicular distance, segment continuity, and neural confidence.
    Flags ambiguous matches rather than blindly snapping to the nearest edge.
    """
    segments: list[GroundSegment] = ground_network.get("segments", [])
    mids: np.ndarray = ground_network.get("midpoints_utm", np.empty((0, 2)))
    if not segments or len(mids) == 0:
        return [
            {
                "gat_no": rec.get("gat_no", ""),
                "matched_edges": 0,
                "ambiguous_edges": 0,
                "correspondences": [],
                "match_confidence": 0.0,
            }
            for rec in records
        ]

    tree = cKDTree(mids)
    gat_matches: list[dict[str, Any]] = []

    for rec, rings in zip(records, utm_polys):
        if not rings or len(rings[0]) < 4:
            gat_matches.append({"gat_no": rec.get("gat_no", ""), "matched_edges": 0, "ambiguous_edges": 0, "correspondences": [], "match_confidence": 0.0})
            continue

        ext = rings[0]
        corrs = []
        ambiguous = 0
        for i in range(len(ext) - 1):
            a, b = ext[i], ext[i + 1]
            elen = float(np.hypot(b[0] - a[0], b[1] - a[1]))
            if elen < min_edge_len_m:
                continue
            mid = 0.5 * (a + b)
            theta_e = float(math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi)
            cand_idxs = tree.query_ball_point(mid, r=search_radius_m + 0.5 * elen)
            if not cand_idxs:
                continue

            scored = []
            for ci in cand_idxs:
                gs = segments[int(ci)]
                dtheta = abs(theta_e - gs.theta)
                dtheta = min(dtheta, math.pi - dtheta)
                orient_sim = math.cos(dtheta) ** 2
                if orient_sim < 0.70:  # > ~33 deg orientation mismatch
                    continue
                dist, vec = _point_to_seg_vec(mid, gs.p0_utm, gs.p1_utm)
                if dist > search_radius_m:
                    continue
                dist_score = math.exp(-(dist ** 2) / (2.0 * 18.0 ** 2))
                cont_score = min(1.0, gs.length_m / max(elen, 20.0))
                score = 0.40 * orient_sim + 0.35 * dist_score + 0.15 * gs.confidence + 0.10 * cont_score
                scored.append((score, dist, vec, gs))

            if not scored:
                continue
            scored.sort(key=lambda x: x[0], reverse=True)
            best_sc, best_d, best_vec, best_gs = scored[0]
            is_ambig = False
            if len(scored) >= 2:
                sec_sc, _, sec_vec, _ = scored[1]
                # Ambiguous if second-best has nearly equal score but points in a different direction (> 6 m apart)
                if (best_sc - sec_sc) < 0.05 and float(np.hypot(*(best_vec - sec_vec))) > 6.0:
                    is_ambig = True
                    ambiguous += 1

            if not is_ambig and best_sc >= 0.45:
                corrs.append({
                    "orig_xy": mid,
                    "target_xy": mid + best_vec,
                    "disp_xy": best_vec,
                    "confidence": round(float(best_sc), 3),
                    "ground_class": best_gs.bclass,
                })

        avg_conf = round(float(np.mean([c["confidence"] for c in corrs])), 3) if corrs else 0.0
        gat_matches.append({
            "gat_no": rec.get("gat_no", ""),
            "matched_edges": len(corrs),
            "ambiguous_edges": ambiguous,
            "correspondences": corrs,
            "match_confidence": avg_conf,
        })
    return gat_matches


def match_gat_junctions_to_ground(
    utm_polys: list[list[np.ndarray]],
    ground_network: dict[str, Any],
    search_radius_m: float = 18.0,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Junction-first (corner-to-corner) matching: extracts 3-way/4-way Gat corner
    nodes from the planar network and matches them to detected ground intersections.
    """
    inters: np.ndarray = ground_network.get("intersections_utm", np.empty((0, 2)))
    if len(inters) == 0 or not utm_polys:
        return np.empty((0, 2)), np.empty((0, 2))

    net = build_shared_planar_network(utm_polys, cluster_tol_m=0.5)
    if len(net.nodes) == 0:
        return np.empty((0, 2)), np.empty((0, 2))

    # Count unique incident edges per canonical node
    deg = np.zeros(len(net.nodes), dtype=np.int32)
    seen_edges = set()
    for r_edges_all in net.poly_ring_edges:
        for ring_edges in r_edges_all:
            for (u, v), _ in ring_edges:
                ek = (u, v) if u < v else (v, u)
                if ek not in seen_edges:
                    seen_edges.add(ek)
                    deg[u] += 1
                    deg[v] += 1

    junc_nodes = net.nodes[deg >= 3]
    if len(junc_nodes) == 0:
        return np.empty((0, 2)), np.empty((0, 2))

    tree = cKDTree(inters)
    dists, idxs = tree.query(junc_nodes, k=2, distance_upper_bound=search_radius_m)
    src_j, tgt_j = [], []
    for i, node_xy in enumerate(junc_nodes):
        d0 = float(dists[i, 0])
        d1 = float(dists[i, 1])
        if not np.isfinite(d0):
            continue
        # Reject ambiguous junctions where two ground intersections are nearly equidistant
        if np.isfinite(d1) and (d1 - d0) < 2.5:
            continue
        src_j.append(node_xy)
        tgt_j.append(inters[int(idxs[i, 0])])

    if not src_j:
        return np.empty((0, 2)), np.empty((0, 2))
    return np.array(src_j, dtype=np.float64), np.array(tgt_j, dtype=np.float64)


# ---------------------------------------------------------------------------
# TASK 4: Ground Displacement Calculation (EPSG:32643)
# ---------------------------------------------------------------------------
def calculate_ground_displacement(
    gat_matches: list[dict[str, Any]],
    min_confidence: float = 0.45,
) -> dict[str, Any]:
    """
    Aggregates reliable correspondence vectors in projected UTM meters (EPSG:32643),
    filters outliers via median/MAD, and preserves original geometry where evidence is insufficient.
    """
    src_pts, tgt_pts, confs = [], [], []
    for gm in gat_matches:
        for c in gm.get("correspondences", []):
            if c["confidence"] >= min_confidence:
                src_pts.append(c["orig_xy"])
                tgt_pts.append(c["target_xy"])
                confs.append(c["confidence"])

    if not src_pts:
        return {
            "control_points": [],
            "src_utm": np.empty((0, 2)),
            "tgt_utm": np.empty((0, 2)),
            "median_disp_xy": [0.0, 0.0],
            "inlier_count": 0,
            "sufficient_coverage": False,
        }

    src_arr = np.array(src_pts, dtype=np.float64)
    tgt_arr = np.array(tgt_pts, dtype=np.float64)
    disp = tgt_arr - src_arr
    med = np.median(disp, axis=0)
    dev = np.hypot(disp[:, 0] - med[0], disp[:, 1] - med[1])
    mad = float(np.median(dev)) + 1e-6
    inliers = dev <= max(18.0, 3.0 * mad)

    cps = []
    for idx in np.flatnonzero(inliers):
        cps.append(
            ControlPoint(
                cp_id=f"gm_{idx}",
                orig_xy=(float(src_arr[idx, 0]), float(src_arr[idx, 1])),
                target_xy=(float(tgt_arr[idx, 0]), float(tgt_arr[idx, 1])),
                source="ground_edge_matching",
                uncertainty_m=2.5,
                confidence=float(confs[idx]),
            )
        )

    return {
        "control_points": cps,
        "src_utm": src_arr[inliers],
        "tgt_utm": tgt_arr[inliers],
        "median_disp_xy": [round(float(med[0]), 2), round(float(med[1]), 2)],
        "inlier_count": len(cps),
        "sufficient_coverage": len(cps) >= 6,
    }


# ---------------------------------------------------------------------------
# TASK 5 & 6: Constrained Gat Alignment & Shared Edge Reconstruction
# ---------------------------------------------------------------------------
def reconstruct_shared_gat_edges(
    utm_polys: list[list[np.ndarray]],
    records: list[dict] | None = None,
    cluster_tol_m: float = 0.05,
    gap_snap_tol_m: float = 5.0,
) -> tuple[list[list[np.ndarray]], int]:
    """
    Transforms/snaps shared parcel boundaries once in a common planar network,
    closes T-junction gaps against roads/adjacent Gats, and reconstructs adjacent
    polygons using identical shared coordinates. Never removes land area to force zero overlap.
    """
    noded, _ = close_planar_gaps_and_node_tjunctions(utm_polys, records=records, snap_tol_m=gap_snap_tol_m)
    net = build_shared_planar_network(noded, cluster_tol_m=cluster_tol_m)
    recon = reconstruct_from_planar_network(net, fallback_polys=noded)
    oriented, _ = enforce_ring_orientation_and_dedup(recon)
    return oriented, net.shared_edge_count


def stage5_gat_boundary_ground_alignment(
    records: list[dict],
    utm_polys: list[list[np.ndarray]],
    p_bund: np.ndarray,
    c_wall: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
    fit_points: list[ControlPoint] | None = None,
    val_points: list[ControlPoint] | None = None,
    anchor_raw_utm: np.ndarray | None = None,
    anchor_aligned_utm: np.ndarray | None = None,
    apply_straight_snap: bool = True,
) -> dict[str, Any]:
    """
    Full Ground-to-Gat Boundary Matching & Constrained Alignment stage:
      1. Verifies satellite registration
      2. Extracts continuous ground boundary network
      3. Matches individual Gat edges to ground boundaries
      4. Calculates UTM ground displacement
      5. Compares candidate transforms (Translation, Similarity, Affine, Piecewise Affine)
         under distortion guards and reconstructs shared edges once.
    """
    reg = verify_satellite_registration(patch)

    # Coarse-to-fine: first estimate village-level global shift (+/- 145 m) so Gat edges
    # land within local matching radius of their true ground counterparts
    ax, ay = utm_to_px_affine_approx(patch)
    cw0, ri0, wi0, rw0, fi0 = extract_classified_v3_samples(records, utm_polys)
    _sub = lambda a, cap: a[::max(1, len(a) // cap)] if len(a) > cap else a
    scw, sri, swi, srw, sfi = _sub(cw0, 4500), _sub(ri0, 3500), _sub(wi0, 3500), _sub(rw0, 5000), _sub(fi0, 4000)
    _px_per_m = float(np.hypot(ax[1], ax[2]))
    f_bu_w = (0.55 * _fast_blur(p_bund, 20.0) + 0.45 * _fast_blur(p_bund, 7.0)).astype(np.float32)
    c_wall_hp = np.clip(c_wall - 0.55 * _fast_blur(c_wall, max(2.0, 40.0 * _px_per_m)), 0.0, 1.0).astype(np.float32)
    f_cwhp_w = _fast_blur(c_wall_hp, max(0.8, 9.0 * _px_per_m))
    f_ci_w = (0.55 * _fast_blur(c_int, 16.0) + 0.45 * _fast_blur(c_int, 5.5)).astype(np.float32)
    f_wa_w = (0.55 * _fast_blur(c_wat, 18.0) + 0.45 * _fast_blur(c_wat, 6.0)).astype(np.float32)
    f_wmax_w = np.maximum(f_wa_w, 0.45 * f_ci_w)
    gx_c, gy_c = np.meshgrid(np.arange(-145, 146, 8, dtype=np.float64), np.arange(-145, 146, 8, dtype=np.float64))
    dxs_c, dys_c = gx_c.ravel(), gy_c.ravel()
    scs_c = _score_v3_grid(
        dxs_c, dys_c, ax, ay, scw, sri, swi, srw, sfi,
        f_cwhp_w, f_ci_w, f_wa_w, f_wmax_w, f_bu_w, w_corr=2.2, w_wat=1.0, w_dry=2.0, chunk_s=64,
    )
    scs_c -= 0.025 * ((dxs_c + 24.0) ** 2 + (dys_c - 18.0) ** 2) / 3600.0
    bi_c = int(np.argmax(scs_c))
    coarse_shift = np.array([float(dxs_c[bi_c]), float(dys_c[bi_c])], dtype=np.float64)
    coarse_polys = [[r + coarse_shift for r in rings] for rings in utm_polys]

    g_net = extract_ground_boundary_network(p_bund, c_wall, c_int, c_wat, patch)

    # Prioritize road/canal corridors first, then match agricultural Gat edges + corner junctions
    corridor_mask = [r.get("kind") == "UNNUMBERED_WMS_PARCEL" for r in records]
    gat_matches = match_gat_edges_to_ground(coarse_polys, records, g_net, search_radius_m=24.0)
    junc_src, junc_tgt = match_gat_junctions_to_ground(coarse_polys, g_net, search_radius_m=18.0)
    disp_res = calculate_ground_displacement(gat_matches)

    if not disp_res["sufficient_coverage"]:
        recon_polys, shared_cnt = reconstruct_shared_gat_edges(coarse_polys)
        return {
            "aligned_utm_polys": recon_polys,
            "selected_method": "coarse_translation_only",
            "transform_fn": lambda xy, cs=coarse_shift: xy + cs,
            "registration": reg,
            "ground_network": g_net,
            "gat_matches": gat_matches,
            "displacement": disp_res,
            "distortion_guard": check_distortion_guards(utm_polys, recon_polys),
            "shared_edges_count": shared_cnt,
            "junction_anchors": 0,
        }

    # Map fine correspondences back from coarse_polys -> original utm_polys
    src = disp_res["src_utm"] - coarse_shift
    tgt = disp_res["tgt_utm"]
    if len(junc_src) > 0:
        # Filter junction anchors by median/MAD consistency and fuse with edge matches
        j_disp = junc_tgt - junc_src
        j_med = np.median(j_disp, axis=0)
        j_dev = np.hypot(j_disp[:, 0] - j_med[0], j_disp[:, 1] - j_med[1])
        j_keep = j_dev <= max(14.0, 2.5 * float(np.median(j_dev)))
        if np.any(j_keep):
            src = np.vstack([src, junc_src[j_keep] - coarse_shift])
            tgt = np.vstack([tgt, junc_tgt[j_keep]])
    if fit_points:
        f_src = np.array([p.orig_xy for p in fit_points], dtype=np.float64)
        f_tgt = np.array([p.target_xy for p in fit_points], dtype=np.float64)
        src = f_src
        tgt = f_tgt

    anc_r = anchor_raw_utm
    anc_t = anchor_aligned_utm
    if fit_points:
        anc_r = np.array([p.orig_xy for p in fit_points], dtype=np.float64)
        anc_t = np.array([p.target_xy for p in fit_points], dtype=np.float64)

    # Also compute V4 corridor-locked TPS + straight-edge bund snap for direct model comparison
    tps_polys, _, _, _ = stage4a_v4_corridor_tps(
        records, utm_polys, p_bund, c_wall, c_int, c_wat, patch,
        anchor_raw_utm=anc_r,
        anchor_aligned_utm=anc_t,
    )
    if apply_straight_snap:
        tps_polys = stage4b_v4_straight_snap(tps_polys, p_bund, c_wall, patch)
    # Repair any minor snapping self-intersections cleanly before distortion check
    from shapely.validation import make_valid
    repaired_tps = []
    for rings in tps_polys:
        if not rings or len(rings[0]) < 4:
            repaired_tps.append(rings)
            continue
        p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        if not p.is_valid:
            p = _extract_dominant_polygon(make_valid(p))
        if p is not None and p.geom_type == "Polygon" and not p.is_empty:
            nr = [np.array(p.exterior.coords, dtype=np.float64)] + [np.array(h.coords, dtype=np.float64) for h in p.interiors]
            repaired_tps.append(nr)
        else:
            repaired_tps.append(rings)
    tps_polys = repaired_tps

    candidates = [
        ("global_translation", fit_translation(src, tgt), None),
        ("similarity", fit_similarity(src, tgt), None),
        ("affine", fit_affine(src, tgt), None),
        ("piecewise_affine", fit_piecewise_affine(src, tgt), None),
        ("regularized_tps_snapped", None, tps_polys),
    ]

    best_name = "original_preserved"
    best_fn = lambda xy: xy
    best_polys = utm_polys
    best_score = float("inf")
    best_guard = check_distortion_guards(utm_polys, utm_polys)

    val_src = np.array([p.orig_xy for p in val_points], dtype=np.float64) if val_points else src
    val_tgt = np.array([p.target_xy for p in val_points], dtype=np.float64) if val_points else tgt

    for name, fn, pre_polys in candidates:
        if pre_polys is not None:
            cand_polys = pre_polys
            fn_eval = fit_piecewise_affine(src, tgt) if len(src) >= 6 else fit_translation(src, tgt)
        else:
            cand_polys = [[fn(r) for r in rings] for rings in utm_polys]
            if apply_straight_snap and name == "piecewise_affine":
                cand_polys = stage4b_v4_straight_snap(cand_polys, p_bund, c_wall, patch)
            fn_eval = fn
        guard = check_distortion_guards(utm_polys, cand_polys)
        if not guard["safe"]:
            print(f"  [V5 Candidate Rejected] {name}: {guard}", flush=True)
            continue
        if val_points:
            pred = fn_eval(val_src)
            err = float(np.mean(np.hypot(pred[:, 0] - val_tgt[:, 0], pred[:, 1] - val_tgt[:, 1])))
        else:
            # When no independent val_points exist, score by bund/corridor alignment + low distortion
            from alignment_core import eval_score, sample_utm_boundaries
            s_eval = np.maximum(p_bund, 0.95 * c_wall).astype(np.float32)
            ex, ny = sample_utm_boundaries(cand_polys, spacing_m=12.0)
            b_sc = eval_score(s_eval, ex, ny, ax, ay)
            err = (1.0 - b_sc) * 10.0 + 0.05 * abs(guard["area_change_pct"])
        if err < best_score:
            best_score = err
            best_name = name
            best_fn = fn_eval
            best_polys = cand_polys
            best_guard = guard

    recon_polys, shared_cnt = reconstruct_shared_gat_edges(best_polys, records=records)
    return {
        "aligned_utm_polys": recon_polys,
        "selected_method": best_name,
        "transform_fn": best_fn,
        "registration": reg,
        "ground_network": g_net,
        "gat_matches": gat_matches,
        "displacement": disp_res,
        "distortion_guard": best_guard,
        "shared_edges_count": shared_cnt,
        "junction_anchors": int(len(junc_src)),
    }


# ---------------------------------------------------------------------------
# TASK 8: Visual Comparison & Vector Layer Exports
# ---------------------------------------------------------------------------
def export_v5_visual_layers(
    out_dir: str,
    village_en: str,
    orig_utm_polys: list[list[np.ndarray]],
    corr_utm_polys: list[list[np.ndarray]],
    records: list[dict],
    ground_network: dict[str, Any],
    gat_reports: list[dict[str, Any]],
) -> dict[str, str]:
    """Exports GeoJSON layers for ground boundaries, displacement vectors, and confidence heatmap."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}

    # 1. Ground Boundary Vector Layer
    gb_feats = []
    for s in ground_network.get("segments", []):
        ll = lonlat_ring(np.vstack([s.p0_utm, s.p1_utm]))
        gb_feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[round(p[0], 7), round(p[1], 7)] for p in ll]},
            "properties": {"seg_id": s.seg_id, "class": s.bclass, "confidence": s.confidence, "length_m": round(s.length_m, 2)},
        })
    gb_path = os.path.join(out_dir, f"{village_en}_Ground_Boundaries.geojson")
    with open(gb_path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": gb_feats}, f)
    paths["ground_boundaries_geojson"] = gb_path

    # 2. Displacement Vectors & 3. Confidence Heatmap
    dv_feats, ch_feats = [], []
    for o_r, c_r, rec, gr in zip(orig_utm_polys, corr_utm_polys, records, gat_reports):
        if not o_r or not c_r or len(o_r[0]) < 4 or len(c_r[0]) < 4:
            continue
        oc = Polygon(o_r[0]).centroid
        cc = Polygon(c_r[0]).centroid
        ll_vec = lonlat_ring(np.array([[oc.x, oc.y], [cc.x, cc.y]], dtype=np.float64))
        dv_feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[round(p[0], 7), round(p[1], 7)] for p in ll_vec]},
            "properties": {"gat_no": rec.get("gat_no", ""), "disp_m": gr.get("mean_displacement_m", 0.0)},
        })
        ring_ll = lonlat_ring(c_r[0])
        ch_feats.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[round(p[0], 7), round(p[1], 7)] for p in ring_ll]]},
            "properties": {
                "gat_no": rec.get("gat_no", ""),
                "validation_status": gr.get("validation_status", ""),
                "area_change_pct": gr.get("area_change_pct", 0.0),
            },
        })

    dv_path = os.path.join(out_dir, f"{village_en}_Displacement_Vectors.geojson")
    with open(dv_path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": dv_feats}, f)
    paths["displacement_vectors_geojson"] = dv_path

    ch_path = os.path.join(out_dir, f"{village_en}_Confidence_Heatmap.geojson")
    with open(ch_path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": ch_feats}, f)
    paths["confidence_heatmap_geojson"] = ch_path
    return paths
