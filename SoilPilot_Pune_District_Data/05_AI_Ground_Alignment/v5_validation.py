"""
SoilPilot V5 — Phase 3: Independent Accuracy Validation & Quality Status Engine.

Separates fitting, validation, and audit control points; computes per-Gat and
village-level geometric, topological, and independent positional accuracy metrics;
and assigns honest validation statuses (VERIFIED, VISUALLY_ALIGNED, NEEDS_REVIEW, UNRESOLVED).
Never marks a Gat or village VERIFIED based on neural confidence alone.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Callable, Iterable

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

STATUS_VERIFIED = "VERIFIED"
STATUS_VISUALLY_ALIGNED = "VISUALLY_ALIGNED"
STATUS_NEEDS_REVIEW = "NEEDS_REVIEW"
STATUS_UNRESOLVED = "UNRESOLVED"


@dataclass
class ControlPoint:
    """Georeferenced control or validation point in UTM (EPSG:32643)."""

    cp_id: str
    orig_xy: tuple[float, float]
    target_xy: tuple[float, float]
    crs: str = "EPSG:32643"
    source: str = "unknown"
    uncertainty_m: float = 1.0
    confidence: float = 0.5
    split: str = "fit"  # "fit" | "validate" | "audit"


def split_control_points(
    points: list[ControlPoint],
    fit_ratio: float = 0.6,
    val_ratio: float = 0.2,
) -> tuple[list[ControlPoint], list[ControlPoint], list[ControlPoint]]:
    """
    Deterministically partitions control points into (fit, validate, audit) splits
    using a hash of cp_id so fitting points never leak into validation/audit.
    """
    fit_pts, val_pts, aud_pts = [], [], []
    for cp in points:
        h = int(hashlib.md5(cp.cp_id.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
        if h < fit_ratio:
            cp.split = "fit"
            fit_pts.append(cp)
        elif h < fit_ratio + val_ratio:
            cp.split = "validate"
            val_pts.append(cp)
        else:
            cp.split = "audit"
            aud_pts.append(cp)
    return fit_pts, val_pts, aud_pts


def _signed_area(ring: np.ndarray) -> float:
    if len(ring) < 4:
        return 0.0
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]))


def _has_foldover(orig_rings: list[np.ndarray], corr_rings: list[np.ndarray]) -> bool:
    """Detects self-intersection foldover or degenerate collapse in corrected rings."""
    if not orig_rings or not corr_rings:
        return True
    if len(orig_rings[0]) < 4 or len(corr_rings[0]) < 4:
        return True
    ca = abs(_signed_area(corr_rings[0]))
    if ca < 1.0:
        return True
    cp = Polygon(corr_rings[0], corr_rings[1:] if len(corr_rings) > 1 else None)
    if not cp.is_valid:
        return True
    return False


def _mean_vertex_displacement(orig_rings: list[np.ndarray], corr_rings: list[np.ndarray]) -> float:
    if not orig_rings or not corr_rings or len(orig_rings[0]) < 4 or len(corr_rings[0]) < 4:
        return 0.0
    o = orig_rings[0][:-1]
    c = corr_rings[0][:-1]
    if len(o) == len(c):
        return float(np.mean(np.hypot(c[:, 0] - o[:, 0], c[:, 1] - o[:, 1])))
    # Fallback to centroid shift when vertex counts differ (e.g. densified or repaired rings)
    oc = o.mean(axis=0)
    cc = c.mean(axis=0)
    return float(np.hypot(cc[0] - oc[0], cc[1] - oc[1]))


def _count_overlaps(polys: list[Polygon], min_overlap_sqm: float = 1.0) -> int:
    valid = [(i, p) for i, p in enumerate(polys) if p is not None and p.is_valid and not p.is_empty]
    if len(valid) < 2:
        return 0
    geoms = [p for _, p in valid]
    tree = STRtree(geoms)
    overlaps = 0
    for idx_a, poly_a in enumerate(geoms):
        for idx_b in tree.query(poly_a):
            if idx_b <= idx_a:
                continue
            inter = poly_a.intersection(geoms[idx_b])
            if not inter.is_empty and inter.area > min_overlap_sqm:
                overlaps += 1
    return overlaps


def _count_interior_gaps(polys: list[Polygon], min_gap_sqm: float = 2.0, max_gap_sqm: float = 5000.0) -> int:
    """Counts enclosed sliver holes inside the village union that indicate inter-parcel gaps."""
    valid = [p for p in polys if p is not None and p.is_valid and not p.is_empty]
    if not valid:
        return 0
    u = unary_union(valid)
    geoms = list(u.geoms) if hasattr(u, "geoms") else [u]
    gaps = 0
    for g in geoms:
        if g.geom_type != "Polygon":
            continue
        for interior in g.interiors:
            area = Polygon(interior).area
            if min_gap_sqm <= area <= max_gap_sqm:
                gaps += 1
    return gaps


def _point_errors(
    points: Iterable[ControlPoint],
    transform_fn: Callable[[np.ndarray], np.ndarray] | None,
) -> list[float]:
    pts = list(points)
    if not pts or transform_fn is None:
        return []
    orig = np.array([p.orig_xy for p in pts], dtype=np.float64)
    tgt = np.array([p.target_xy for p in pts], dtype=np.float64)
    pred = transform_fn(orig)
    errs = np.hypot(pred[:, 0] - tgt[:, 0], pred[:, 1] - tgt[:, 1])
    return [float(e) for e in errs]


def validate_ground_alignment(
    orig_utm_polys: list[list[np.ndarray]],
    corr_utm_polys: list[list[np.ndarray]],
    records: list[dict],
    validation_points: list[ControlPoint] | None = None,
    audit_points: list[ControlPoint] | None = None,
    transform_fn: Callable[[np.ndarray], np.ndarray] | None = None,
    edge_match_raw: float | None = None,
    edge_match_final: float | None = None,
    seam_mismatch_m: float | None = None,
    max_verified_p95_m: float = 5.0,
    max_area_change_pct: float = 15.0,
) -> dict:
    """
    Performs independent geometric, topological, and positional validation at both
    the village level and per-Gat level.
    """
    val_pts = validation_points or []
    aud_pts = audit_points or []
    eval_pts = aud_pts if aud_pts else val_pts
    pt_errors = _point_errors(eval_pts, transform_fn)

    corr_shapely: list[Polygon | None] = []
    orig_shapely: list[Polygon | None] = []
    gat_reports: list[dict] = []

    invalid_count = 0
    foldover_count = 0
    total_orig_area = 0.0
    total_corr_area = 0.0
    disps = []
    hausdorffs = []

    # Spatial index for assigning independent points to individual Gats
    eval_xy = np.array([p.orig_xy for p in eval_pts], dtype=np.float64) if eval_pts else np.empty((0, 2))

    for idx, (rec, o_rings, c_rings) in enumerate(zip(records, orig_utm_polys, corr_utm_polys)):
        op = Polygon(o_rings[0], o_rings[1:] if len(o_rings) > 1 else None) if o_rings and len(o_rings[0]) >= 4 else None
        cp = Polygon(c_rings[0], c_rings[1:] if len(c_rings) > 1 else None) if c_rings and len(c_rings[0]) >= 4 else None
        orig_shapely.append(op)
        corr_shapely.append(cp)

        o_area = float(op.area) if op is not None else 0.0
        c_area = float(cp.area) if cp is not None else 0.0
        total_orig_area += o_area
        total_corr_area += c_area

        is_valid = bool(cp is not None and cp.is_valid and not cp.is_empty and c_area >= 1.0)
        if not is_valid:
            invalid_count += 1

        foldover = _has_foldover(o_rings, c_rings)
        if foldover:
            foldover_count += 1

        disp_m = _mean_vertex_displacement(o_rings, c_rings)
        disps.append(disp_m)

        area_chg_pct = ((c_area - o_area) / o_area * 100.0) if o_area > 0 else 0.0
        haus_m = float(op.hausdorff_distance(cp)) if (op is not None and cp is not None and is_valid) else None
        if haus_m is not None:
            hausdorffs.append(haus_m)

        # Match independent points falling inside or near this Gat's original bbox
        gat_errs = []
        if len(eval_xy) > 0 and op is not None and pt_errors:
            bx0, by0, bx1, by1 = op.bounds
            in_box = (
                (eval_xy[:, 0] >= bx0 - 5.0)
                & (eval_xy[:, 0] <= bx1 + 5.0)
                & (eval_xy[:, 1] >= by0 - 5.0)
                & (eval_xy[:, 1] <= by1 + 5.0)
            )
            for j in np.flatnonzero(in_box):
                gat_errs.append(pt_errors[int(j)])

        gat_status = _classify_status(
            is_valid=is_valid,
            foldover_count=1 if foldover else 0,
            area_change_pct=area_chg_pct,
            indep_errors=gat_errs,
            min_indep_count=1,
            edge_match_final=edge_match_final,
            edge_match_raw=edge_match_raw,
            seam_mismatch_m=seam_mismatch_m,
            max_verified_p95_m=max_verified_p95_m,
            max_area_change_pct=max_area_change_pct,
        )

        gat_reports.append({
            "gat_no": rec.get("gat_no", ""),
            "kind": rec.get("kind", "SQLITE_GAT"),
            "geometry_source": rec.get("geometry_source", rec.get("kind", "SQLITE_GAT")),
            "orig_area_sqm": round(o_area, 2),
            "corr_area_sqm": round(c_area, 2),
            "area_change_pct": round(area_chg_pct, 3),
            "mean_displacement_m": round(disp_m, 3),
            "hausdorff_m": round(haus_m, 3) if haus_m is not None else None,
            "independent_validation_count": len(gat_errs),
            "p95_error_m": round(float(np.percentile(gat_errs, 95)), 3) if gat_errs else None,
            "is_valid": is_valid,
            "foldover": foldover,
            "validation_status": gat_status,
        })

    overlap_count = _count_overlaps([p for p in corr_shapely if p is not None])
    gap_count = _count_interior_gaps([p for p in corr_shapely if p is not None])
    village_area_chg = ((total_corr_area - total_orig_area) / total_orig_area * 100.0) if total_orig_area > 0 else 0.0

    village_status = _classify_status(
        is_valid=(invalid_count == 0),
        foldover_count=foldover_count,
        area_change_pct=village_area_chg,
        indep_errors=pt_errors,
        min_indep_count=3,
        edge_match_final=edge_match_final,
        edge_match_raw=edge_match_raw,
        seam_mismatch_m=seam_mismatch_m,
        max_verified_p95_m=max_verified_p95_m,
        max_area_change_pct=max_area_change_pct,
    )

    return {
        "mean_error_m": round(float(np.mean(pt_errors)), 3) if pt_errors else None,
        "median_error_m": round(float(np.median(pt_errors)), 3) if pt_errors else None,
        "p95_error_m": round(float(np.percentile(pt_errors, 95)), 3) if pt_errors else None,
        "max_error_m": round(float(np.max(pt_errors)), 3) if pt_errors else None,
        "independent_checkpoint_error_m": round(float(np.median(pt_errors)), 3) if pt_errors else None,
        "independent_validation_count": len(pt_errors),
        "mean_displacement_m": round(float(np.mean(disps)), 3) if disps else 0.0,
        "boundary_hausdorff_m": round(float(np.mean(hausdorffs)), 3) if hausdorffs else None,
        "seam_mismatch_m": round(float(seam_mismatch_m), 3) if seam_mismatch_m is not None else None,
        "area_change_pct": round(village_area_chg, 3),
        "invalid_polygon_count": invalid_count,
        "overlap_count": overlap_count,
        "gap_count": gap_count,
        "foldover_count": foldover_count,
        "validation_status": village_status,
        "manual_review_required": village_status in (STATUS_NEEDS_REVIEW, STATUS_UNRESOLVED),
        "gat_reports": gat_reports,
    }


def _classify_status(
    is_valid: bool,
    foldover_count: int,
    area_change_pct: float,
    indep_errors: list[float],
    min_indep_count: int,
    edge_match_final: float | None,
    edge_match_raw: float | None,
    seam_mismatch_m: float | None,
    max_verified_p95_m: float,
    max_area_change_pct: float,
) -> str:
    if not is_valid or foldover_count > 0:
        return STATUS_UNRESOLVED
    if abs(area_change_pct) > max_area_change_pct:
        return STATUS_NEEDS_REVIEW
    if seam_mismatch_m is not None and seam_mismatch_m > 10.0:
        return STATUS_NEEDS_REVIEW

    if len(indep_errors) >= min_indep_count:
        p95 = float(np.percentile(indep_errors, 95))
        if p95 <= max_verified_p95_m:
            return STATUS_VERIFIED
        return STATUS_NEEDS_REVIEW

    # No sufficient independent ground truth: never mark VERIFIED
    if edge_match_final is not None and edge_match_raw is not None:
        if edge_match_final >= edge_match_raw and edge_match_final >= 0.20:
            return STATUS_VISUALLY_ALIGNED
        return STATUS_NEEDS_REVIEW
    return STATUS_VISUALLY_ALIGNED
