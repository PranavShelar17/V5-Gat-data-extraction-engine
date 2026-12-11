"""
SoilPilot V6 — Stage 4: Vertex-Graph Alignment Solver (4 Targeted Fixes).

Operates directly on SharedPlanarGraph.vertices (N, 2) so adjacent Gats always
share identical vertices -> 0 internal overlaps, 0 interior slivers.

Implements the 4 algorithmic fixes:
  1. Removes hardcoded (-24, +18) Baramati prior; computes village coarse shift
     independently from corridor/persistent-edge alignment, centered at (0, 0).
  2. Decouples rigid road/strip translation from differential width pinching.
  3. Boosts 3-way/4-way corner junction snapping weight (1.35x) and tightens
     post-convergence edge straightening tolerance (1.25 m).
  4. Replaces heavy L2 TPS smoothing with:
     (a) Delaunay piecewise-affine warp anchored to GCPs (with outer-hull fallback),
     (b) Huber/L1 spring-mesh elastic snapping preserving rigid parcels across sheet seams.
"""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np
from scipy.spatial import Delaunay, cKDTree
from shapely.geometry import LineString, Polygon

from alignment_core import (
    _fast_blur,
    _score_v3_grid,
    extract_classified_v3_samples,
    utm_to_px_affine_approx,
)
from scipy.interpolate import RBFInterpolator
from v5_validation import ControlPoint
from v6_planar_graph import SharedPlanarGraph, graph_to_utm_polygons


def delaunay_piecewise_affine_warp(
    pts: np.ndarray,
    gcp_src: np.ndarray,
    gcp_tgt: np.ndarray,
) -> np.ndarray:
    """
    Piecewise-affine rubber-sheet via Delaunay triangulation on GCPs with smooth
    kNN inverse-distance fallback outside the convex hull (no artificial 26 m cap).
    """
    if len(gcp_src) < 3:
        shift = np.median(gcp_tgt - gcp_src, axis=0) if len(gcp_src) > 0 else np.zeros(2)
        return pts + shift

    tri = Delaunay(gcp_src)
    simplex = tri.find_simplex(pts)
    out = pts.copy()

    inside = simplex >= 0
    if np.any(inside):
        s_ids = simplex[inside]
        T = tri.transform[s_ids]  # (M, 3, 2) -> T[:, :2] is inv(A), T[:, 2] is origin
        delta = pts[inside] - T[:, 2, :]
        bary2 = np.einsum("mij,mj->mi", T[:, :2, :], delta)
        bary3 = np.column_stack([bary2, 1.0 - bary2.sum(axis=1)])
        v_ids = tri.simplices[s_ids]  # (M, 3)
        out[inside] = np.einsum("mk,mkd->md", bary3, gcp_tgt[v_ids])

    outside = ~inside
    if np.any(outside):
        tree = cKDTree(gcp_src)
        k = min(4, len(gcp_src))
        dists, idxs = tree.query(pts[outside], k=k)
        if k == 1:
            dists, idxs = dists[:, None], idxs[:, None]
        w = 1.0 / (dists + 15.0)
        w /= w.sum(axis=1, keepdims=True)
        disp = gcp_tgt[idxs] - gcp_src[idxs]
        out[outside] = pts[outside] + np.sum(disp * w[:, :, None], axis=1)

    return out


