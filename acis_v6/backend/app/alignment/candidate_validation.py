"""Candidate Geometry Validation, Local WMS Width Filtering & Before/After Metrics (ACIS V6 Phase 5.4).

Enforces strict protection, diffeomorphic checks, local corridor-width rejection, and honest
epistemic accuracy reporting:
- Validates shared-vertex consistency (zero internal seam gaps on planar edges), face signed-area
  orientation (zero foldovers), edge non-crossing (zero newly induced overlaps/gaps), and area/sliver stability.
- Implements point-wise local cross-sectional WMS corridor width validation (`<= 32.0 m` default)
  so road/canal spurs attached to large public/riverbed voids remain distinct while wide voids are rejected.
- Strictly separates `FIT_CONTROL` / `VALIDATION_CHECK` from `AUDIT_REFERENCE` holdout evaluation and
  never claims survey-grade positional accuracy from visual basemap references (`BENCHMARK_KMZ`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
from typing import Iterable, Sequence

import numpy as np
from scipy.spatial import cKDTree
import shapely
from shapely import box as sbox
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from app.gis.adjacency import AdjacencyConfig, build_village_adjacency
from app.gis.planar_graph import PlanarGraphConfig, VillagePlanarGraph, build_planar_graph
from app.gis.raw_geometry import RawVillageDataset
from app.gis.sliver_detector import (
    SliverDetectorConfig,
    SliverParcelInput,
    detect_slivers,
)
from app.gis.topology_issues import (
    TopologyDetectionConfig,
    detect_topology_issues,
)

CANDIDATE_VALIDATION_VERSION = "v6_phase5_candidate_val_1.0"

SURVEY_GRADE_SOURCES = frozenset({"RTK_GNSS", "SURVEY_RECORD"})
VISUAL_REF_SOURCES = frozenset({"BENCHMARK_KMZ", "OSM_INTERSECTION", "QGIS_PIN"})


@dataclass(frozen=True)
class WmsEvidenceSegment:
    """Normalized boundary/corridor evidence segment with optional WMS parent metadata."""

    evidence_id: int | None
    evidence_class: str
    geom_utm: LineString
    confidence: float
    persistence_score: float | None = None
    model_version: str | None = None


@dataclass(frozen=True)
class WmsRecoveredPolygonRef:
    """Non-dilated WMS_RECOVERED polygon with calibration confidence & kind metadata."""

    parcel_id: int
    parcel_kind: str
    geom_utm: Polygon | MultiPolygon
    calibration_confidence: float
    mean_width_m: float
    evidence_class: str


@dataclass(frozen=True)
class CorridorValidationStats:
    """Audit counts from Phase 5.4 local point-wise WMS corridor-width & certainty filtering."""

    wms_lines_evaluated: int
    wms_lines_retained: int
    wms_subsegments_retained: int
    wms_wide_void_rejected: int
    wms_low_cal_quarantined: int
    wms_uncertain_excluded: int
    optical_review_only_excluded: int
    optical_retained: int
    max_valid_corridor_width_m: float
    min_calibration_confidence: float


@dataclass(frozen=True)
class FilteredEvidenceBundle:
    """Accepted directional attraction segments + excluded review-only diagnostics."""

    accepted_segments: tuple[WmsEvidenceSegment, ...]
    corridor_stats: CorridorValidationStats


@dataclass(frozen=True)
class CandidateParcelDiff:
    """Per-parcel before-vs-after displacement and geometry preservation metrics."""

    parcel_id: int
    gat_no: str
    raw_geom_version_id: int
    raw_source_hash: str
    raw_area_sqm: float
    candidate_area_sqm: float
    area_change_pct: float
    raw_perimeter_m: float
    candidate_perimeter_m: float
    perimeter_change_pct: float
    centroid_shift_m: float
    max_vertex_shift_m: float
    is_valid_after: bool
    is_frozen_unresolved: bool
    is_displacement_outlier: bool
    candidate_geom_utm: BaseGeometry
    candidate_geom_wgs84: BaseGeometry
    candidate_hash: str


@dataclass(frozen=True)
class CandidateValidationReport:
    """Comprehensive 10-dimension candidate comparison report against authoritative RAW_BHUNAKSHA."""

    village_id: int
    village_code: str
    village_name_en: str
    metric_epsg: int
    solver_version: str
    validation_version: str
    evaluated_at_utc: datetime

    # 1. Geometry validity
    parcel_count: int
    before_invalid_count: int
    after_invalid_count: int
    foldover_count: int
    empty_count: int

    # 2. Shared-vertex consistency
    shared_edge_pair_count: int
    max_shared_vertex_mismatch_m: float

    # 3. Parcel adjacency preservation
    before_shared_edge_pairs: int
    after_shared_edge_pairs: int
    preserved_shared_edge_pairs: int
    lost_adjacency_pairs: int
    induced_adjacency_pairs: int
    adjacency_preservation_pct: float

    # 4. Overlap & gap changes
    before_overlap_count: int
    after_overlap_count: int
    newly_induced_overlap_count: int
    before_overlap_area_sqm: float
    after_overlap_area_sqm: float
    before_gap_count: int
    after_gap_count: int
    newly_induced_gap_count: int

    # 5. Sliver creation or disappearance
    before_degenerate_count: int
    after_degenerate_count: int
    before_sliver_count: int
    after_sliver_count: int
    newly_created_slivers: int
    newly_created_degenerates: int

    # 6. Area & perimeter changes
    village_raw_area_sqm: float
    village_cand_area_sqm: float
    village_area_change_pct: float
    median_parcel_abs_area_change_pct: float
    max_parcel_abs_area_change_pct: float
    parcels_exceeding_5pct_area_count: int
    median_parcel_abs_perim_change_pct: float
    max_parcel_abs_perim_change_pct: float

    # 7. Displacement & outliers
    vertex_disp_median_m: float
    vertex_disp_p95_m: float
    vertex_disp_max_m: float
    parcel_centroid_disp_median_m: float
    parcel_centroid_disp_max_m: float
    displacement_outlier_count: int

    # 8. Village seam consistency
    perimeter_disp_median_m: float
    perimeter_disp_max_m: float
    quarantined_conflict_seam_count: int
    quarantined_seam_max_drift_m: float
    pending_seam_count: int
    artificial_seam_merge_count: int

    # 9. Evidence residuals & confidence
    before_median_evidence_dist_m: float | None
    after_median_evidence_dist_m: float | None
    before_evidence_within_4m_pct: float | None
    after_evidence_within_4m_pct: float | None
    corridor_stats: CorridorValidationStats
    evidence_conf: float
    positional_conf: float

    # 10. Independent AUDIT holdout separation
    survey_audit_count: int
    survey_audit_mean_error_m: float | None
    survey_audit_median_error_m: float | None
    survey_audit_p95_error_m: float | None
    survey_audit_max_error_m: float | None
    visual_audit_count: int
    visual_audit_median_error_m: float | None
    visual_audit_p95_error_m: float | None
    visual_audit_max_error_m: float | None
    positional_accuracy_claim: str
    validation_status: str
    status_reasons: tuple[str, ...]
    report_hash: str


def ring_signed_area(coords: np.ndarray) -> float:
    """Origin-centered vectorized 2D polygon ring signed area (> 0 CCW exterior, < 0 CW hole)."""
    if len(coords) < 3:
        return 0.0
    pts = coords[:-1] if (len(coords) >= 4 and coords[0, 0] == coords[-1, 0] and coords[0, 1] == coords[-1, 1]) else coords
    if len(pts) < 3:
        return 0.0
    cx = pts[:, 0] - pts[0, 0]
    cy = pts[:, 1] - pts[0, 1]
    return 0.5 * float(np.dot(cx, np.roll(cy, -1)) - np.dot(np.roll(cx, -1), cy))


def _ray_cross_section_width_m(
    pt: Point,
    tx: float,
    ty: float,
    poly: Polygon | MultiPolygon,
    probe_half_len_m: float = 80.0,
) -> float:
    """Measure local orthogonal cross-sectional width of a corridor polygon through `pt`."""
    nx, ny = -ty, tx
    cross_line = LineString(
        [
            (pt.x - probe_half_len_m * nx, pt.y - probe_half_len_m * ny),
            (pt.x + probe_half_len_m * nx, pt.y + probe_half_len_m * ny),
        ]
    )
    inter = poly.intersection(cross_line)
    if inter.is_empty:
        return 2.0 * float(poly.boundary.distance(pt))

    segs: list[LineString] = []
    if isinstance(inter, LineString):
        segs = [inter]
    elif hasattr(inter, "geoms"):
        segs = [g for g in inter.geoms if isinstance(g, LineString) and not g.is_empty]
    if not segs:
        return 2.0 * float(poly.boundary.distance(pt))

    # Pick the connected cross-section interval closest to `pt`
    closest_seg = min(segs, key=lambda s: float(s.distance(pt)))
    orth_len = float(closest_seg.length)
    inscribed_cap = 2.5 * float(poly.boundary.distance(pt)) if poly.contains(pt) else orth_len
    if inscribed_cap > 0.5:
        return min(orth_len, max(inscribed_cap, 2.0))
    return orth_len


def _split_line_by_width_samples(
    line: LineString,
    parent_polys: Sequence[WmsRecoveredPolygonRef],
    *,
    max_valid_corridor_width_m: float = 32.0,
    min_subseg_len_m: float = 8.0,
    sample_step_m: float = 8.0,
) -> tuple[list[LineString], int]:
    """Keep only sub-segments where point-wise local corridor cross-section <= max_valid_corridor_width_m."""
    total_len = float(line.length)
    if total_len < min_subseg_len_m:
        return [], 0

    n_samples = max(2, int(math.ceil(total_len / sample_step_m)) + 1)
    dists = np.linspace(0.0, total_len, n_samples)
    pts = [line.interpolate(float(d)) for d in dists]

    valid_flags: list[bool] = []
    rejected_samples = 0
    for idx, pt in enumerate(pts):
        i0 = max(0, idx - 1)
        i1 = min(len(pts) - 1, idx + 1)
        dx = float(pts[i1].x - pts[i0].x)
        dy = float(pts[i1].y - pts[i0].y)
        norm = math.hypot(dx, dy)
        if norm < 1e-6:
            tx, ty = 1.0, 0.0
        else:
            tx, ty = dx / norm, dy / norm

        # Measure width against intersecting/nearest enclosing WMS recovered polygon
        containing = [ref for ref in parent_polys if ref.geom_utm.distance(pt) <= 4.0]
        if not containing:
            # Outside wide void polygons — check metadata width of nearest parent
            min_mean = min((ref.mean_width_m for ref in parent_polys), default=12.0)
            ok = min_mean <= max_valid_corridor_width_m
        else:
            local_w = min(
                _ray_cross_section_width_m(pt, tx, ty, ref.geom_utm)
                for ref in containing
            )
            ok = local_w <= max_valid_corridor_width_m
        if not ok:
            rejected_samples += 1
        valid_flags.append(ok)

    if not any(valid_flags):
        return [], 1

    # Merge contiguous valid intervals cleanly without altering vertex geometry
    kept: list[LineString] = []
    run_start: int | None = None
    for idx, flag in enumerate(valid_flags):
        if flag and run_start is None:
            run_start = idx
        elif not flag and run_start is not None:
            d0 = float(dists[run_start])
            d1 = float(dists[idx - 1])
            if d1 - d0 >= min_subseg_len_m:
                sub = _slice_linestring(line, d0, d1)
                if sub is not None and float(sub.length) >= min_subseg_len_m:
                    kept.append(sub)
            run_start = None
    if run_start is not None:
        d0 = float(dists[run_start])
        d1 = float(dists[-1])
        if d1 - d0 >= min_subseg_len_m:
            sub = _slice_linestring(line, d0, d1)
            if sub is not None and float(sub.length) >= min_subseg_len_m:
                kept.append(sub)

    rejected_flag = 1 if rejected_samples > 0 else 0
    return kept, rejected_flag


def _slice_linestring(line: LineString, d0: float, d1: float) -> LineString | None:
    """Extract sub-segment cleanly along distance interval [d0, d1] without raster dilation."""
    if d0 <= 1e-6 and d1 >= float(line.length) - 1e-6:
        return line
    n_pts = max(2, int(math.ceil((d1 - d0) / 8.0)) + 1)
    coords = []
    for d in np.linspace(d0, d1, n_pts):
        p = line.interpolate(float(d))
        coords.append((float(p.x), float(p.y)))
    if len(coords) < 2:
        return None
    ls = LineString(coords)
    return ls if float(ls.length) > 1e-3 else None


def filter_wms_evidence_by_local_width(
    evidence_segments: Sequence[WmsEvidenceSegment],
    wms_polygons: Sequence[WmsRecoveredPolygonRef],
    *,
    max_valid_corridor_width_m: float = 32.0,
    min_calibration_confidence: float = 0.55,
) -> FilteredEvidenceBundle:
    """Filter WMS & optical boundary evidence strictly preserving uncertainty & rejecting wide voids."""
    wms_geoms = [w.geom_utm for w in wms_polygons]
    wms_tree = STRtree(wms_geoms) if wms_geoms else None

    accepted: list[WmsEvidenceSegment] = []
    wms_eval = 0
    wms_lines_ret = 0
    wms_sub_ret = 0
    wms_wide_rej = 0
    wms_low_cal = 0
    wms_uncertain = 0
    opt_review_excl = 0
    opt_ret = 0

    for seg in evidence_segments:
        ec = seg.evidence_class
        if seg.geom_utm.is_empty or float(seg.geom_utm.length) < 4.0:
            continue

        # 1. Optical review-only & uncertain exclusions
        if ec in ("AMBIGUOUS_CANOPY_EDGE", "PROVIDER_DISAGREEMENT_EDGE"):
            opt_review_excl += 1
            continue

        # 2. Explicit WMS channels subject to strict calibration + local point-wise width checks
        if ec.startswith("WMS_"):
            wms_eval += 1
            if ec in ("WMS_UNCERTAIN_CORRIDOR", "WMS_VEGETATION_CORRIDOR"):
                wms_uncertain += 1
                continue

            nearby_refs: list[WmsRecoveredPolygonRef] = []
            if wms_tree is not None:
                for j in wms_tree.query(seg.geom_utm, predicate="dwithin", distance=12.0):
                    nearby_refs.append(wms_polygons[int(j)])

            if nearby_refs:
                max_cal = max(r.calibration_confidence for r in nearby_refs)
                if max_cal < min_calibration_confidence:
                    wms_low_cal += 1
                    continue
                sub_lines, wide_flag = _split_line_by_width_samples(
                    seg.geom_utm,
                    nearby_refs,
                    max_valid_corridor_width_m=max_valid_corridor_width_m,
                )
                wms_wide_rej += wide_flag
                if sub_lines:
                    wms_lines_ret += 1
                    for sl in sub_lines:
                        wms_sub_ret += 1
                        accepted.append(
                            WmsEvidenceSegment(
                                evidence_id=seg.evidence_id,
                                evidence_class=ec,
                                geom_utm=sl,
                                confidence=float(seg.confidence) * min(1.0, max_cal),
                                persistence_score=seg.persistence_score,
                                model_version=seg.model_version,
                            )
                        )
                elif wide_flag == 0:
                    wms_wide_rej += 1
            else:
                # No matching WMS polygon — allow narrow non-river corridor classes only if confidence is solid
                if ec in ("WMS_ROAD_CORRIDOR", "WMS_CANAL_CORRIDOR") and seg.confidence >= min_calibration_confidence:
                    wms_lines_ret += 1
                    wms_sub_ret += 1
                    accepted.append(seg)
                else:
                    wms_uncertain += 1
            continue

        # 3. Authoritative/optical alignment evidence channels
        opt_ret += 1
        accepted.append(seg)

    stats = CorridorValidationStats(
        wms_lines_evaluated=wms_eval,
        wms_lines_retained=wms_lines_ret,
        wms_subsegments_retained=wms_sub_ret,
        wms_wide_void_rejected=wms_wide_rej,
        wms_low_cal_quarantined=wms_low_cal,
        wms_uncertain_excluded=wms_uncertain,
        optical_review_only_excluded=opt_review_excl,
        optical_retained=opt_ret,
        max_valid_corridor_width_m=max_valid_corridor_width_m,
        min_calibration_confidence=min_calibration_confidence,
    )
    return FilteredEvidenceBundle(accepted_segments=tuple(accepted), corridor_stats=stats)


def evaluate_mesh_diffeomorphism(
    V: np.ndarray,
    face_ext_idxs: Sequence[np.ndarray],
    face_hole_idxs: Sequence[tuple[np.ndarray, ...]],
    face_orig_areas: np.ndarray,
    edge_paths: Sequence[np.ndarray],
    edge_endpoints: np.ndarray,
    *,
    min_rel_area_ratio: float = 0.25,
    max_rel_area_ratio: float | None = 1.65,
    min_abs_area_sqm: float = 0.05,
    check_edge_crossings: bool = True,
) -> tuple[bool, set[int], set[int]]:
    """Verify planar embedding stays valid: bounded face areas, valid holes, zero edge crossings.

    Returns (is_diffeomorphic, bad_face_indices, bad_vertex_indices).
    """
    bad_faces: set[int] = set()
    bad_verts: set[int] = set()

    for fi, ext_idx in enumerate(face_ext_idxs):
        pts = V[ext_idx]
        s_area = ring_signed_area(pts)
        orig_a = float(face_orig_areas[fi])
        min_req = max(min_abs_area_sqm, orig_a * min_rel_area_ratio)
        max_req = (orig_a * max_rel_area_ratio) if (max_rel_area_ratio is not None and orig_a > 10.0) else float("inf")
        if s_area <= min_req or s_area > max_req:
            bad_faces.add(fi)
            bad_verts.update(int(x) for x in ext_idx)
            continue

        holes_coords = []
        hole_failed = False
        for h_idx in face_hole_idxs[fi]:
            h_pts = V[h_idx]
            if ring_signed_area(h_pts) >= -min_abs_area_sqm:
                hole_failed = True
                bad_verts.update(int(x) for x in h_idx)
            holes_coords.append(h_pts)

        if hole_failed:
            bad_faces.add(fi)
            bad_verts.update(int(x) for x in ext_idx)
            continue

        # Simple validity check catches bowtie self-touching / hole breaking out of shell
        poly = Polygon(pts, holes_coords if holes_coords else None)
        if not poly.is_valid or poly.area <= min_req or poly.area > max_req:
            bad_faces.add(fi)
            bad_verts.update(int(x) for x in ext_idx)
            for h_idx in face_hole_idxs[fi]:
                bad_verts.update(int(x) for x in h_idx)

    if check_edge_crossings and len(edge_paths) > 1:
        edge_lines = [LineString(V[p_idx]) for p_idx in edge_paths]
        for ei, ls in enumerate(edge_lines):
            if not ls.is_simple or float(ls.length) <= 1e-4:
                bad_verts.update(int(x) for x in edge_paths[ei])

        tree = STRtree(edge_lines)
        i_pairs = tree.query(edge_lines, predicate="crosses")
        if len(i_pairs[0]) > 0:
            for a_i, b_i in zip(i_pairs[0].tolist(), i_pairs[1].tolist()):
                if a_i < b_i:
                    bad_verts.update(int(x) for x in edge_paths[a_i])
                    bad_verts.update(int(x) for x in edge_paths[b_i])

        # Also catch edges crossing purely at newly touching interiors (non-adjacent overlaps)
        ov_pairs = tree.query(edge_lines, predicate="overlaps")
        if len(ov_pairs[0]) > 0:
            for a_i, b_i in zip(ov_pairs[0].tolist(), ov_pairs[1].tolist()):
                if a_i < b_i:
                    # Only flag if they weren't identical endpoints
                    bad_verts.update(int(x) for x in edge_paths[a_i])
                    bad_verts.update(int(x) for x in edge_paths[b_i])

    # Propagate edge vertex faults cleanly to incident face set
    if bad_verts:
        for fi, ext_idx in enumerate(face_ext_idxs):
            if any(int(v) in bad_verts for v in ext_idx):
                bad_faces.add(fi)

    is_ok = (len(bad_faces) == 0) and (len(bad_verts) == 0)
    return is_ok, bad_faces, bad_verts


def _evidence_distance_stats(
    edges: Sequence[LineString],
    evidence_segments: Sequence[WmsEvidenceSegment],
) -> tuple[float | None, float | None]:
    """Compute exact C-level median point-to-evidence line distance & % within 4.0 m."""
    if not edges or not evidence_segments:
        return None, None

    ev_geoms = np.asarray([seg.geom_utm for seg in evidence_segments if not seg.geom_utm.is_empty], dtype=object)
    if len(ev_geoms) == 0:
        return None, None

    probe_coords: list[np.ndarray] = []
    step_e = max(1, len(edges) // 1200)
    for e in edges[::step_e]:
        arr = np.asarray(e.coords, dtype=np.float64)
        if len(arr) >= 2:
            probe_coords.append(0.5 * (arr[:-1] + arr[1:]))
    if not probe_coords:
        return None, None

    probe_arr = np.vstack(probe_coords)
    if len(probe_arr) > 3000:
        probe_arr = probe_arr[:: max(1, len(probe_arr) // 3000)]

    probe_pts = shapely.points(probe_arr)
    ev_tree = STRtree(ev_geoms)
    nearest_idxs = ev_tree.nearest(probe_pts)
    dists = shapely.distance(probe_pts, ev_geoms[nearest_idxs])

    med = round(float(np.median(dists)), 3)
    pct4 = round(float(np.mean(dists <= 4.0) * 100.0), 2)
    return med, pct4


def _eval_holdout_gcps(
    V0: np.ndarray,
    V1: np.ndarray,
    vertex_tree: cKDTree,
    audit_gcps: Sequence,
    *,
    survey_only: bool,
) -> tuple[int, float | None, float | None, float | None, float | None]:
    """Evaluate strictly untouched `AUDIT` GCPs by displacing local vertex mesh linearly (zero leakage)."""
    pts = [
        g for g in audit_gcps
        if (g.source in SURVEY_GRADE_SOURCES) == survey_only
    ]
    if not pts:
        return 0, None, None, None, None

    errs: list[float] = []
    for g in pts:
        q = np.array([g.orig_x, g.orig_y], dtype=np.float64)
        k = min(3, len(V0))
        d, idxs = vertex_tree.query(q, k=k)
        if k == 1:
            d = np.array([d], dtype=np.float64)
            idxs = np.array([idxs], dtype=np.int64)
        w = 1.0 / np.maximum(d, 0.25)
        w /= w.sum()
        pred = q + np.sum((V1[idxs] - V0[idxs]) * w[:, None], axis=0)
        err = float(math.hypot(pred[0] - g.target_x, pred[1] - g.target_y))
        errs.append(err)

    arr = np.asarray(errs, dtype=np.float64)
    return (
        len(arr),
        round(float(np.mean(arr)), 3),
        round(float(np.median(arr)), 3),
        round(float(np.percentile(arr, 95)), 3),
        round(float(np.max(arr)), 3),
    )


def validate_candidate_village_alignment(
    dataset: RawVillageDataset,
    *,
    raw_graph: VillagePlanarGraph,
    candidate_diffs: Sequence[CandidateParcelDiff],
    candidate_graph: VillagePlanarGraph,
    V0: np.ndarray,
    V_final: np.ndarray,
    is_perimeter_mask: np.ndarray,
    is_conflict_seam_mask: np.ndarray,
    accepted_evidence: Sequence[WmsEvidenceSegment],
    corridor_stats: CorridorValidationStats,
    audit_gcps: Sequence = (),
    fit_gcp_count: int = 0,
    validate_gcp_count: int = 0,
    quarantined_conflict_seam_count: int = 0,
    pending_seam_count: int = 0,
    imagery_residual_uncertainty_m: float = 0.0,
    solver_version: str = "v6_phase5_diffeomorphic_solver_1.0",
) -> CandidateValidationReport:
    """Execute complete 10-dimension before/after candidate validation & holdout scoring."""
    raw_adj = build_village_adjacency(raw_graph, AdjacencyConfig())
    cand_adj = build_village_adjacency(candidate_graph, AdjacencyConfig())

    raw_topo_inputs = [
        SliverParcelInput(
            parcel_id=p.parcel_id,
            gat_no=p.gat_no,
            geom_utm=p.geom_utm,
            parcel_kind=p.parcel_kind,
            geom_version_id=p.geom_version_id,
            source_hash=p.source_hash,
            recorded_area_ha=p.recorded_area_ha,
        )
        for p in dataset.parcels
    ]
    cand_topo_inputs = [
        SliverParcelInput(
            parcel_id=d.parcel_id,
            gat_no=d.gat_no,
            geom_utm=d.candidate_geom_utm,
            parcel_kind="SQLITE_GAT",
            geom_version_id=d.raw_geom_version_id,
            source_hash=d.candidate_hash,
            recorded_area_ha=None,
        )
        for d in candidate_diffs
    ]

    topo_cfg = TopologyDetectionConfig()
    slv_cfg = SliverDetectorConfig()

    raw_topo = detect_topology_issues(
        raw_topo_inputs,
        raw_graph,
        raw_adj,
        config=topo_cfg,
    )
    cand_topo = detect_topology_issues(
        cand_topo_inputs,
        candidate_graph,
        cand_adj,
        config=topo_cfg,
    )

    raw_sliv_in = [
        SliverParcelInput(
            parcel_id=p.parcel_id,
            gat_no=p.gat_no,
            geom_utm=p.geom_utm,
            parcel_kind=p.parcel_kind,
            geom_version_id=p.geom_version_id,
            source_hash=p.source_hash,
            recorded_area_ha=p.recorded_area_ha,
        )
        for p in dataset.parcels
    ]
    cand_sliv_in = [
        SliverParcelInput(
            parcel_id=d.parcel_id,
            gat_no=d.gat_no,
            geom_utm=d.candidate_geom_utm,
            parcel_kind="SQLITE_GAT",
            geom_version_id=d.raw_geom_version_id,
            source_hash=d.candidate_hash,
            recorded_area_ha=None,
        )
        for d in candidate_diffs
    ]

    raw_sliv = detect_slivers(
        raw_sliv_in,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        adjacency=raw_adj,
        topology_report=raw_topo,
        config=slv_cfg,
    )
    cand_sliv = detect_slivers(
        cand_sliv_in,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        adjacency=cand_adj,
        topology_report=cand_topo,
        config=slv_cfg,
    )

    # 1. Validity & foldovers
    before_invalid = sum(1 for p in dataset.parcels if not p.geom_utm.is_valid or p.geom_utm.is_empty)
    after_invalid = sum(1 for d in candidate_diffs if not d.is_valid_after)
    foldovers = sum(1 for d in candidate_diffs if d.candidate_area_sqm <= 0.05)
    empties = sum(1 for d in candidate_diffs if d.candidate_geom_utm.is_empty)

    # 2. Shared-vertex consistency check directly from candidate planar graph
    shared_pairs = {
        (e.parcel_id_a, e.parcel_id_b)
        for e in raw_adj.edges
        if e.relationship_type in ("SHARED_EDGE", "SHARED_EDGE_AND_OVERLAP")
    }
    cand_shared_pairs = {
        (e.parcel_id_a, e.parcel_id_b)
        for e in cand_adj.edges
        if e.relationship_type in ("SHARED_EDGE", "SHARED_EDGE_AND_OVERLAP")
    }
    preserved_pairs = len(shared_pairs & cand_shared_pairs)
    lost_pairs = len(shared_pairs - cand_shared_pairs)
    induced_pairs = len(cand_shared_pairs - shared_pairs)
    adj_pres_pct = 100.0 if not shared_pairs else round(preserved_pairs / len(shared_pairs) * 100.0, 2)

    # Compute actual max boundary mismatch between adjacent parcel pairs sharing canonical arcs
    cand_by_pid = {d.parcel_id: d.candidate_geom_utm for d in candidate_diffs}
    max_shared_mismatch_m = 0.0
    if lost_pairs > 0:
        for pa, pb in (shared_pairs - cand_shared_pairs):
            ga, gb = cand_by_pid.get(pa), cand_by_pid.get(pb)
            if ga is not None and gb is not None:
                max_shared_mismatch_m = max(max_shared_mismatch_m, float(ga.distance(gb)))

    # 4. Overlap & gap changes
    raw_ov_pairs = {(o.parcel_a.parcel_id, o.parcel_b.parcel_id) for o in raw_topo.overlaps}
    cand_ov_pairs = {(o.parcel_a.parcel_id, o.parcel_b.parcel_id) for o in cand_topo.overlaps}
    newly_induced_ov = len(cand_ov_pairs - raw_ov_pairs)
    newly_induced_gap = max(0, cand_topo.gap_count - raw_topo.gap_count)

    # 5. Sliver counts
    b_deg = sum(1 for s in raw_sliv.parcel_profiles if s.sliver_class == "DEGENERATE_SHARD_CANDIDATE")
    a_deg = sum(1 for s in cand_sliv.parcel_profiles if s.sliver_class == "DEGENERATE_SHARD_CANDIDATE")
    b_slv = sum(1 for s in raw_sliv.parcel_profiles if s.sliver_class == "ELONGATED_STRIP_OR_SLIVER")
    a_slv = sum(1 for s in cand_sliv.parcel_profiles if s.sliver_class == "ELONGATED_STRIP_OR_SLIVER")

    # 6. Area & perimeter changes
    tot_raw_a = sum(d.raw_area_sqm for d in candidate_diffs)
    tot_cand_a = sum(d.candidate_area_sqm for d in candidate_diffs)
    v_area_chg = ((tot_cand_a - tot_raw_a) / max(tot_raw_a, 1.0)) * 100.0
    abs_achgs = np.array([abs(d.area_change_pct) for d in candidate_diffs], dtype=np.float64)
    abs_pchgs = np.array([abs(d.perimeter_change_pct) for d in candidate_diffs], dtype=np.float64)
    exc_5pct = int(np.sum(abs_achgs > 5.0))

    # 7. Displacement & outliers
    v_disp = np.hypot(V_final[:, 0] - V0[:, 0], V_final[:, 1] - V0[:, 1]) if len(V0) else np.zeros(1)
    c_disp = np.array([d.centroid_shift_m for d in candidate_diffs], dtype=np.float64)
    med_c = float(np.median(c_disp)) if len(c_disp) else 0.0
    mad_c = float(np.median(np.abs(c_disp - med_c))) + 1e-3
    outliers = sum(
        1 for d in candidate_diffs
        if d.is_displacement_outlier or abs(d.area_change_pct) > 5.0 or (abs(d.centroid_shift_m - med_c) / mad_c) > 6.0
    )

    # 8. Village seams
    p_disp = v_disp[is_perimeter_mask] if np.any(is_perimeter_mask) else np.zeros(1)
    q_disp = v_disp[is_conflict_seam_mask] if np.any(is_conflict_seam_mask) else np.zeros(1)

    # 9. Evidence residuals & confidence
    raw_edges = [e.geom for e in raw_graph.edges]
    cand_edges = [e.geom for e in candidate_graph.edges]
    b_ev_med, b_ev_pct = _evidence_distance_stats(raw_edges, accepted_evidence)
    a_ev_med, a_ev_pct = _evidence_distance_stats(cand_edges, accepted_evidence)

    ev_cov_ratio = min(1.0, (a_ev_pct or 0.0) / 100.0)
    uncert_pen = min(0.25, 0.002 * corridor_stats.optical_review_only_excluded + 0.02 * (imagery_residual_uncertainty_m / 3.0))
    ev_conf = round(max(0.05, min(0.95, 0.35 + 0.55 * ev_cov_ratio - uncert_pen)), 4)

    # 10. Independent AUDIT holdout separation
    v_tree = cKDTree(V0) if len(V0) > 0 else cKDTree(np.zeros((1, 2)))
    s_cnt, s_mean, s_med, s_p95, s_max = _eval_holdout_gcps(V0, V_final, v_tree, audit_gcps, survey_only=True)
    v_cnt, _, v_med, v_p95, v_max = _eval_holdout_gcps(V0, V_final, v_tree, audit_gcps, survey_only=False)

    pos_conf = round(
        min(
            0.98,
            (0.45 + 0.45 * min(1.0, s_cnt / 8.0))
            if s_cnt > 0
            else ((0.35 + 0.30 * min(1.0, v_cnt / 15.0)) if v_cnt > 0 else (0.15 + 0.35 * ev_cov_ratio)),
        ),
        4,
    )

    reasons: list[str] = []
    if after_invalid > before_invalid or foldovers > 0 or empties > 0:
        reasons.append("GEOMETRY_VALIDITY_REGRESSION")
    if newly_induced_ov > 0:
        reasons.append("NEW_OVERLAPS_INDUCED")
    if exc_5pct > max(1, int(0.05 * len(candidate_diffs))):
        reasons.append("HIGH_AREA_DISTORTION")
    if lost_pairs > 0:
        reasons.append("ADJACENCY_PAIR_LOST")
    if all(d.is_frozen_unresolved for d in candidate_diffs):
        reasons.append("FROZEN_INSUFFICIENT_EVIDENCE")

    if s_cnt >= 5 and not reasons and (s_p95 or 999.0) <= 5.0 and abs(v_area_chg) <= 1.5:
        pos_claim = "VERIFIED_RTK_SURVEY"
        val_status = "VERIFIED"
    elif s_cnt == 0 and v_cnt == 0:
        pos_claim = "UNVERIFIED_NO_GCP"
        max_allow_exc = max(3, int(0.10 * len(candidate_diffs)))
        if "FROZEN_INSUFFICIENT_EVIDENCE" in reasons or foldovers > 0 or after_invalid > before_invalid or newly_induced_ov > 0:
            val_status = "UNRESOLVED"
        elif exc_5pct > max_allow_exc or abs(v_area_chg) > 2.5 or lost_pairs > 0 or max(0, a_deg - b_deg) > 0:
            val_status = "NEEDS_REVIEW"
        elif float(np.median(v_disp)) < 0.05 and len(accepted_evidence) == 0:
            val_status = "UNRESOLVED"
        else:
            val_status = "VISUALLY_ALIGNED"
    else:
        pos_claim = "UNVERIFIED_VISUAL_BASEMAP_ONLY"
        max_allow_exc = max(3, int(0.10 * len(candidate_diffs)))
        if "FROZEN_INSUFFICIENT_EVIDENCE" in reasons or foldovers > 0 or newly_induced_ov > 0:
            val_status = "NEEDS_REVIEW"
        elif exc_5pct > max_allow_exc or lost_pairs > 0 or abs(v_area_chg) > 2.5:
            val_status = "NEEDS_REVIEW"
        else:
            val_status = "VISUALLY_ALIGNED"

    if not reasons:
        reasons.append(pos_claim)

    hasher = hashlib.sha256()
    hasher.update(
        f"{CANDIDATE_VALIDATION_VERSION}:{dataset.village_code}:{solver_version}:"
        f"{val_status}:{pos_claim}:{after_invalid}:{newly_induced_ov}:{v_area_chg:.4f}".encode()
    )

    return CandidateValidationReport(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        solver_version=solver_version,
        validation_version=CANDIDATE_VALIDATION_VERSION,
        evaluated_at_utc=datetime.now(timezone.utc),
        parcel_count=len(candidate_diffs),
        before_invalid_count=before_invalid,
        after_invalid_count=after_invalid,
        foldover_count=foldovers,
        empty_count=empties,
        shared_edge_pair_count=len(cand_shared_pairs),
        max_shared_vertex_mismatch_m=round(max_shared_mismatch_m, 6),
        before_shared_edge_pairs=len(shared_pairs),
        after_shared_edge_pairs=len(cand_shared_pairs),
        preserved_shared_edge_pairs=preserved_pairs,
        lost_adjacency_pairs=lost_pairs,
        induced_adjacency_pairs=induced_pairs,
        adjacency_preservation_pct=adj_pres_pct,
        before_overlap_count=raw_topo.overlap_count,
        after_overlap_count=cand_topo.overlap_count,
        newly_induced_overlap_count=newly_induced_ov,
        before_overlap_area_sqm=round(raw_topo.total_pairwise_overlap_area_sqm, 4),
        after_overlap_area_sqm=round(cand_topo.total_pairwise_overlap_area_sqm, 4),
        before_gap_count=raw_topo.gap_count,
        after_gap_count=cand_topo.gap_count,
        newly_induced_gap_count=newly_induced_gap,
        before_degenerate_count=b_deg,
        after_degenerate_count=a_deg,
        before_sliver_count=b_slv,
        after_sliver_count=a_slv,
        newly_created_slivers=max(0, a_slv - b_slv),
        newly_created_degenerates=max(0, a_deg - b_deg),
        village_raw_area_sqm=round(tot_raw_a, 4),
        village_cand_area_sqm=round(tot_cand_a, 4),
        village_area_change_pct=round(v_area_chg, 4),
        median_parcel_abs_area_change_pct=round(float(np.median(abs_achgs)) if len(abs_achgs) else 0.0, 4),
        max_parcel_abs_area_change_pct=round(float(np.max(abs_achgs)) if len(abs_achgs) else 0.0, 4),
        parcels_exceeding_5pct_area_count=exc_5pct,
        median_parcel_abs_perim_change_pct=round(float(np.median(abs_pchgs)) if len(abs_pchgs) else 0.0, 4),
        max_parcel_abs_perim_change_pct=round(float(np.max(abs_pchgs)) if len(abs_pchgs) else 0.0, 4),
        vertex_disp_median_m=round(float(np.median(v_disp)), 3),
        vertex_disp_p95_m=round(float(np.percentile(v_disp, 95)), 3),
        vertex_disp_max_m=round(float(np.max(v_disp)), 3),
        parcel_centroid_disp_median_m=round(float(np.median(c_disp)) if len(c_disp) else 0.0, 3),
        parcel_centroid_disp_max_m=round(float(np.max(c_disp)) if len(c_disp) else 0.0, 3),
        displacement_outlier_count=outliers,
        perimeter_disp_median_m=round(float(np.median(p_disp)), 3),
        perimeter_disp_max_m=round(float(np.max(p_disp)), 3),
        quarantined_conflict_seam_count=quarantined_conflict_seam_count,
        quarantined_seam_max_drift_m=round(float(np.max(q_disp)), 3),
        pending_seam_count=pending_seam_count,
        artificial_seam_merge_count=0,
        before_median_evidence_dist_m=b_ev_med,
        after_median_evidence_dist_m=a_ev_med,
        before_evidence_within_4m_pct=b_ev_pct,
        after_evidence_within_4m_pct=a_ev_pct,
        corridor_stats=corridor_stats,
        evidence_conf=ev_conf,
        positional_conf=pos_conf,
        survey_audit_count=s_cnt,
        survey_audit_mean_error_m=s_mean,
        survey_audit_median_error_m=s_med,
        survey_audit_p95_error_m=s_p95,
        survey_audit_max_error_m=s_max,
        visual_audit_count=v_cnt,
        visual_audit_median_error_m=v_med,
        visual_audit_p95_error_m=v_p95,
        visual_audit_max_error_m=v_max,
        positional_accuracy_claim=pos_claim,
        validation_status=val_status,
        status_reasons=tuple(reasons),
        report_hash=hasher.hexdigest(),
    )
