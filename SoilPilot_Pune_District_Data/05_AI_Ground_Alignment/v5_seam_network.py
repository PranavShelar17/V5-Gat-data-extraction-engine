"""
SoilPilot V5 — Phase 4: Confidence-Based BFS Seam Constraints & Global Seam Reconciliation.

Implements three constraint tiers (HARD, SOFT, UNCERTAIN) with seam confidence,
provenance, mismatch/conflict detection, and post-BFS joint seam reconciliation
so shared village boundaries are never modified independently.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

TIER_HARD = "HARD"
TIER_SOFT = "SOFT"
TIER_UNCERTAIN = "UNCERTAIN"


@dataclass
class SeamConstraint:
    """Confidence-tiered constraint from a neighboring village."""

    neighbor_code: str
    neighbor_en: str
    tier: str  # HARD | SOFT | UNCERTAIN
    seam_confidence: float
    seam_provenance: str
    max_permitted_disp_m: float
    anchor_raw_utm: np.ndarray | None
    anchor_target_utm: np.ndarray | None
    locked_geoms: list[Polygon]
    conflict_detected: bool = False
    mismatch_m: float = 0.0


def classify_neighbor_tier(nb_audit: dict[str, Any]) -> tuple[str, float, float]:
    """
    Determines (tier, seam_confidence, max_permitted_disp_m) from a neighbor's audit.
    - HARD: Gold benchmark or independently VERIFIED village.
    - SOFT: VISUALLY_ALIGNED with valid geometry and positive/non-negative gain.
    - UNCERTAIN: NEEDS_REVIEW, UNRESOLVED, or invalid geometry (never used as anchor).
    """
    method = str(nb_audit.get("method") or "")
    v_status = str(nb_audit.get("validation_status") or "")
    all_valid = bool(nb_audit.get("all_valid", True))
    gain = float(nb_audit.get("edge_gain_pct") or 0.0)

    if method == "USER_MANUAL_KMZ_BENCHMARK" or v_status == "VERIFIED":
        return TIER_HARD, 1.0, 2.0

    if not all_valid or v_status in ("UNRESOLVED", "NEEDS_REVIEW"):
        return TIER_UNCERTAIN, 0.15, 0.0

    if method in ("AI_V4_STRAIGHT_SEAM_TPS", "AI_V5_CONSTRAINED") and gain >= 0.0:
        conf = float(np.clip(0.55 + 0.015 * min(gain, 25.0), 0.55, 0.90))
        return TIER_SOFT, round(conf, 3), 25.0

    return TIER_UNCERTAIN, 0.25, 0.0


def filter_and_score_anchors(
    anc_raw: np.ndarray | None,
    anc_tgt: np.ndarray | None,
    tier: str,
    max_jump_m: float = 160.0,
) -> tuple[np.ndarray | None, np.ndarray | None, bool, float]:
    """
    Filters outlier anchor pairs and detects neighbor mismatch/conflicts.
    UNCERTAIN tier anchors are discarded so bad boundaries cannot propagate.
    """
    if tier == TIER_UNCERTAIN or anc_raw is None or anc_tgt is None or len(anc_raw) == 0:
        return None, None, False, 0.0

    disp = anc_tgt - anc_raw
    norms = np.hypot(disp[:, 0], disp[:, 1])
    keep = norms <= max_jump_m
    if not np.any(keep):
        return None, None, True, float(np.median(norms))

    raw_k = anc_raw[keep]
    tgt_k = anc_tgt[keep]
    disp_k = disp[keep]
    med_disp = np.median(disp_k, axis=0)
    dev = np.hypot(disp_k[:, 0] - med_disp[0], disp_k[:, 1] - med_disp[1])
    med_dev = float(np.median(dev))
    # Conflict if internal anchor spread is > 35 m
    conflict = med_dev > 35.0
    if conflict and tier == TIER_SOFT:
        return None, None, True, round(med_dev, 3)

    inliers = dev <= max(25.0, 3.0 * med_dev)
    if not np.any(inliers):
        return None, None, True, round(med_dev, 3)

    return raw_k[inliers], tgt_k[inliers], conflict, round(med_dev, 3)


def measure_seam_mismatch(
    polys_a: list[Polygon],
    polys_b: list[Polygon],
    buffer_m: float = 15.0,
) -> dict[str, float]:
    """
    Measures overlap area, gap/mismatch distance, and shared boundary length between
    two adjacent village polygon sets.
    """
    va = [p for p in polys_a if p is not None and p.is_valid and not p.is_empty]
    vb = [p for p in polys_b if p is not None and p.is_valid and not p.is_empty]
    if not va or not vb:
        return {"overlap_ha": 0.0, "seam_mismatch_m": 0.0, "shared_len_m": 0.0}

    ua = unary_union(va)
    ub = unary_union(vb)
    if not ua.is_valid:
        ua = make_valid(ua)
    if not ub.is_valid:
        ub = make_valid(ub)

    inter = ua.intersection(ub)
    overlap_m2 = float(inter.area) if not inter.is_empty else 0.0

    ba = ua.boundary
    bb = ub.boundary
    near_a = ba.intersection(bb.buffer(buffer_m))
    near_b = bb.intersection(ba.buffer(buffer_m))
    shared_len = 0.5 * (float(near_a.length) + float(near_b.length))
    # Measure seam mismatch on the actual overlapping/adjacent corridor (exclude perpendicular stubs)
    tight_a = ba.intersection(bb.buffer(0.5))
    if not tight_a.is_empty and tight_a.length > 0:
        mismatch_m = float(tight_a.distance(bb))
    elif not near_a.is_empty and not near_b.is_empty:
        mismatch_m = float(near_a.distance(near_b))
    else:
        mismatch_m = 0.0

    return {
        "overlap_ha": round(overlap_m2 / 10000.0, 4),
        "seam_mismatch_m": round(mismatch_m, 3),
        "shared_len_m": round(shared_len, 1),
    }


def reconcile_seam_pair(
    polys_a: list[list[np.ndarray]],
    polys_b: list[list[np.ndarray]],
    tier_a: str,
    tier_b: str,
    conf_a: float,
    conf_b: float,
    snap_tol_m: float = 4.0,
) -> tuple[list[list[np.ndarray]], list[list[np.ndarray]], dict[str, Any]]:
    """
    Jointly reconciles shared border vertices between two adjacent villages A and B:
    - If one side is HARD (e.g. Malegaon_Khurd), the SOFT side's border vertices snap to HARD.
    - If both are SOFT, shared border vertices snap to the confidence-weighted midpoint
      so both villages share exact identical seam coordinates.
    - Never modifies UNCERTAIN-only conflicts silently; flags them for review.
    """
    from scipy.spatial import cKDTree

    pts_a = np.vstack([r[:-1] for rings in polys_a for r in rings]) if polys_a else np.empty((0, 2))
    pts_b = np.vstack([r[:-1] for rings in polys_b for r in rings]) if polys_b else np.empty((0, 2))
    if len(pts_a) == 0 or len(pts_b) == 0:
        return polys_a, polys_b, {"reconciled_vertices": 0, "status": "EMPTY"}

    if tier_a == TIER_UNCERTAIN and tier_b == TIER_UNCERTAIN:
        return polys_a, polys_b, {"reconciled_vertices": 0, "status": "CONFLICT_BOTH_UNCERTAIN"}

    tree_b = cKDTree(pts_b)
    dists, idxs = tree_b.query(pts_a, distance_upper_bound=snap_tol_m)
    matched = np.isfinite(dists)
    n_match = int(np.sum(matched))
    if n_match == 0:
        return polys_a, polys_b, {"reconciled_vertices": 0, "status": "NO_SHARED_VERTICES"}

    if tier_a == TIER_HARD and tier_b != TIER_HARD:
        w_a, w_b = 1.0, 0.0
    elif tier_b == TIER_HARD and tier_a != TIER_HARD:
        w_a, w_b = 0.0, 1.0
    else:
        tot = max(conf_a + conf_b, 1e-6)
        w_a, w_b = conf_a / tot, conf_b / tot

    new_a = pts_a.copy()
    new_b = pts_b.copy()
    for ia in np.flatnonzero(matched):
        ib = int(idxs[ia])
        mid = w_a * pts_a[ia] + w_b * pts_b[ib]
        new_a[ia] = mid
        new_b[ib] = mid

    def _rebuild(orig_polys, flat_pts):
        out = []
        off = 0
        for rings in orig_polys:
            new_rings = []
            for r in rings:
                m = len(r) - 1
                seg = flat_pts[off : off + m]
                off += m
                closed = np.vstack([seg, seg[0:1]])
                new_rings.append(closed)
            out.append(new_rings)
        return out

    return _rebuild(polys_a, new_a), _rebuild(polys_b, new_b), {
        "reconciled_vertices": n_match,
        "w_a": round(w_a, 3),
        "w_b": round(w_b, 3),
        "status": "RECONCILED",
    }
