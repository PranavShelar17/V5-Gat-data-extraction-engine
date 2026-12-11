"""
SoilPilot V5 — Phase 5: Constrained Ground Alignment Engine & Distortion Protection.

Compares Global Translation, Similarity, Affine, Piecewise Affine, and Regularized TPS
using held-out validation points and a constrained multi-term objective:
  E = lam1*E_reference + lam2*E_bund + lam3*E_seam + lam4*E_shape + lam5*E_distortion
Enforces Jacobian determinant, foldover, area-change, and max-displacement guards,
rejecting unsafe transformations automatically.
"""

from __future__ import annotations

from typing import Callable

import numpy as np
from shapely.geometry import Polygon

from alignment_core import (
    eval_score,
    sample_utm_boundaries,
    stage4a_v4_corridor_tps,
    utm_to_px_affine_approx,
)
from v5_validation import ControlPoint, _has_foldover


def fit_translation(src: np.ndarray, tgt: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    shift = np.median(tgt - src, axis=0)
    return lambda xy: xy + shift


def fit_similarity(src: np.ndarray, tgt: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    if len(src) < 2:
        return fit_translation(src, tgt)
    sc = src.mean(axis=0)
    tc = tgt.mean(axis=0)
    s0, t0 = src - sc, tgt - tc
    denom = float(np.sum(s0 ** 2))
    if denom < 1e-6:
        return fit_translation(src, tgt)
    H = s0.T @ t0
    U, _, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1
        R = Vt.T @ U.T
    scale = float(np.trace(R.T @ H) / denom)
    scale = float(np.clip(scale, 0.85, 1.15))
    return lambda xy: (xy - sc) @ (scale * R.T) + tc


def fit_affine(src: np.ndarray, tgt: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    if len(src) < 3:
        return fit_similarity(src, tgt)
    A = np.column_stack([src, np.ones(len(src))])
    coef, _, _, _ = np.linalg.lstsq(A, tgt, rcond=None)
    M = coef[:2, :]
    det = float(np.linalg.det(M))
    if det <= 0.5 or det >= 2.0:
        return fit_similarity(src, tgt)
    return lambda xy: np.column_stack([xy, np.ones(len(xy))]) @ coef


def fit_piecewise_affine(src: np.ndarray, tgt: np.ndarray, k_nbrs: int = 6) -> Callable[[np.ndarray], np.ndarray]:
    if len(src) < 6:
        return fit_affine(src, tgt)
    from scipy.spatial import cKDTree

    tree = cKDTree(src)
    k = min(k_nbrs, len(src))

    def _apply(xy: np.ndarray) -> np.ndarray:
        dists, idxs = tree.query(xy, k=k)
        if k == 1:
            dists = dists[:, None]
            idxs = idxs[:, None]
        w = 1.0 / (dists + 5.0)
        w /= w.sum(axis=1, keepdims=True)
        disp = tgt[idxs] - src[idxs]
        return xy + np.sum(disp * w[:, :, None], axis=1)

    return _apply


def check_distortion_guards(
    orig_polys: list[list[np.ndarray]],
    cand_polys: list[list[np.ndarray]],
    max_disp_m: float = 250.0,
    max_area_chg_pct: float = 12.0,
    min_edge_m: float = 0.25,
) -> dict:
    """
    Verifies geometric safety: max displacement, foldover/inversion, area-change bounds,
    local Jacobian stretch ratio (via vertex-to-vertex edge ratio), and min edge length.
    """
    foldovers = 0
    orig_area = 0.0
    cand_area = 0.0
    max_d = 0.0
    min_jac = 1.0
    max_jac = 1.0
    short_edges = 0

    for o_rings, c_rings in zip(orig_polys, cand_polys):
        if not o_rings or not c_rings or len(o_rings[0]) < 4 or len(c_rings[0]) < 4:
            foldovers += 1
            continue
        if _has_foldover(o_rings, c_rings):
            foldovers += 1

        op = Polygon(o_rings[0], o_rings[1:] if len(o_rings) > 1 else None)
        cp = Polygon(c_rings[0], c_rings[1:] if len(c_rings) > 1 else None)
        if not cp.is_valid or cp.is_empty:
            foldovers += 1
        orig_area += float(op.area)
        cand_area += float(cp.area)

        if op.area > 50.0 and cp.area > 50.0:
            loc_s = float(np.sqrt(cp.area / op.area))
            min_jac = min(min_jac, loc_s)
            max_jac = max(max_jac, loc_s)

        o_pts = o_rings[0][:-1]
        c_pts = c_rings[0][:-1]
        if len(o_pts) == len(c_pts):
            d = np.hypot(c_pts[:, 0] - o_pts[:, 0], c_pts[:, 1] - o_pts[:, 1])
            if len(d):
                max_d = max(max_d, float(d.max()))
        else:
            oc, cc = o_pts.mean(axis=0), c_pts.mean(axis=0)
            max_d = max(max_d, float(np.hypot(cc[0] - oc[0], cc[1] - oc[1])))
        ce = np.hypot(np.diff(c_rings[0][:, 0]), np.diff(c_rings[0][:, 1]))
        if len(ce) and float(ce.min()) < min_edge_m:
            short_edges += 1

    area_chg_pct = ((cand_area - orig_area) / orig_area * 100.0) if orig_area > 0 else 0.0
    safe = (
        foldovers == 0
        and max_d <= max_disp_m
        and abs(area_chg_pct) <= max_area_chg_pct
        and min_jac >= 0.25
        and max_jac <= 4.0
    )
    return {
        "safe": safe,
        "foldovers": foldovers,
        "max_disp_m": round(max_d, 2),
        "area_change_pct": round(area_chg_pct, 3),
        "min_local_scale": round(min_jac, 3),
        "max_local_scale": round(max_jac, 3),
        "short_edge_polys": short_edges,
    }


def _apply_fn(utm_polys: list[list[np.ndarray]], fn: Callable[[np.ndarray], np.ndarray]) -> list[list[np.ndarray]]:
    return [[fn(r) for r in rings] for rings in utm_polys]


def _objective_energy(
    orig_polys: list[list[np.ndarray]],
    cand_polys: list[list[np.ndarray]],
    val_points: list[ControlPoint],
    fit_fn: Callable[[np.ndarray], np.ndarray] | None,
    bund_field: np.ndarray | None,
    ax: np.ndarray | None,
    ay: np.ndarray | None,
    seam_anchors_raw: np.ndarray | None,
    seam_anchors_tgt: np.ndarray | None,
    guard: dict,
    weights: tuple[float, float, float, float, float] = (2.0, 1.5, 1.2, 0.4, 0.8),
) -> float:
    """
    Computes constrained objective:
      E = lam1*E_ref + lam2*E_bund + lam3*E_seam + lam4*E_shape + lam5*E_dist
    Lower is better.
    """
    l1, l2, l3, l4, l5 = weights
    e_ref = 0.0
    if val_points and fit_fn is not None:
        src = np.array([p.orig_xy for p in val_points], dtype=np.float64)
        tgt = np.array([p.target_xy for p in val_points], dtype=np.float64)
        pred = fit_fn(src)
        e_ref = float(np.mean(np.hypot(pred[:, 0] - tgt[:, 0], pred[:, 1] - tgt[:, 1])))

    e_bund = 0.0
    if bund_field is not None and ax is not None and ay is not None:
        ex, ny = sample_utm_boundaries(cand_polys, spacing_m=15.0)
        sc = eval_score(bund_field, ex, ny, ax, ay)
        e_bund = max(0.0, 1.0 - sc) * 10.0

    e_seam = 0.0
    if seam_anchors_raw is not None and seam_anchors_tgt is not None and len(seam_anchors_raw) > 0 and fit_fn is not None:
        pred_s = fit_fn(seam_anchors_raw)
        e_seam = float(np.mean(np.hypot(pred_s[:, 0] - seam_anchors_tgt[:, 0], pred_s[:, 1] - seam_anchors_tgt[:, 1])))

    e_shape = abs(guard["area_change_pct"])
    e_dist = max(0.0, guard["max_local_scale"] - 1.0) * 10.0 + max(0.0, 1.0 - guard["min_local_scale"]) * 10.0
    if not guard["safe"]:
        e_dist += 1e4

    return round(l1 * e_ref + l2 * e_bund + l3 * e_seam + l4 * e_shape + l5 * e_dist, 4)


def stage5_constrained_ground_alignment(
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
) -> dict:
    """
    Evaluates candidate transformations (Global Translation, Similarity, Affine,
    Piecewise Affine, and V4 Regularized TPS) under distortion guards and returns
    the best validated geometry + transformation metadata.
    """
    fit_pts = fit_pts_eff = fit_points or []
    val_pts = val_points or []

    # Always run V4 Corridor+Water TPS as the primary image-guided candidate
    tps_polys, n_tps, g_dx, g_dy = stage4a_v4_corridor_tps(
        records, utm_polys, p_bund, c_wall, c_int, c_wat, patch,
        anchor_raw_utm=anchor_raw_utm, anchor_aligned_utm=anchor_aligned_utm,
    )

    ax, ay = utm_to_px_affine_approx(patch)
    s_field = np.maximum(p_bund, 0.95 * c_wall).astype(np.float32)

    candidates: list[tuple[str, list[list[np.ndarray]], Callable[[np.ndarray], np.ndarray] | None]] = []

    # 1. Global translation (from V4 global shift or fit_points)
    g_shift = np.array([g_dx, g_dy], dtype=np.float64)
    trans_fn = (
        fit_translation(
            np.array([p.orig_xy for p in fit_pts_eff]),
            np.array([p.target_xy for p in fit_pts_eff]),
        )
        if len(fit_pts_eff) >= 1
        else (lambda xy, s=g_shift: xy + s)
    )
    candidates.append(("global_translation", _apply_fn(utm_polys, trans_fn), trans_fn))

    # 2-4. Similarity, Affine, Piecewise Affine when fit_points or anchor constraints exist
    if len(fit_pts_eff) >= 2:
        src = np.array([p.orig_xy for p in fit_pts_eff], dtype=np.float64)
        tgt = np.array([p.target_xy for p in fit_pts_eff], dtype=np.float64)
        sim_fn = fit_similarity(src, tgt)
        candidates.append(("similarity", _apply_fn(utm_polys, sim_fn), sim_fn))
        if len(fit_pts_eff) >= 3:
            aff_fn = fit_affine(src, tgt)
            candidates.append(("affine", _apply_fn(utm_polys, aff_fn), aff_fn))
        if len(fit_pts_eff) >= 6:
            pwa_fn = fit_piecewise_affine(src, tgt)
            candidates.append(("piecewise_affine", _apply_fn(utm_polys, pwa_fn), pwa_fn))

    # 5. Regularized TPS (V4)
    candidates.append(("regularized_tps", tps_polys, None))

    best_name = "global_translation"
    best_polys = candidates[0][1]
    best_fn = candidates[0][2]
    best_energy = float("inf")
    best_guard = check_distortion_guards(utm_polys, best_polys)
    comparisons = []

    for name, c_polys, c_fn in candidates:
        guard = check_distortion_guards(utm_polys, c_polys)
        energy = _objective_energy(
            utm_polys, c_polys, val_pts, c_fn, s_field, ax, ay,
            anchor_raw_utm, anchor_aligned_utm, guard,
        )
        comparisons.append({"method": name, "energy": energy, **guard})
        if energy < best_energy:
            best_energy = energy
            best_name = name
            best_polys = c_polys
            best_fn = c_fn
            best_guard = guard

    return {
        "aligned_utm_polys": best_polys,
        "selected_method": best_name,
        "transform_fn": best_fn,
        "tps_nodes": n_tps,
        "global_shift_m": [round(g_dx, 2), round(g_dy, 2)],
        "distortion_guard": best_guard,
        "candidate_comparisons": comparisons,
    }