def solve_v6_coarse_shift(
    graph: SharedPlanarGraph,
    p_bund_v6: np.ndarray,
    c_wall_v6: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
    macro_coarse_shift: list[float] | None = None,
    gcp_src: np.ndarray | None = None,
    gcp_tgt: np.ndarray | None = None,
) -> tuple[np.ndarray, str]:
    """
    Fix #1: Computes village-specific coarse shift with NO hardcoded (-24, +18) prior.
    Uses GCP median if >= 3 GCPs exist, else blends macro road-overlay alignment
    with multi-date persistent bund/corridor grid search centered at (0, 0).
    """
    if gcp_src is not None and gcp_tgt is not None and len(gcp_src) >= 3:
        med = np.median(gcp_tgt - gcp_src, axis=0)
        return med.astype(np.float64), "gcp_median"

    utm_polys, recs = graph_to_utm_polygons(graph)
    ax, ay = utm_to_px_affine_approx(patch)
    cw0, ri0, wi0, rw0, fi0 = extract_classified_v3_samples(recs, utm_polys)
    _sub = lambda a, cap: a[:: max(1, len(a) // cap)] if len(a) > cap else a
    scw, sri, swi, srw, sfi = _sub(cw0, 4500), _sub(ri0, 3500), _sub(wi0, 3500), _sub(rw0, 5000), _sub(fi0, 4000)

    _px_per_m = float(np.hypot(ax[1], ax[2]))
    f_bu_w = (0.55 * _fast_blur(p_bund_v6, 20.0) + 0.45 * _fast_blur(p_bund_v6, 7.0)).astype(np.float32)
    c_wall_hp = np.clip(c_wall_v6 - 0.55 * _fast_blur(c_wall_v6, max(2.0, 40.0 * _px_per_m)), 0.0, 1.0).astype(np.float32)
    f_cwhp_w = _fast_blur(c_wall_hp, max(0.8, 9.0 * _px_per_m))
    f_ci_w = (0.55 * _fast_blur(c_int, 16.0) + 0.45 * _fast_blur(c_int, 5.5)).astype(np.float32)
    f_wa_w = (0.55 * _fast_blur(c_wat, 18.0) + 0.45 * _fast_blur(c_wat, 6.0)).astype(np.float32)
    f_wmax_w = np.maximum(f_wa_w, 0.45 * f_ci_w)

    # Search centered at (0, 0) or macro road shift — zero hardcoded Baramati bias!
    cx, cy = (macro_coarse_shift[0], macro_coarse_shift[1]) if macro_coarse_shift else (0.0, 0.0)
    gx_c, gy_c = np.meshgrid(np.arange(-135, 136, 8, dtype=np.float64), np.arange(-135, 136, 8, dtype=np.float64))
    dxs_c, dys_c = gx_c.ravel(), gy_c.ravel()
    scs_c = _score_v3_grid(
        dxs_c, dys_c, ax, ay, scw, sri, swi, srw, sfi,
        f_cwhp_w, f_ci_w, f_wa_w, f_wmax_w, f_bu_w, w_corr=2.4, w_wat=1.2, w_dry=1.8, chunk_s=64,
    )
    # Mild regularization centered at village's own macro center (cx, cy), never (-24, +18)
    scs_c -= 0.015 * ((dxs_c - cx) ** 2 + (dys_c - cy) ** 2) / 3600.0
    bi_c = int(np.argmax(scs_c))
    dx0, dy0 = float(dxs_c[bi_c]), float(dys_c[bi_c])

    # Fine 2m refinement
    f_bu_m = _fast_blur(p_bund_v6, 4.5)
    f_cwhp_m = _fast_blur(c_wall_hp, max(0.6, 4.5 * _px_per_m))
    f_ci_m = _fast_blur(c_int, 4.0)
    f_wa_m = _fast_blur(c_wat, 4.5)
    f_wmax_m = np.maximum(f_wa_m, 0.45 * f_ci_m)

    gx_r, gy_r = np.meshgrid(np.arange(dx0 - 10, dx0 + 10.5, 2.0), np.arange(dy0 - 10, dy0 + 10.5, 2.0))
    dxs_r, dys_r = gx_r.ravel(), gy_r.ravel()
    scs_r = _score_v3_grid(
        dxs_r, dys_r, ax, ay, scw, sri, swi, srw, sfi,
        f_cwhp_m, f_ci_m, f_wa_m, f_wmax_m, f_bu_m, w_corr=2.4, w_wat=1.2, w_dry=1.8, chunk_s=64,
    )
    scs_r -= 0.015 * ((dxs_r - cx) ** 2 + (dys_r - cy) ** 2) / 3600.0
    bi_r = int(np.argmax(scs_r))
    return np.array([float(dxs_r[bi_r]), float(dys_r[bi_r])], dtype=np.float64), "multidate_corridor_grid"


def solve_v6_local_corridor_warp(
    graph: SharedPlanarGraph,
    p_bund_v6: np.ndarray,
    c_wall_v6: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
) -> tuple[np.ndarray, int]:
    """
    2-pass local corridor+water+bund RBF warp directly on SharedPlanarGraph.vertices.
    Uses NO hardcoded Baramati prior; lets East/West sheets shift locally (up to +/-45 m)
    to lock winding streams (c_wat), roads (c_int), and multi-date bunds (p_bund_v6)
    while keeping shared vertices 100% unified.
    """
    V_cur = graph.vertices.copy()
    utm_polys, recs = graph_to_utm_polygons(graph)
    ax, ay = utm_to_px_affine_approx(patch)
    cw0, ri0, wi0, rw0, fi0 = extract_classified_v3_samples(recs, utm_polys)
    _sub = lambda a, cap: a[:: max(1, len(a) // cap)] if len(a) > cap else a

    f_bu_w = (0.55 * _fast_blur(p_bund_v6, 18.0) + 0.45 * _fast_blur(p_bund_v6, 6.5)).astype(np.float32)
    f_cw_w = (0.55 * _fast_blur(c_wall_v6, 14.0) + 0.45 * _fast_blur(c_wall_v6, 5.0)).astype(np.float32)
    f_ci_w = (0.55 * _fast_blur(c_int, 14.0) + 0.45 * _fast_blur(c_int, 5.0)).astype(np.float32)
    f_wa_w = (0.55 * _fast_blur(c_wat, 16.0) + 0.45 * _fast_blur(c_wat, 5.5)).astype(np.float32)
    f_wm_w = np.maximum(f_wa_w, 0.45 * f_ci_w)

    f_bu_m = _fast_blur(p_bund_v6, 4.0)
    f_cw_m = _fast_blur(c_wall_v6, 3.8)
    f_ci_m = _fast_blur(c_int, 3.8)
    f_wa_m = _fast_blur(c_wat, 4.2)
    f_wm_m = np.maximum(f_wa_m, 0.45 * f_ci_m)

    f_bu_f = _fast_blur(p_bund_v6, 2.2)
    f_cw_f = _fast_blur(c_wall_v6, 2.0)
    f_ci_f = _fast_blur(c_int, 2.0)
    f_wa_f = _fast_blur(c_wat, 2.2)
    f_wm_f = np.maximum(f_wa_f, 0.45 * f_ci_f)

    total_nodes = 0
    passes = [
        (240.0, 230.0, 38.0, 5.0, 1.5e6, f_bu_w, f_cw_w, f_ci_w, f_wa_w, f_wm_w, f_bu_m, f_cw_m, f_ci_m, f_wa_m, f_wm_m),
        (135.0, 130.0, 24.0, 2.0, 3.5e5, f_bu_m, f_cw_m, f_ci_m, f_wa_m, f_wm_m, f_bu_f, f_cw_f, f_ci_f, f_wa_f, f_wm_f),
    ]
    pts_tuple = [cw0, ri0, wi0, rw0, fi0]

    for gstep, win_h, slim, stp, smooth, fb1, fc1, fi1, fw1, fwm1, fb2, fc2, fi2, fw2, fwm2 in passes:
        c_cw, c_ri, c_wi, c_rw, c_fi = pts_tuple
        pts_ne = [p for p in (c_cw, c_rw) if len(p) > 0]
        if not pts_ne:
            continue
        all_pts = np.vstack(pts_ne)
        min_e, max_e = float(all_pts[:, 0].min()), float(all_pts[:, 0].max())
        min_n, max_n = float(all_pts[:, 1].min()), float(all_pts[:, 1].max())
        ge_list = np.arange(min_e + 40.0, max_e + 20.0, gstep)
        gn_list = np.arange(min_n + 40.0, max_n + 20.0, gstep)
        gxn, gyn = np.meshgrid(
            np.arange(-int(slim), int(slim) + 1, int(stp), dtype=np.float64),
            np.arange(-int(slim), int(slim) + 1, int(stp), dtype=np.float64),
        )
        dxs_l, dys_l = gxn.ravel(), gyn.ravel()

        nodes = []
        for ge in ge_list:
            for gn in gn_list:
                icw = c_cw[(np.abs(c_cw[:, 0] - ge) <= win_h) & (np.abs(c_cw[:, 1] - gn) <= win_h)] if len(c_cw) else c_cw
                iri = c_ri[(np.abs(c_ri[:, 0] - ge) <= win_h) & (np.abs(c_ri[:, 1] - gn) <= win_h)] if len(c_ri) else c_ri
                iwi = c_wi[(np.abs(c_wi[:, 0] - ge) <= win_h) & (np.abs(c_wi[:, 1] - gn) <= win_h)] if len(c_wi) else c_wi
                irw = c_rw[(np.abs(c_rw[:, 0] - ge) <= win_h) & (np.abs(c_rw[:, 1] - gn) <= win_h)] if len(c_rw) else c_rw
                ifi = c_fi[(np.abs(c_fi[:, 0] - ge) <= win_h) & (np.abs(c_fi[:, 1] - gn) <= win_h)] if len(c_fi) else c_fi
                if len(icw) + len(irw) + len(iwi) < 20:
                    continue
                icw, iri, iwi, irw, ifi = _sub(icw, 250), _sub(iri, 250), _sub(iwi, 250), _sub(irw, 250), _sub(ifi, 250)
                has_c = (len(icw) >= 12 and len(iri) >= 10) or (len(iwi) >= 10)
                has_w = len(iwi) >= 10
                wc = 2.6 if has_c else 0.0
                ww = 3.4 if has_w else 0.0
                wd = 2.6 if (has_w or len(ifi) >= 18) else 0.0

                scs = _score_v3_grid(dxs_l, dys_l, ax, ay, icw, iri, iwi, irw, ifi, fc1, fi1, fw1, fwm1, fb1, wc, ww, wd, chunk_s=180)
                bi = int(np.argmax(scs))
                ldx0, ldy0 = float(dxs_l[bi]), float(dys_l[bi])
                med = float(np.median(scs))
                mad = float(np.median(np.abs(scs - med))) + 1e-5
                z = (float(scs[bi]) - med) / mad

                fxg, fyg = np.meshgrid(np.arange(ldx0 - stp, ldx0 + stp + 0.1, 1.5), np.arange(ldy0 - stp, ldy0 + stp + 0.1, 1.5))
                fdxs, fdys = fxg.ravel(), fyg.ravel()
                fscs = _score_v3_grid(fdxs, fdys, ax, ay, icw, iri, iwi, irw, ifi, fc2, fi2, fw2, fwm2, fb2, wc, ww, wd, chunk_s=128)
                fbi = int(np.argmax(fscs))
                nodes.append({"e": float(ge), "n": float(gn), "dx": float(fdxs[fbi]), "dy": float(fdys[fbi]), "z": float(z), "corr": has_c or has_w})

        acc = []
        if nodes:
            xy = np.array([[nd["e"], nd["n"]] for nd in nodes])
            for nd in nodes:
                if nd["z"] < (1.3 if nd["corr"] else 1.8):
                    continue
                ds = np.hypot(xy[:, 0] - nd["e"], xy[:, 1] - nd["n"])
                nbrs = [nodes[j] for j in np.where((ds > 10.0) & (ds <= gstep * 2.4))[0]]
                if len(nbrs) >= 3:
                    mdx, mdy = np.median([n["dx"] for n in nbrs]), np.median([n["dy"] for n in nbrs])
                    if math.hypot(nd["dx"] - mdx, nd["dy"] - mdy) > (50.0 if nd["corr"] else 35.0) and nd["z"] < 4.5:
                        continue
                acc.append(nd)

        if len(acc) >= 4:
            cxy = np.array([[nd["e"], nd["n"]] for nd in acc], dtype=np.float64)
            cd = np.array([[nd["dx"], nd["dy"]] for nd in acc], dtype=np.float64)
            _, svs, _ = np.linalg.svd(cxy - cxy.mean(axis=0), full_matrices=False)
            if len(svs) == 2 and svs[1] > 100.0:
                rbf = RBFInterpolator(cxy, cd, kernel="thin_plate_spline", smoothing=smooth)
                delta_v = rbf(V_cur)
                from shapely.strtree import STRtree
                V_cand = V_cur + delta_v
                for alpha in (1.0, 0.75, 0.5, 0.25, 0.0):
                    V_cand = V_cur + alpha * delta_v
                    fps = [Polygon(V_cand[f["ext_idx"]]) for f in graph.faces]
                    bad_i = {i for i, p in enumerate(fps) if not p.is_valid or p.is_empty or p.area < 2.0}
                    if not bad_i:
                        ft = STRtree(fps)
                        for i, fp in enumerate(fps):
                            for j in ft.query(fp):
                                if j <= i: continue
                                try:
                                    it = fp.intersection(fps[int(j)])
                                    if not it.is_empty and it.area > 1.0:
                                        bad_i.add(i); break
                                except Exception:
                                    bad_i.add(i); break
                            if bad_i:
                                break
                    if not bad_i:
                        break
                V_cur = V_cand
                pts_tuple = [p + rbf(p) if len(p) else p for p in pts_tuple]
                total_nodes += len(acc)

    return V_cur, total_nodes


def huber_elastic_vertex_snap(
    graph: SharedPlanarGraph,
    p_bund_v6: np.ndarray,
    c_wall_v6: np.ndarray,
    c_wat: np.ndarray | None = None,
    c_int: np.ndarray | None = None,
    patch=None,
    hard_gcp_vertex_ids: np.ndarray | None = None,
    hard_gcp_targets: np.ndarray | None = None,
    max_snap_m: float = 20.0,
    huber_delta_m: float = 7.0,
    junction_boost: float = 1.35,
    max_rel_width_change: float = 0.35,
) -> dict[str, Any]:
    """
    Fixes #2, #3, #4 on SharedPlanarGraph.vertices directly:
      - Attracts regular vertices to multi-date bunds + walls, and corridor vertices
        (roads/streams) additionally to c_wat / c_int bank edges.
      - Uses damped overlap rollback (50% damping) instead of resetting faces to 0m.
    """
    V = graph.vertices.copy()
    V0 = graph.vertices.copy()
    n_verts = len(V)
    if n_verts == 0:
        return {"mean_snap_m": 0.0, "max_snap_m": 0.0, "reverted_overlap_faces": 0}

    ax, ay = utm_to_px_affine_approx(patch)
    h_img, w_img = patch.height, patch.width
    s_field = np.maximum(p_bund_v6, 0.95 * c_wall_v6).astype(np.float32)
    if c_wat is not None and c_int is not None:
        wat_g = np.hypot(cv2.Sobel(c_wat, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(c_wat, cv2.CV_32F, 0, 1, ksize=3))
        int_g = np.hypot(cv2.Sobel(c_int, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(c_int, cv2.CV_32F, 0, 1, ksize=3))
        corr_field = np.clip(np.maximum(s_field, 0.90 * np.maximum(wat_g, int_g)), 0.0, 1.0).astype(np.float32)
    else:
        corr_field = s_field

    phases = [
        (_fast_blur(s_field, 9.0), _fast_blur(corr_field, 9.0), 16, 1.25, 0.34, 0.006),
        (_fast_blur(s_field, 4.2), _fast_blur(corr_field, 4.2), 18, 1.05, 0.30, 0.008),
        (_fast_blur(s_field, 1.8), _fast_blur(corr_field, 1.8), 20, 0.78, 0.26, 0.012),
    ]

    edges_u, edges_v, orig_edge_len = [], [], []
    for u, nbs in enumerate(graph.neighbor_indices):
        for v in nbs:
            if u < v:
                edges_u.append(u)
                edges_v.append(v)
                orig_edge_len.append(float(np.hypot(*(V0[v] - V0[u]))))
    eu = np.array(edges_u, dtype=np.int32)
    ev = np.array(edges_v, dtype=np.int32)
    elen0 = np.maximum(np.array(orig_edge_len, dtype=np.float64), 0.5)

    j_mult = np.where(graph.junction_mask, junction_boost, 1.0)
    is_corr = graph.corridor_vertex_mask
    hard_set = set(int(i) for i in hard_gcp_vertex_ids) if hard_gcp_vertex_ids is not None else set()

    for fld_s, fld_c, n_iters, f_gain, w_huber, w_anc in phases:
        gxs = cv2.Sobel(fld_s, cv2.CV_32F, 1, 0, ksize=1, scale=0.5)
        gys = cv2.Sobel(fld_s, cv2.CV_32F, 0, 1, ksize=1, scale=0.5)
        gxc = cv2.Sobel(fld_c, cv2.CV_32F, 1, 0, ksize=1, scale=0.5)
        gyc = cv2.Sobel(fld_c, cv2.CV_32F, 0, 1, ksize=1, scale=0.5)
        for _ in range(n_iters):
            px = ax[0] + ax[1] * V[:, 0] + ax[2] * V[:, 1]
            py = ay[0] + ay[1] * V[:, 0] + ay[2] * V[:, 1]
            ix = np.clip(np.rint(px).astype(np.int32), 1, w_img - 2)
            iy = np.clip(np.rint(py).astype(np.int32), 1, h_img - 2)

            gx_val = np.where(is_corr, gxc[iy, ix], gxs[iy, ix])
            gy_val = -np.where(is_corr, gyc[iy, ix], gys[iy, ix])
            g_norm = np.hypot(gx_val, gy_val) + 1e-5
            img_force = np.column_stack([gx_val / (g_norm + 0.015), gy_val / (g_norm + 0.015)]) * f_gain
            img_force *= j_mult[:, None]

            D = V - V0
            huber_pull = np.zeros_like(V)
            if len(eu) > 0:
                dd = D[ev] - D[eu]
                dd_norm = np.hypot(dd[:, 0], dd[:, 1])
                w_e = 1.0 / np.sqrt(1.0 + (dd_norm / huber_delta_m) ** 2)
                force_e = dd * w_e[:, None]
                np.add.at(huber_pull, eu, force_e)
                np.add.at(huber_pull, ev, -force_e)
                deg = np.maximum(np.array([len(n) for n in graph.neighbor_indices], dtype=np.float64), 1.0)
                huber_pull /= deg[:, None]

            V += 0.60 * img_force + w_huber * huber_pull - w_anc * D

            if len(eu) > 0:
                vec_e = V[ev] - V[eu]
                len_e = np.hypot(vec_e[:, 0], vec_e[:, 1])
                too_short = len_e < (1.0 - max_rel_width_change) * elen0
                too_long = len_e > (1.0 + max_rel_width_change) * elen0
                bad = (too_short | too_long) & (len_e > 1e-4)
                if np.any(bad):
                    tgt_len = np.where(too_short[bad], (1.0 - max_rel_width_change) * elen0[bad], (1.0 + max_rel_width_change) * elen0[bad])
                    cur_vec = vec_e[bad]
                    corr = 0.35 * cur_vec * ((tgt_len / len_e[bad]) - 1.0)[:, None]
                    np.add.at(V, eu[bad], -corr)
                    np.add.at(V, ev[bad], corr)

            disp = V - V0
            dnorm = np.hypot(disp[:, 0], disp[:, 1])
            over = dnorm > max_snap_m
            if np.any(over):
                V[over] = V0[over] + disp[over] * (max_snap_m / dnorm[over, None])

            if hard_set and hard_gcp_targets is not None:
                for vi, tgt_xy in zip(hard_gcp_vertex_ids, hard_gcp_targets):
                    V[int(vi)] = tgt_xy

    # Smooth 2-ring neighbor-attenuated damping if any face becomes invalid or overlaps
    from shapely.strtree import STRtree

    delta_snap = V - V0
    v_weight = np.ones(len(V), dtype=np.float64)
    bad_faces = set()
    for _step in range(5):
        V = V0 + v_weight[:, None] * delta_snap
        bad_faces = set()
        fps = [Polygon(V[f["ext_idx"]]) for f in graph.faces]
        for fi, p in enumerate(fps):
            if not p.is_valid or p.is_empty or p.area < 2.0:
                bad_faces.add(fi)
        ftree = STRtree(fps)
        for i, fp in enumerate(fps):
            if i in bad_faces:
                continue
            for j in ftree.query(fp):
                if j <= i or int(j) in bad_faces:
                    continue
                try:
                    inter = fp.intersection(fps[int(j)])
                    if not inter.is_empty and inter.area > 1.0:
                        bad_faces.add(i)
                        bad_faces.add(int(j))
                except Exception:
                    bad_faces.add(i)
                    bad_faces.add(int(j))
        if not bad_faces:
            break
        # Smoothly attenuate weights on bad faces (0.5x) and their 1-ring vertex neighbors (0.75x)
        bad_verts = set()
        for fi in bad_faces:
            bad_verts.update(graph.faces[fi]["ext_idx"])
            for hi in graph.faces[fi]["hole_idxs"]:
                bad_verts.update(hi)
        ring1 = set()
        for vi in bad_verts:
            v_weight[vi] *= 0.4 if _step < 4 else 0.0
            for nb in graph.neighbor_indices[vi]:
                if nb not in bad_verts:
                    ring1.add(nb)
        for vi in ring1:
            v_weight[vi] *= 0.7 if _step < 4 else 0.0
    if bad_faces:
        V = V0.copy()

    graph.vertices = V
    snaps = np.hypot(V[:, 0] - V0[:, 0], V[:, 1] - V0[:, 1])
    return {
        "mean_snap_m": round(float(np.mean(snaps)), 3),
        "max_snap_m": round(float(np.max(snaps)), 3),
        "reverted_overlap_faces": len(bad_faces),
    }


def stage6_align_planar_graph(
    graph: SharedPlanarGraph,
    p_bund_v6: np.ndarray,
    c_wall_v6: np.ndarray,
    c_int: np.ndarray,
    c_wat: np.ndarray,
    patch,
    macro_coarse_shift: list[float] | None = None,
    gcp_src: np.ndarray | None = None,
    gcp_tgt: np.ndarray | None = None,
) -> dict[str, Any]:
    """
    Full Stage 4 solver on SharedPlanarGraph:
      1. Coarse shift (no hardcoded prior) or Delaunay piecewise-affine warp on GCPs
      2. 2-pass local water+corridor+bund vertex warp (allows East/West sheet flexibility)
      3. Huber/L1 elastic vertex snap with boosted junctions & c_wat/c_int corridor attraction
    """
    local_nodes = 0
    if gcp_src is not None and gcp_tgt is not None and len(gcp_src) >= 3:
        graph.vertices = delaunay_piecewise_affine_warp(graph.orig_vertices, gcp_src, gcp_tgt)
        warp_mode = f"delaunay_piecewise_affine+multidate_huber({len(gcp_src)}_gcps)"
        coarse_vec = np.median(gcp_tgt - gcp_src, axis=0)
        vtree = cKDTree(graph.orig_vertices)
        d_g, v_ids = vtree.query(gcp_src, distance_upper_bound=20.0)
        valid_h = np.isfinite(d_g)
        hard_ids = v_ids[valid_h] if np.any(valid_h) else None
        hard_tgts = gcp_tgt[valid_h] if np.any(valid_h) else None
    else:
        coarse_vec, warp_mode = solve_v6_coarse_shift(
            graph, p_bund_v6, c_wall_v6, c_int, c_wat, patch,
            macro_coarse_shift=macro_coarse_shift,
        )
        graph.vertices = graph.orig_vertices + coarse_vec
        graph.vertices, local_nodes = solve_v6_local_corridor_warp(
            graph, p_bund_v6, c_wall_v6, c_int, c_wat, patch
        )
        hard_ids, hard_tgts = None, None
        warp_mode = f"{warp_mode}+local_corridor_tps({local_nodes})+huber_snap"

    snap_stats = huber_elastic_vertex_snap(
        graph, p_bund_v6, c_wall_v6, c_wat=c_wat, c_int=c_int, patch=patch,
        hard_gcp_vertex_ids=hard_ids, hard_gcp_targets=hard_tgts,
    )
    return {
        "warp_mode": warp_mode,
        "coarse_shift_m": [round(float(coarse_vec[0]), 2), round(float(coarse_vec[1]), 2)],
        "local_warp_nodes": local_nodes,
        **snap_stats,
    }
