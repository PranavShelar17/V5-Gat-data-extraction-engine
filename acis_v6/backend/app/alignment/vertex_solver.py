"""Diffeomorphic Constrained Shared-Vertex Alignment Solver Engine (ACIS V6 Phase 5.4 — Candidate Stage).

Consumes the Phase 4 shared planar graph (`VillagePlanarGraph`), Phase 4.5 parcel adjacency,
Phase 4.6 topology/sliver/corridor separation diagnostics, Phase 4.7 quarantined village seams,
Phase 5.1 stratified FIT/VALIDATE/AUDIT GCPs, Phase 5.2 imagery residual uncertainty, and Phase 5.3
directional boundary evidence + point-wise width-validated WMS corridors.

Strict Architectural Guarantees:
- Deforms canonical planar vertices `(X, Y)` once cleanly across all shared boundaries (`0.0 m`
  shared-edge gap), never deforming or clipping polygons independently.
- Uses per-iteration cluster-isolated diffeomorphic barrier bisection (signed-area & non-crossing)
  to eliminate whole-village `0.0 m` rollback collapse and prevent foldovers/overlaps.
- Strictly separates `FIT`, `VALIDATE`, and `AUDIT` splits with zero holdout leakage.
- Generates strictly isolated `CANDIDATE_ALIGNED` versions (`source_authority = 'AI_ALIGNED'`),
  never mutating `RAW_BHUNAKSHA`, never promoting to `HUMAN_APPROVED`, and never overwriting
  prior candidate versions.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import time
from typing import Any, Iterable, Sequence
import uuid

from geoalchemy2.elements import WKTElement
import numpy as np
from pyproj import Transformer
from scipy.interpolate import RBFInterpolator
from scipy.ndimage import gaussian_filter
from scipy.spatial import Delaunay, cKDTree
import shapely
from shapely import wkb as shapely_wkb
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import orient, unary_union
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.alignment.candidate_validation import (
    CANDIDATE_VALIDATION_VERSION,
    CorridorValidationStats,
    CandidateParcelDiff,
    CandidateValidationReport,
    SURVEY_GRADE_SOURCES,
    WmsEvidenceSegment,
    WmsRecoveredPolygonRef,
    evaluate_mesh_diffeomorphism,
    filter_wms_evidence_by_local_width,
    validate_candidate_village_alignment,
)
from app.alignment.gcp_ingestion import _dec
from app.gis.adjacency import AdjacencyConfig, build_village_adjacency
from app.gis.planar_graph import (
    PlanarGraphConfig,
    PlanarGraphParcelInput,
    VillagePlanarGraph,
    build_planar_graph,
    build_village_planar_graph,
)
from app.gis.precision import canonical_coord_key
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
from app.models.governance import AlgorithmConfig, AuditLog, ProcessingJob, ValidationResult

VERTEX_SOLVER_VERSION = "v6_phase5_diffeomorphic_solver_1.0"
ALGO_VERSION_TAG = "v6_phase5_candidate_solver"

_BASE_EVIDENCE_WEIGHTS: dict[str, float] = {
    "VERIFIED_MULTIDATE_BUND": 1.00,
    "ROAD_CORRIDOR": 0.92,
    "WMS_ROAD_CORRIDOR": 0.88,
    "WMS_CANAL_CORRIDOR": 0.88,
    "WMS_RIVER_CORRIDOR": 0.62,
    "CANAL_BANK": 0.84,
    "RIVER_BANK": 0.65,
    "WALL_CURB": 0.72,
    "FIELD_BUND": 0.45,
    "CROSS_PROVIDER_BUND": 0.50,
    "GOOGLE_SINGLE_EPOCH_BUND": 0.22,
}


@dataclass(frozen=True)
class SolverConfig:
    """Explicitly parameterized configuration for reproducible candidate alignment."""

    solver_version: str = VERTEX_SOLVER_VERSION
    max_valid_corridor_width_m: float = 32.0
    min_wms_calibration_confidence: float = 0.55
    min_evidence_segments: int = 8
    max_coarse_shift_m: float = 120.0
    coarse_grid_step_m: float = 6.0
    coarse_snr_min: float = 1.65
    max_local_snap_m: float = 18.0
    huber_delta_m: float = 6.0
    junction_boost: float = 1.35
    corridor_boost: float = 1.25
    seam_quarantine_damping: float = 0.25
    max_rel_corridor_width_change: float = 0.35
    min_corridor_gap_m: float = 1.8
    min_tangent_cos: float = 0.707
    straighten_tolerance_m: float = 1.25
    delaunay_min_angle_deg: float = 3.0
    anneal_sigmas_m: tuple[float, ...] = (14.0, 6.5, 2.8)
    anneal_iters: tuple[int, ...] = (12, 12, 10)
    step_lr: float = 0.45
    huber_weight: float = 0.56
    anchor_weight: float = 0.055
    area_preserve_gain: float = 2.60
    area_soft_tol_ratio: float = 0.022
    gcp_area_soft_tol_ratio: float = 0.10
    gcp_local_snap_m: float = 10.0

    def config_hash(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class GcpConstraint:
    """Strict split-aware control point loaded from PostGIS or synthetic fixture."""

    gcp_id: int | None
    orig_x: float
    orig_y: float
    target_x: float
    target_y: float
    source: str
    split_role: str  # 'FIT' | 'VALIDATE' | 'AUDIT'
    constraint_tier: str  # 'HARD' | 'SOFT'
    horizontal_accuracy_m: float
    confidence: float


@dataclass
class SharedPlanarMesh:
    """Canonical shape-vertex mesh reconstructed losslessly from Phase 4.4 `VillagePlanarGraph`."""

    V0: np.ndarray  # (N_v, 2) float64 metric UTM
    key_to_vid: dict[tuple[float, float], int]
    face_ext_idxs: tuple[np.ndarray, ...]
    face_hole_idxs: tuple[tuple[np.ndarray, ...], ...]
    face_orig_areas: np.ndarray
    parcel_to_face_ids: dict[int, tuple[int, ...]]
    edge_paths: tuple[np.ndarray, ...]
    edge_endpoints: np.ndarray  # (N_e, 2)
    edge_is_perimeter: np.ndarray
    edge_is_corridor: np.ndarray
    seg_u: np.ndarray
    seg_v: np.ndarray
    seg_len0: np.ndarray
    v_neighbors: tuple[tuple[int, ...], ...]
    v_deg: np.ndarray
    v_t1: np.ndarray  # (N_v, 2) primary boundary tangent
    v_t2: np.ndarray  # (N_v, 2) secondary boundary tangent (at corners/junctions)
    v_has_t2: np.ndarray
    is_junction: np.ndarray
    is_perimeter: np.ndarray
    is_corridor: np.ndarray
    is_conflict_seam: np.ndarray
    cp_va: np.ndarray
    cp_vb: np.ndarray
    cp_d0: np.ndarray
    cp_is_comp: np.ndarray


@dataclass(frozen=True)
class VillageAlignmentResult:
    """Complete deterministic solver & candidate validation output for one village."""

    village_id: int
    village_code: str
    village_name_en: str
    metric_epsg: int
    solver_version: str
    config_hash: str
    run_hash: str
    macro_model_selected: str
    coarse_shift_m: tuple[float, float]
    coarse_snr: float
    was_frozen_unresolved: bool
    barrier_bisections_triggered: int
    straightened_vertices_count: int
    fit_gcp_count: int
    validate_gcp_count: int
    audit_gcp_count: int
    runtime_sec: float
    V0: np.ndarray
    V_final: np.ndarray
    candidate_diffs: tuple[CandidateParcelDiff, ...]
    validation_report: CandidateValidationReport


@dataclass(frozen=True)
class PersistedCandidateSummary:
    """Idempotent persistence audit summary for one village `CANDIDATE_ALIGNED` execution."""

    village_id: int
    village_code: str
    village_name_en: str
    job_id: str
    val_id: int
    candidate_version_no: int
    candidates_inserted: int
    candidates_reused: int
    reused_existing_run: bool
    run_hash: str
    validation_status: str
    positional_accuracy_claim: str
    runtime_sec: float


def _norm_vec(dx: float, dy: float) -> tuple[float, float]:
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return 1.0, 0.0
    return dx / n, dy / n


def extract_shared_planar_mesh(
    dataset: RawVillageDataset,
    raw_graph: VillagePlanarGraph,
    *,
    corridor_parcel_ids: set[int] | None = None,
    conflict_seam_geoms: Sequence[BaseGeometry] = (),
    component_separation_pairs: Sequence[tuple[int, int, float]] = (),
    corridor_evidence_geoms: Sequence[LineString] = (),
) -> SharedPlanarMesh:
    """Convert Phase 4.4 `VillagePlanarGraph` into an indexed diffeomorphic deformation mesh."""
    prec = raw_graph.coord_hash_precision
    key_to_vid: dict[tuple[float, float], int] = {}
    coords_list: list[tuple[float, float]] = []

    def _get_vid(x: float, y: float) -> int:
        k = canonical_coord_key(float(x), float(y), prec)
        vid = key_to_vid.get(k)
        if vid is None:
            vid = len(coords_list)
            key_to_vid[k] = vid
            coords_list.append((float(x), float(y)))
        return vid

    # 1. Index all face exterior & interior rings preserving exact Phase 4 orientation
    face_ext_idxs: list[np.ndarray] = []
    face_hole_idxs: list[tuple[np.ndarray, ...]] = []
    face_orig_areas: list[float] = []

    for face in raw_graph.faces:
        ext_coords = list(face.geom.exterior.coords)[:-1]
        ext_idx = np.array([_get_vid(c[0], c[1]) for c in ext_coords], dtype=np.int32)
        holes: list[np.ndarray] = []
        for interior in face.geom.interiors:
            h_coords = list(interior.coords)[:-1]
            holes.append(np.array([_get_vid(c[0], c[1]) for c in h_coords], dtype=np.int32))
        face_ext_idxs.append(ext_idx)
        face_hole_idxs.append(tuple(holes))
        face_orig_areas.append(float(face.area_sqm))

    # 2. Index canonical planar edges & atomic segment springs
    corr_pids = corridor_parcel_ids or set()
    edge_paths: list[np.ndarray] = []
    edge_endpts: list[tuple[int, int]] = []
    edge_perim: list[bool] = []
    edge_corr: list[bool] = []

    seg_pairs_set: set[tuple[int, int]] = set()
    seg_u_list: list[int] = []
    seg_v_list: list[int] = []
    vertex_tangents: dict[int, list[tuple[float, float]]] = {}
    nbr_sets: dict[int, set[int]] = {}
    perim_vids: set[int] = set()
    corr_vids: set[int] = set()

    for edge in raw_graph.edges:
        ecoords = list(edge.geom.coords)
        p_idx = np.array([_get_vid(c[0], c[1]) for c in ecoords], dtype=np.int32)
        edge_paths.append(p_idx)
        edge_endpts.append((int(p_idx[0]), int(p_idx[-1])))

        is_p = edge.boundary_type == "VILLAGE_PERIMETER"
        is_c = any(pid in corr_pids for pid in edge.provenance_parcel_ids)
        edge_perim.append(is_p)
        edge_corr.append(is_c)

        for vid_i in p_idx:
            vid_int = int(vid_i)
            if is_p:
                perim_vids.add(vid_int)
            if is_c:
                corr_vids.add(vid_int)

        for i in range(len(p_idx) - 1):
            u, v = int(p_idx[i]), int(p_idx[i + 1])
            if u == v:
                continue
            tx, ty = _norm_vec(coords_list[v][0] - coords_list[u][0], coords_list[v][1] - coords_list[u][1])
            vertex_tangents.setdefault(u, []).append((tx, ty))
            vertex_tangents.setdefault(v, []).append((tx, ty))
            nbr_sets.setdefault(u, set()).add(v)
            nbr_sets.setdefault(v, set()).add(u)
            pk = (u, v) if u < v else (v, u)
            if pk not in seg_pairs_set:
                seg_pairs_set.add(pk)
                seg_u_list.append(pk[0])
                seg_v_list.append(pk[1])

    V0 = np.asarray(coords_list, dtype=np.float64) if coords_list else np.zeros((0, 2), dtype=np.float64)
    n_v = len(V0)

    # Topological junction vertices from Phase 4 plus any degree >= 3 shape vertex
    junc_keys = {canonical_coord_key(v.x, v.y, prec) for v in raw_graph.vertices if v.is_junction}
    v_deg = np.array([len(nbr_sets.get(vid, ())) for vid in range(n_v)], dtype=np.int32)
    is_junc = np.array(
        [
            (v_deg[vid] >= 3) or (canonical_coord_key(V0[vid, 0], V0[vid, 1], prec) in junc_keys)
            for vid in range(n_v)
        ],
        dtype=bool,
    )

    is_perim = np.zeros(n_v, dtype=bool)
    for vi in perim_vids:
        is_perim[vi] = True

    is_corr = np.zeros(n_v, dtype=bool)
    for vi in corr_vids:
        is_corr[vi] = True

    if corridor_evidence_geoms and n_v > 0:
        ev_pts_tmp: list[tuple[float, float]] = []
        for ls in corridor_evidence_geoms:
            L = float(ls.length)
            n = max(2, int(math.ceil(L / 6.0)) + 1)
            for d in np.linspace(0.0, L, n):
                p = ls.interpolate(float(d))
                ev_pts_tmp.append((float(p.x), float(p.y)))
        if ev_pts_tmp:
            etree = cKDTree(np.asarray(ev_pts_tmp, dtype=np.float64))
            d_c, _ = etree.query(V0, distance_upper_bound=12.0)
            is_corr |= np.isfinite(d_c)

    # Mark outer perimeter vertices touching QUARANTINED (CONFLICT_FLAGGED) inter-village seams
    is_conflict = np.zeros(n_v, dtype=bool)
    if conflict_seam_geoms and np.any(is_perim):
        perim_indices = np.where(is_perim)[0]
        c_pts: list[tuple[float, float]] = []
        for cg in conflict_seam_geoms:
            if cg is None or cg.is_empty:
                continue
            b = cg.bounds
            xs = np.linspace(b[0], b[2], 6)
            ys = np.linspace(b[1], b[3], 6)
            if hasattr(cg, "geoms"):
                for g in cg.geoms:
                    for coord in getattr(g, "coords", []):
                        c_pts.append((float(coord[0]), float(coord[1])))
                    if hasattr(g, "exterior"):
                        for coord in g.exterior.coords:
                            c_pts.append((float(coord[0]), float(coord[1])))
            elif hasattr(cg, "coords"):
                for coord in cg.coords:
                    c_pts.append((float(coord[0]), float(coord[1])))
            elif hasattr(cg, "exterior"):
                for coord in cg.exterior.coords:
                    c_pts.append((float(coord[0]), float(coord[1])))
            if not c_pts:
                for x in xs:
                    for y in ys:
                        c_pts.append((float(x), float(y)))
        if c_pts:
            c_tree = cKDTree(np.asarray(c_pts, dtype=np.float64))
            d_cf, _ = c_tree.query(V0[perim_indices], distance_upper_bound=60.0)
            for idx_local, dist_val in zip(perim_indices.tolist(), d_cf.tolist()):
                if math.isfinite(dist_val):
                    is_conflict[idx_local] = True

    # Primary & secondary tangent directions at every vertex
    v_t1 = np.zeros((n_v, 2), dtype=np.float64)
    v_t2 = np.zeros((n_v, 2), dtype=np.float64)
    v_has_t2 = np.zeros(n_v, dtype=bool)
    for vid in range(n_v):
        ts = vertex_tangents.get(vid, [(1.0, 0.0)])
        t1 = ts[0]
        v_t1[vid] = t1
        if len(ts) >= 2:
            # Find most orthogonal secondary tangent for corner anchoring
            best_t2 = min(ts[1:], key=lambda t: abs(t[0] * t1[0] + t[1] * t1[1]))
            if abs(best_t2[0] * t1[0] + best_t2[1] * t1[1]) < 0.88:
                v_t2[vid] = best_t2
                v_has_t2[vid] = True

    seg_u = np.asarray(seg_u_list, dtype=np.int32)
    seg_v = np.asarray(seg_v_list, dtype=np.int32)
    seg_len0 = np.hypot(V0[seg_v, 0] - V0[seg_u, 0], V0[seg_v, 1] - V0[seg_u, 1]) if len(seg_u) else np.zeros(0)

    # Anti-pinch opposite pairs across narrow corridor strips / disconnected components
    corridor_pairs: list[tuple[int, int, float, bool]] = []
    seen_cp: set[tuple[int, int]] = set()
    if n_v >= 4:
        # 1. Opposite sides of ELONGATED_CORRIDOR_PARCEL faces
        for pid in corr_pids:
            fids = raw_graph.parcel_to_face_ids(pid)
            v_local: list[int] = []
            for fid in fids:
                if fid < len(face_ext_idxs):
                    v_local.extend(int(x) for x in face_ext_idxs[fid])
            if len(v_local) < 4:
                continue
            v_arr = np.asarray(sorted(set(v_local)), dtype=np.int32)
            pts_l = V0[v_arr]
            ltree = cKDTree(pts_l)
            dists_l, idxs_l = ltree.query(pts_l, k=min(8, len(v_arr)), distance_upper_bound=32.0)
            if dists_l.ndim == 1:
                dists_l = dists_l[:, None]
                idxs_l = idxs_l[:, None]
            for r_i, va in enumerate(v_arr.tolist()):
                nbrs_a = nbr_sets.get(va, set())
                for c_k in range(1, dists_l.shape[1]):
                    d_ab = float(dists_l[r_i, c_k])
                    j_l = int(idxs_l[r_i, c_k])
                    if not math.isfinite(d_ab) or d_ab < 3.0 or j_l >= len(v_arr):
                        continue
                    vb = int(v_arr[j_l])
                    if vb in nbrs_a or vb == va:
                        continue
                    # Tangent check: nearly parallel edges facing across strip
                    dot = abs(float(v_t1[va, 0] * v_t1[vb, 0] + v_t1[va, 1] * v_t1[vb, 1]))
                    if dot >= 0.72:
                        pk = (va, vb) if va < vb else (vb, va)
                        if pk not in seen_cp:
                            seen_cp.add(pk)
                            corridor_pairs.append((pk[0], pk[1], d_ab, False))
                        break

        # 2. Closest facing pairs across disconnected component corridor separations
        if component_separation_pairs and len(raw_graph.source_parcels) > 0:
            pid_to_verts: dict[int, np.ndarray] = {}
            for p_lin in raw_graph.source_parcels:
                fids = raw_graph.parcel_to_face_ids(p_lin.parcel_id)
                vs = []
                for fid in fids:
                    if fid < len(face_ext_idxs):
                        vs.extend(int(x) for x in face_ext_idxs[fid])
                if vs:
                    pid_to_verts[p_lin.parcel_id] = np.asarray(sorted(set(vs)), dtype=np.int32)
            for pid_a, pid_b, _ in component_separation_pairs:
                va_arr = pid_to_verts.get(pid_a)
                vb_arr = pid_to_verts.get(pid_b)
                if va_arr is None or vb_arr is None or len(va_arr) == 0 or len(vb_arr) == 0:
                    continue
                tb = cKDTree(V0[vb_arr])
                ds_c, is_c = tb.query(V0[va_arr], k=1, distance_upper_bound=32.0)
                for va, d_val, j_val in zip(va_arr.tolist(), ds_c.tolist(), is_c.tolist()):
                    if math.isfinite(d_val) and d_val >= 2.5 and j_val < len(vb_arr):
                        vb = int(vb_arr[j_val])
                        pk = (va, vb) if va < vb else (vb, va)
                        if pk not in seen_cp:
                            seen_cp.add(pk)
                            corridor_pairs.append((pk[0], pk[1], float(d_val), True))

    parcel_faces_map = {
        lin.parcel_id: raw_graph.parcel_to_face_ids(lin.parcel_id)
        for lin in raw_graph.source_parcels
    }
    v_nbrs = tuple(tuple(sorted(nbr_sets.get(vid, ()))) for vid in range(n_v))

    cp_va_l = np.asarray([c[0] for c in corridor_pairs], dtype=np.int32)
    cp_vb_l = np.asarray([c[1] for c in corridor_pairs], dtype=np.int32)
    cp_d0_l = np.asarray([c[2] for c in corridor_pairs], dtype=np.float64)
    cp_comp_l = np.asarray([c[3] for c in corridor_pairs], dtype=bool)

    return SharedPlanarMesh(
        V0=V0,
        key_to_vid=key_to_vid,
        face_ext_idxs=tuple(face_ext_idxs),
        face_hole_idxs=tuple(face_hole_idxs),
        face_orig_areas=np.asarray(face_orig_areas, dtype=np.float64),
        parcel_to_face_ids=parcel_faces_map,
        edge_paths=tuple(edge_paths),
        edge_endpoints=np.asarray(edge_endpts, dtype=np.int32) if edge_endpts else np.zeros((0, 2), dtype=np.int32),
        edge_is_perimeter=np.asarray(edge_perim, dtype=bool),
        edge_is_corridor=np.asarray(edge_corr, dtype=bool),
        seg_u=seg_u,
        seg_v=seg_v,
        seg_len0=seg_len0,
        v_neighbors=v_nbrs,
        v_deg=v_deg,
        v_t1=v_t1,
        v_t2=v_t2,
        v_has_t2=v_has_t2,
        is_junction=is_junc,
        is_perimeter=is_perim,
        is_corridor=is_corr,
        is_conflict_seam=is_conflict,
        cp_va=cp_va_l,
        cp_vb=cp_vb_l,
        cp_d0=cp_d0_l,
        cp_is_comp=cp_comp_l,
    )


def _solve_weighted_similarity(src: np.ndarray, tgt: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted 4-DOF similarity transform mapping `src` -> `tgt`."""
    wn = w / np.maximum(w.sum(), 1e-12)
    mu_s = np.sum(src * wn[:, None], axis=0)
    mu_t = np.sum(tgt * wn[:, None], axis=0)
    cs = src - mu_s
    ct = tgt - mu_t
    denom = float(np.sum(wn * (cs[:, 0] ** 2 + cs[:, 1] ** 2)))
    if denom < 1e-9:
        shift = np.median(tgt - src, axis=0)
        return lambda pts: pts + shift
    a = float(np.sum(wn * (cs[:, 0] * ct[:, 0] + cs[:, 1] * ct[:, 1]))) / denom
    b = float(np.sum(wn * (cs[:, 0] * ct[:, 1] - cs[:, 1] * ct[:, 0]))) / denom
    return lambda pts: mu_t + np.column_stack(
        [a * (pts[:, 0] - mu_s[0]) - b * (pts[:, 1] - mu_s[1]), b * (pts[:, 0] - mu_s[0]) + a * (pts[:, 1] - mu_s[1])]
    )


def _solve_weighted_affine(src: np.ndarray, tgt: np.ndarray, w: np.ndarray):
    """Weighted 6-DOF affine transform with small Tikhonov conditioning guard."""
    mu_s = src.mean(axis=0)
    cs = src - mu_s
    scale = max(float(np.std(cs)), 1.0)
    xn = cs / scale
    A = np.column_stack([xn, np.ones(len(src), dtype=np.float64)])
    W = np.diag(w)
    AtWA = A.T @ W @ A + 1e-4 * np.eye(3, dtype=np.float64)
    bx = np.linalg.solve(AtWA, A.T @ W @ tgt[:, 0])
    by = np.linalg.solve(AtWA, A.T @ W @ tgt[:, 1])
    return lambda pts: np.column_stack(
        [
            ((pts[:, 0] - mu_s[0]) / scale) * bx[0] + ((pts[:, 1] - mu_s[1]) / scale) * bx[1] + bx[2],
            ((pts[:, 0] - mu_s[0]) / scale) * by[0] + ((pts[:, 1] - mu_s[1]) / scale) * by[1] + by[2],
        ]
    )


def _min_triangle_angle_deg(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> float:
    a = float(np.hypot(*(p1 - p0)))
    b = float(np.hypot(*(p2 - p1)))
    c = float(np.hypot(*(p0 - p2)))
    if min(a, b, c) < 1e-6:
        return 0.0
    cos_a = max(-1.0, min(1.0, (a * a + c * c - b * b) / (2 * a * c)))
    cos_b = max(-1.0, min(1.0, (a * a + b * b - c * c) / (2 * a * b)))
    cos_c = max(-1.0, min(1.0, (b * b + c * c - a * a) / (2 * b * c)))
    return min(math.degrees(math.acos(cos_a)), math.degrees(math.acos(cos_b)), math.degrees(math.acos(cos_c)))


def _eval_delaunay_guarded(
    pts: np.ndarray,
    gcp_src: np.ndarray,
    gcp_tgt: np.ndarray,
    *,
    min_angle_deg: float = 3.0,
) -> np.ndarray:
    """C0-continuous Jacobian-guarded Delaunay piecewise-affine + smooth TPS outer blend."""
    tri = Delaunay(gcp_src)
    valid_simplex = np.zeros(len(tri.simplices), dtype=bool)
    for si, (i0, i1, i2) in enumerate(tri.simplices):
        if _min_triangle_angle_deg(gcp_src[i0], gcp_src[i1], gcp_src[i2]) < min_angle_deg:
            continue
        # Ensure orientation-preserving positive Jacobian (prevents triangle flip)
        s1 = gcp_src[i1] - gcp_src[i0]
        s2 = gcp_src[i2] - gcp_src[i0]
        t1 = gcp_tgt[i1] - gcp_tgt[i0]
        t2 = gcp_tgt[i2] - gcp_tgt[i0]
        det_s = float(s1[0] * s2[1] - s1[1] * s2[0])
        det_t = float(t1[0] * t2[1] - t1[1] * t2[0])
        if abs(det_s) > 1e-6 and (det_t / det_s) > 0.15:
            valid_simplex[si] = True

    simplex = tri.find_simplex(pts)
    inside_valid = (simplex >= 0) & valid_simplex[np.maximum(simplex, 0)]

    # Smooth low-shear TPS displacement field used seamlessly outside valid triangles
    disp_all = gcp_tgt - gcp_src
    rbf = RBFInterpolator(gcp_src, disp_all, kernel="thin_plate_spline", smoothing=max(2500.0, 40.0 * len(gcp_src)))
    out = pts + rbf(pts)

    if np.any(inside_valid):
        s_ids = simplex[inside_valid]
        T = tri.transform[s_ids]
        delta = pts[inside_valid] - T[:, 2, :]
        bary2 = np.einsum("mij,mj->mi", T[:, :2, :], delta)
        bary3 = np.column_stack([bary2, 1.0 - bary2.sum(axis=1)])
        v_ids = tri.simplices[s_ids]
        p_tri = np.einsum("mk,mkd->md", bary3, gcp_tgt[v_ids])
        # Smooth blend across outer simplex edges (`min barycentric <= 0.15`) eliminates border tears
        b_min = np.clip(np.min(bary3, axis=1) / 0.15, 0.0, 1.0)[:, None]
        out[inside_valid] = (1.0 - b_min) * out[inside_valid] + b_min * p_tri

    return out


def _apply_barrier_bisection(
    V_safe: np.ndarray,
    V_target: np.ndarray,
    mesh: SharedPlanarMesh,
    *,
    check_crossings: bool = True,
    max_rounds: int = 4,
    min_rel_area_ratio: float = 0.35,
    max_rel_area_ratio: float | None = 1.45,
) -> tuple[np.ndarray, int]:
    """Advance vertices safely toward `V_target`, bisecting ONLY colliding local vertex neighborhoods."""
    if len(V_safe) == 0:
        return V_target, 0

    delta = V_target - V_safe
    if float(np.max(np.abs(delta))) < 1e-6:
        return V_safe.copy(), 0

    scales = np.ones(len(V_safe), dtype=np.float64)
    bisections = 0

    for r_i in range(max_rounds):
        V_cand = V_safe + scales[:, None] * delta
        is_ok, _, bad_verts = evaluate_mesh_diffeomorphism(
            V_cand,
            mesh.face_ext_idxs,
            mesh.face_hole_idxs,
            mesh.face_orig_areas,
            mesh.edge_paths,
            mesh.edge_endpoints,
            min_rel_area_ratio=min_rel_area_ratio,
            max_rel_area_ratio=max_rel_area_ratio,
            check_edge_crossings=check_crossings,
        )
        # Also verify disconnected/corridor opposite gap pairs stay safely open
        if len(mesh.cp_va) > 0:
            d_cp = np.hypot(V_cand[mesh.cp_vb, 0] - V_cand[mesh.cp_va, 0], V_cand[mesh.cp_vb, 1] - V_cand[mesh.cp_va, 1])
            min_allowed = np.where(mesh.cp_is_comp, np.maximum(1.8, 0.58 * mesh.cp_d0), np.maximum(1.5, 0.62 * mesh.cp_d0))
            bad_cp = d_cp < min_allowed
            if np.any(bad_cp):
                is_ok = False
                for idx_c in np.where(bad_cp)[0].tolist():
                    bad_verts.add(int(mesh.cp_va[idx_c]))
                    bad_verts.add(int(mesh.cp_vb[idx_c]))

        if is_ok:
            return V_cand, bisections

        bisections += 1
        # Expand 1-ring around problematic vertices ONLY; leave remaining vertices unblocked!
        attenuated = set(bad_verts)
        for bv in bad_verts:
            for nb in mesh.v_neighbors[bv]:
                attenuated.add(nb)
        factor = 0.25 if r_i < max_rounds - 1 else 0.0
        for vi in attenuated:
            scales[vi] *= factor

    # Final safety guarantee: verify strictly diffeomorphic fallback
    V_cand = V_safe + scales[:, None] * delta
    ok_f, _, _ = evaluate_mesh_diffeomorphism(
        V_cand,
        mesh.face_ext_idxs,
        mesh.face_hole_idxs,
        mesh.face_orig_areas,
        mesh.edge_paths,
        mesh.edge_endpoints,
        min_rel_area_ratio=min_rel_area_ratio,
        max_rel_area_ratio=max_rel_area_ratio,
        check_edge_crossings=check_crossings,
    )
    return (V_cand if ok_f else V_safe.copy()), bisections


def _fit_and_select_gcp_macro_transform(
    mesh: SharedPlanarMesh,
    fit_gcps: Sequence[GcpConstraint],
    validate_gcps: Sequence[GcpConstraint],
    cfg: SolverConfig,
) -> tuple[np.ndarray, str, tuple[float, float], int]:
    """Fit models strictly on `FIT` GCPs and select winner strictly on `VALIDATE` (zero AUDIT leakage)."""
    src = np.array([[g.orig_x, g.orig_y] for g in fit_gcps], dtype=np.float64)
    tgt = np.array([[g.target_x, g.target_y] for g in fit_gcps], dtype=np.float64)
    w = np.array(
        [
            (3.0 if g.source in SURVEY_GRADE_SOURCES else 1.0)
            * float(g.confidence)
            / max(float(g.horizontal_accuracy_m), 0.25) ** 2
            for g in fit_gcps
        ],
        dtype=np.float64,
    )
    med_shift = np.median(tgt - src, axis=0)

    candidates: list[tuple[str, Any]] = []
    candidates.append(("TRANSLATION", lambda pts: pts + med_shift))
    candidates.append(("SIMILARITY", _solve_weighted_similarity(src, tgt, w)))
    if len(fit_gcps) >= 6:
        candidates.append(("AFFINE", _solve_weighted_affine(src, tgt, w)))
        # Ensure non-collinear before Delaunay
        _, svs, _ = np.linalg.svd(src - src.mean(axis=0), full_matrices=False)
        if len(svs) == 2 and svs[1] > 15.0:
            candidates.append(
                (
                    "DELAUNAY_PIECEWISE_AFFINE",
                    lambda pts: _eval_delaunay_guarded(pts, src, tgt, min_angle_deg=cfg.delaunay_min_angle_deg),
                )
            )

    def _score_val(fn, val_list: Sequence[GcpConstraint]) -> float:
        v_src = np.array([[g.orig_x, g.orig_y] for g in val_list], dtype=np.float64)
        v_tgt = np.array([[g.target_x, g.target_y] for g in val_list], dtype=np.float64)
        pred = fn(v_src)
        err = np.hypot(pred[:, 0] - v_tgt[:, 0], pred[:, 1] - v_tgt[:, 1])
        return float(np.sqrt(np.mean(err ** 2)))

    val_pool = validate_gcps if len(validate_gcps) >= 3 else ()
    best_name, best_fn, best_V, best_rmse, best_bisect = "TRANSLATION", candidates[0][1], mesh.V0 + med_shift, 1e9, 0

    for idx_m, (m_name, m_fn) in enumerate(candidates):
        if val_pool:
            rmse = _score_val(m_fn, val_pool)
        elif m_name in ("TRANSLATION", "SIMILARITY") or len(fit_gcps) <= 5:
            rmse = _score_val(m_fn, fit_gcps)
        else:
            # Quick 5-fold cross-validation within FIT when no VALIDATE split exists
            errs = []
            for i in range(len(fit_gcps)):
                mask = np.ones(len(fit_gcps), dtype=bool)
                mask[i] = False
                if m_name == "AFFINE" and int(mask.sum()) >= 4:
                    fn_i = _solve_weighted_affine(src[mask], tgt[mask], w[mask])
                    pr = fn_i(src[i : i + 1])
                    errs.append(float(np.hypot(*(pr[0] - tgt[i]))))
                elif m_name == "DELAUNAY_PIECEWISE_AFFINE" and int(mask.sum()) >= 5:
                    pr = _eval_delaunay_guarded(src[i : i + 1], src[mask], tgt[mask], min_angle_deg=cfg.delaunay_min_angle_deg)
                    errs.append(float(np.hypot(*(pr[0] - tgt[i]))))
            rmse = float(np.sqrt(np.mean(np.square(errs)))) if errs else 1e9

        V_raw_cand = m_fn(mesh.V0)
        V_safe_cand, b_cnt = _apply_barrier_bisection(
            mesh.V0,
            V_raw_cand,
            mesh,
            check_crossings=True,
            max_rounds=4,
            min_rel_area_ratio=0.35,
            max_rel_area_ratio=2.40,
        )
        # Penalize heavily if barrier had to collapse the macro warp noticeably or broke complexity
        eff_rmse = rmse + (2.0 * b_cnt)
        # Prefer simpler transform within 0.25m tie
        if eff_rmse < best_rmse - (0.25 if idx_m > 0 else 0.0):
            best_rmse = eff_rmse
            best_name = m_name
            best_fn = m_fn
            best_V = V_safe_cand
            best_bisect = b_cnt

    return best_V, f"GCP_SELECTED:{best_name}({len(fit_gcps)}_FIT,{len(validate_gcps)}_VAL)", (round(float(med_shift[0]), 3), round(float(med_shift[1]), 3)), best_bisect


def _solve_coarse_evidence_shift(
    mesh: SharedPlanarMesh,
    accepted_evidence: Sequence[WmsEvidenceSegment],
    cfg: SolverConfig,
) -> tuple[np.ndarray, float, str]:
    """Compute village-independent coarse shift centered strictly at (0, 0) via 4-bin orientation chamfer."""
    if len(accepted_evidence) < cfg.min_evidence_segments or len(mesh.seg_u) == 0:
        return np.zeros(2, dtype=np.float64), 0.0, "INSUFFICIENT_EVIDENCE_FROZEN"

    # Build 4 orientation-binned 2.0 m/px scalar field covering village bbox + 140m margin
    px_res = 2.0
    pad_m = cfg.max_coarse_shift_m + 20.0
    min_x = float(mesh.V0[:, 0].min()) - pad_m
    max_x = float(mesh.V0[:, 0].max()) + pad_m
    min_y = float(mesh.V0[:, 1].min()) - pad_m
    max_y = float(mesh.V0[:, 1].max()) + pad_m
    span_x = max_x - min_x
    span_y = max_y - min_y
    scale_adj = max(1.0, max(span_x, span_y) / (1500.0 * px_res))
    px_res *= scale_adj
    W_g = max(32, int(math.ceil(span_x / px_res)) + 1)
    H_g = max(32, int(math.ceil(span_y / px_res)) + 1)

    grid = np.zeros((4, H_g, W_g), dtype=np.float32)
    angles_bin = np.array([0.0, math.pi / 4.0, math.pi / 2.0, 3.0 * math.pi / 4.0], dtype=np.float64)

    for seg in accepted_evidence:
        bw = _BASE_EVIDENCE_WEIGHTS.get(seg.evidence_class, 0.4) * float(seg.confidence)
        if bw <= 0.0:
            continue
        coords = list(seg.geom_utm.coords)
        for i in range(len(coords) - 1):
            x0, y0 = float(coords[i][0]), float(coords[i][1])
            x1, y1 = float(coords[i + 1][0]), float(coords[i + 1][1])
            dx, dy = x1 - x0, y1 - y0
            seg_len = math.hypot(dx, dy)
            if seg_len < 1.0:
                continue
            ang = math.atan2(dy, dx) % math.pi
            b_weights = np.cos(ang - angles_bin) ** 2
            n_s = max(2, int(math.ceil(seg_len / (px_res * 0.7))) + 1)
            ts = np.linspace(0.0, 1.0, n_s)
            xs = np.rint((x0 + ts * dx - min_x) / px_res).astype(np.int32)
            ys = np.rint((max_y - (y0 + ts * dy)) / px_res).astype(np.int32)
            ok = (xs >= 0) & (xs < W_g) & (ys >= 0) & (ys < H_g)
            if np.any(ok):
                for bi in range(4):
                    if b_weights[bi] > 0.15:
                        grid[bi, ys[ok], xs[ok]] = np.maximum(grid[bi, ys[ok], xs[ok]], float(bw * b_weights[bi]))

    # Stratified sample midpoints along planar segments (capped cleanly for <= 20ms grid search)
    mids = 0.5 * (mesh.V0[mesh.seg_u] + mesh.V0[mesh.seg_v])
    tang = mesh.V0[mesh.seg_v] - mesh.V0[mesh.seg_u]
    tlen = np.maximum(np.hypot(tang[:, 0], tang[:, 1]), 1e-6)
    seg_ang = np.arctan2(tang[:, 1], tang[:, 0]) % math.pi
    seg_w = np.where(
        mesh.is_corridor[mesh.seg_u] | mesh.is_corridor[mesh.seg_v],
        2.0,
        np.where(mesh.is_junction[mesh.seg_u] | mesh.is_junction[mesh.seg_v], 1.5, 1.0),
    ) * np.minimum(tlen / 20.0, 1.5)

    step = max(1, len(mids) // 1200)
    smids = mids[::step]
    sangs = seg_ang[::step]
    sws = seg_w[::step]
    sbins = np.cos(sangs[:, None] - angles_bin[None, :]) ** 2  # (M, 4)

    sigma_c = max(1.2, 8.5 / px_res)
    f_c = np.stack([gaussian_filter(grid[bi], sigma=sigma_c) for bi in range(4)], axis=0)
    gx, gy = np.meshgrid(
        np.arange(-int(cfg.max_coarse_shift_m), int(cfg.max_coarse_shift_m) + 1, int(cfg.coarse_grid_step_m)),
        np.arange(-int(cfg.max_coarse_shift_m), int(cfg.max_coarse_shift_m) + 1, int(cfg.coarse_grid_step_m)),
    )
    dxs = gx.ravel().astype(np.float64)
    dys = gy.ravel().astype(np.float64)

    scores = np.empty(len(dxs), dtype=np.float64)
    chunk_s = 128
    for gi0 in range(0, len(dxs), chunk_s):
        dx_c = dxs[gi0 : gi0 + chunk_s]
        dy_c = dys[gi0 : gi0 + chunk_s]
        px = np.clip(np.rint((smids[None, :, 0] + dx_c[:, None] - min_x) / px_res).astype(np.int32), 0, W_g - 1)
        py = np.clip(np.rint((max_y - (smids[None, :, 1] + dy_c[:, None])) / px_res).astype(np.int32), 0, H_g - 1)
        vals = np.einsum("bmj,mj->bm", f_c[:, py, px].transpose(1, 2, 0), sbins)
        priors = 0.012 * (dx_c ** 2 + dy_c ** 2) / (cfg.max_coarse_shift_m ** 2)
        scores[gi0 : gi0 + chunk_s] = np.mean(vals * sws[None, :], axis=1) - priors

    bi0 = int(np.argmax(scores))
    dx0, dy0 = float(dxs[bi0]), float(dys[bi0])
    med_s = float(np.median(scores))
    mad_s = float(np.median(np.abs(scores - med_s))) + 1e-6
    snr = round((float(scores[bi0]) - med_s) / mad_s, 3)

    if snr < cfg.coarse_snr_min:
        return np.zeros(2, dtype=np.float64), snr, f"EVIDENCE_LOW_SNR({snr:.2f})_LOCAL_SNAP_ONLY"

    # Fine 1.5m refinement around (dx0, dy0)
    sigma_f = max(0.9, 3.8 / px_res)
    f_f = np.stack([gaussian_filter(grid[bi], sigma=sigma_f) for bi in range(4)], axis=0)
    fgx, fgy = np.meshgrid(np.arange(dx0 - 9.0, dx0 + 9.5, 1.5), np.arange(dy0 - 9.0, dy0 + 9.5, 1.5))
    fdxs, fdys = fgx.ravel().astype(np.float64), fgy.ravel().astype(np.float64)
    px_f = np.clip(np.rint((smids[None, :, 0] + fdxs[:, None] - min_x) / px_res).astype(np.int32), 0, W_g - 1)
    py_f = np.clip(np.rint((max_y - (smids[None, :, 1] + fdys[:, None])) / px_res).astype(np.int32), 0, H_g - 1)
    vals_f = np.einsum("bmj,mj->bm", f_f[:, py_f, px_f].transpose(1, 2, 0), sbins)
    priors_f = 0.012 * (fdxs ** 2 + fdys ** 2) / (cfg.max_coarse_shift_m ** 2)
    fscores = np.mean(vals_f * sws[None, :], axis=1) - priors_f
    fbi = int(np.argmax(fscores))
    best_xy = (float(fdxs[fbi]), float(fdys[fbi]))

    return np.array(best_xy, dtype=np.float64), snr, f"EVIDENCE_COARSE_SHIFT(snr={snr:.2f})"


def _build_evidence_point_index(
    accepted_evidence: Sequence[WmsEvidenceSegment],
    *,
    step_m: float = 4.0,
) -> tuple[cKDTree | None, np.ndarray, np.ndarray, np.ndarray]:
    """Build dense vectorized oriented point index from accepted evidence polylines."""
    pts: list[tuple[float, float]] = []
    tangents: list[tuple[float, float]] = []
    weights: list[float] = []

    for seg in accepted_evidence:
        base_w = _BASE_EVIDENCE_WEIGHTS.get(seg.evidence_class, 0.35) * float(seg.confidence)
        if base_w <= 0.0:
            continue
        coords = list(seg.geom_utm.coords)
        for i in range(len(coords) - 1):
            x0, y0 = float(coords[i][0]), float(coords[i][1])
            x1, y1 = float(coords[i + 1][0]), float(coords[i + 1][1])
            dx, dy = x1 - x0, y1 - y0
            L = math.hypot(dx, dy)
            if L < 0.5:
                continue
            tx, ty = dx / L, dy / L
            n = max(2, int(math.ceil(L / step_m)) + 1)
            for t in np.linspace(0.0, 1.0, n):
                pts.append((x0 + float(t) * dx, y0 + float(t) * dy))
                tangents.append((tx, ty))
                weights.append(base_w)

    if not pts:
        return None, np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0)
    pt_arr = np.asarray(pts, dtype=np.float64)
    return cKDTree(pt_arr), pt_arr, np.asarray(tangents, dtype=np.float64), np.asarray(weights, dtype=np.float64)


def _run_diffeomorphic_huber_snap(
    mesh: SharedPlanarMesh,
    V_macro: np.ndarray,
    accepted_evidence: Sequence[WmsEvidenceSegment],
    fit_gcps: Sequence[GcpConstraint],
    cfg: SolverConfig,
) -> tuple[np.ndarray, int]:
    """Run barrier-guarded Huber elastic alignment with anti-pinch corridor protection."""
    n_v = len(mesh.V0)
    if n_v == 0:
        return V_macro.copy(), 0

    ev_tree, ev_pts, ev_tang, ev_w = _build_evidence_point_index(accepted_evidence)
    if ev_tree is None and not fit_gcps:
        return V_macro.copy(), 0

    # Match FIT GCPs onto nearest mesh vertices cleanly (never matching AUDIT/VALIDATE!)
    gcp_v_idxs: list[int] = []
    gcp_tgts: list[tuple[float, float]] = []
    gcp_weights: list[float] = []
    gcp_hard_acc: list[float | None] = []
    if fit_gcps:
        vtree = cKDTree(mesh.V0)
        for g in fit_gcps:
            d, vi = vtree.query([g.orig_x, g.orig_y], distance_upper_bound=20.0)
            if math.isfinite(d) and int(vi) < n_v:
                gcp_v_idxs.append(int(vi))
                gcp_tgts.append((float(g.target_x), float(g.target_y)))
                is_srv = g.source in SURVEY_GRADE_SOURCES
                w_g = (4.0 if is_srv else 0.85) * float(g.confidence) / max(float(g.horizontal_accuracy_m), 0.25)
                gcp_weights.append(min(6.0, w_g))
                gcp_hard_acc.append(float(g.horizontal_accuracy_m) if g.constraint_tier == "HARD" and is_srv else None)

    V = V_macro.copy()
    V_safe = V_macro.copy()
    total_bisections = 0

    is_gcp_regime = len(fit_gcps) >= 3
    eff_anchor = (cfg.anchor_weight * 1.4) if is_gcp_regime else cfg.anchor_weight
    eff_max_snap = cfg.gcp_local_snap_m if is_gcp_regime else cfg.max_local_snap_m
    eff_area_tol = cfg.gcp_area_soft_tol_ratio if is_gcp_regime else cfg.area_soft_tol_ratio
    eff_area_gain = (0.8 * cfg.area_preserve_gain) if is_gcp_regime else cfg.area_preserve_gain

    v_mult = np.where(mesh.is_junction, cfg.junction_boost, 1.0)
    v_mult = np.where(mesh.is_corridor, v_mult * cfg.corridor_boost, v_mult)
    v_mult = np.where(mesh.is_conflict_seam, v_mult * cfg.seam_quarantine_damping, v_mult)
    anchor_arr = np.where(mesh.is_conflict_seam, eff_anchor * 5.0, eff_anchor)

    # Length-normalized edge stiffness + minimum incident edge length for CFL foldover prevention
    v_min_elen = np.full(n_v, 100.0, dtype=np.float64)
    if len(mesh.seg_u) > 0:
        edge_stiff = np.clip(28.0 / np.maximum(mesh.seg_len0, 4.0), 0.75, 4.5)
        stiff_sum = np.zeros(n_v, dtype=np.float64)
        np.add.at(stiff_sum, mesh.seg_u, edge_stiff)
        np.add.at(stiff_sum, mesh.seg_v, edge_stiff)
        stiff_sum = np.maximum(stiff_sum, 1.0)
        np.minimum.at(v_min_elen, mesh.seg_u, mesh.seg_len0)
        np.minimum.at(v_min_elen, mesh.seg_v, mesh.seg_len0)
    else:
        edge_stiff = np.zeros(0, dtype=np.float64)
        stiff_sum = np.ones(n_v, dtype=np.float64)
    v_step_cap = np.clip(0.35 * v_min_elen, 0.35, 2.5)

    # Flattened face ring vertex tables for fast vectorized per-iteration area preservation
    face_v_flat = np.concatenate(mesh.face_ext_idxs) if mesh.face_ext_idxs else np.zeros(0, dtype=np.int32)
    face_id_flat = np.concatenate(
        [np.full(len(e), fi, dtype=np.int32) for fi, e in enumerate(mesh.face_ext_idxs)]
    ) if mesh.face_ext_idxs else np.zeros(0, dtype=np.int32)
    face_v_next = np.concatenate(
        [np.roll(e, -1) for e in mesh.face_ext_idxs]
    ) if mesh.face_ext_idxs else np.zeros(0, dtype=np.int32)
    n_faces = len(mesh.face_ext_idxs)
    face_v_cnt = np.array([max(len(e), 1) for e in mesh.face_ext_idxs], dtype=np.float64) if n_faces else np.zeros(0)
    face_a0 = np.maximum(mesh.face_orig_areas, 1.0)
    v_face_deg = np.bincount(face_v_flat, minlength=n_v).astype(np.float64)
    v_face_deg = np.maximum(v_face_deg, 1.0)

    k_nbrs = min(6, len(ev_pts)) if ev_pts is not None and len(ev_pts) > 0 else 0

    for sigma_m, n_iter in zip(cfg.anneal_sigmas_m, cfg.anneal_iters):
        search_r = min(30.0, 2.4 * sigma_m)
        inv_2sig2 = 1.0 / (2.0 * sigma_m * sigma_m)

        for it in range(n_iter):
            force_ev = np.zeros_like(V)
            if ev_tree is not None and k_nbrs > 0:
                ds, idxs = ev_tree.query(V, k=k_nbrs, distance_upper_bound=search_r)
                if k_nbrs == 1:
                    ds = ds[:, None]
                    idxs = idxs[:, None]

                valid = np.isfinite(ds) & (idxs < len(ev_pts))
                safe_idx = np.where(valid, idxs, 0)
                cand_pts = ev_pts[safe_idx]  # (N_v, k, 2)
                cand_tang = ev_tang[safe_idx]  # (N_v, k, 2)
                cand_w = ev_w[safe_idx]  # (N_v, k)

                dot1 = np.abs(cand_tang[:, :, 0] * mesh.v_t1[:, None, 0] + cand_tang[:, :, 1] * mesh.v_t1[:, None, 1])
                dot2 = np.where(
                    mesh.v_has_t2[:, None],
                    np.abs(cand_tang[:, :, 0] * mesh.v_t2[:, None, 0] + cand_tang[:, :, 1] * mesh.v_t2[:, None, 1]),
                    0.0,
                )
                best_dot = np.maximum(dot1, dot2)
                compat = valid & (best_dot >= cfg.min_tangent_cos)

                diff = cand_pts - V[:, None, :]
                along = diff[:, :, 0] * cand_tang[:, :, 0] + diff[:, :, 1] * cand_tang[:, :, 1]
                diff_perp = diff - along[:, :, None] * cand_tang
                d_perp2 = diff_perp[:, :, 0] ** 2 + diff_perp[:, :, 1] ** 2

                wk = np.where(compat, cand_w * (best_dot ** 2) * np.exp(-d_perp2 * inv_2sig2), 0.0)
                wsum = wk.sum(axis=1)
                pull = np.sum(diff_perp * wk[:, :, None], axis=1)
                has_pull = wsum > 1e-6
                force_ev[has_pull] = pull[has_pull] / (wsum[has_pull, None] + 0.25)
                force_ev *= v_mult[:, None]

            # FIT GCP spring force
            force_gcp = np.zeros_like(V)
            if gcp_v_idxs:
                for vi, tgt_xy, wg, _ in zip(gcp_v_idxs, gcp_tgts, gcp_weights, gcp_hard_acc):
                    force_gcp[vi] += (np.array(tgt_xy) - V[vi]) * wg

            # Length-normalized Huber elastic smoothness over canonical shared edges
            D = V - V_macro
            force_huber = np.zeros_like(V)
            if len(mesh.seg_u) > 0:
                dd = D[mesh.seg_v] - D[mesh.seg_u]
                dd_norm = np.hypot(dd[:, 0], dd[:, 1])
                we = edge_stiff / np.sqrt(1.0 + (dd_norm / cfg.huber_delta_m) ** 2)
                fe = dd * we[:, None]
                np.add.at(force_huber, mesh.seg_u, fe)
                np.add.at(force_huber, mesh.seg_v, -fe)
                force_huber /= stiff_sum[:, None]

            # Vectorized Face Area Conservation Force (keeps parcels within +/- 5% legal area!)
            force_area = np.zeros_like(V)
            if n_faces > 0:
                p0_f = V[face_v_flat]
                p1_f = V[face_v_next]
                sum_xy = np.zeros((n_faces, 2), dtype=np.float64)
                np.add.at(sum_xy, face_id_flat, p0_f)
                centroids_f = sum_xy / face_v_cnt[:, None]
                c_f = centroids_f[face_id_flat]
                dx0 = p0_f[:, 0] - c_f[:, 0]
                dy0 = p0_f[:, 1] - c_f[:, 1]
                dx1 = p1_f[:, 0] - c_f[:, 0]
                dy1 = p1_f[:, 1] - c_f[:, 1]
                cross_f = 0.5 * (dx0 * dy1 - dx1 * dy0)
                areas_cur = np.zeros(n_faces, dtype=np.float64)
                np.add.at(areas_cur, face_id_flat, cross_f)
                rel_a_err = (areas_cur - face_a0) / face_a0
                over_tol = np.abs(rel_a_err) > eff_area_tol
                if np.any(over_tol):
                    corr_mag = np.where(
                        over_tol,
                        -np.sign(rel_a_err) * np.minimum(0.32, eff_area_gain * (np.abs(rel_a_err) - eff_area_tol)),
                        0.0,
                    )
                    radial_push = (p0_f - c_f) * corr_mag[face_id_flat, None]
                    np.add.at(force_area, face_v_flat, radial_push)
                    force_area /= v_face_deg[:, None]

            # Anti-pinch corridor width coupling: decouples rigid translation from differential collapse
            force_pinch = np.zeros_like(V)
            if len(mesh.cp_va) > 0:
                vec_cp = V[mesh.cp_vb] - V[mesh.cp_va]
                d_cp = np.hypot(vec_cp[:, 0], vec_cp[:, 1])
                valid_cp = d_cp > 1e-5
                rel_cp = np.where(valid_cp, (d_cp - mesh.cp_d0) / np.maximum(mesh.cp_d0, 1.0), 0.0)
                lim_cp = np.where(mesh.cp_is_comp, 0.22, 0.28)
                trig_cp = valid_cp & (np.abs(rel_cp) > lim_cp)
                if np.any(trig_cp):
                    u_cp = vec_cp[trig_cp] / d_cp[trig_cp, None]
                    target_d = mesh.cp_d0[trig_cp] * (1.0 + np.sign(rel_cp[trig_cp]) * lim_cp[trig_cp])
                    excess = (d_cp[trig_cp] - target_d) * 0.45
                    corr_v = u_cp * excess[:, None]
                    np.add.at(force_pinch, mesh.cp_va[trig_cp], corr_v)
                    np.add.at(force_pinch, mesh.cp_vb[trig_cp], -corr_v)

            step = (
                cfg.step_lr * (force_ev + force_gcp + force_pinch)
                + cfg.huber_weight * force_huber
                + 0.48 * force_area
                - anchor_arr[:, None] * D
            )
            # CFL edge-aware step limiter prevents tiny edge segments from crossing past neighbors
            step_norm = np.hypot(step[:, 0], step[:, 1])
            over_s = step_norm > v_step_cap
            if np.any(over_s):
                step[over_s] *= (v_step_cap[over_s, None] / step_norm[over_s, None])

            V_prop = V + step
            # Clamp HARD RTK survey tolerances if specified
            for vi, tgt_xy, _, h_acc in zip(gcp_v_idxs, gcp_tgts, gcp_weights, gcp_hard_acc):
                if h_acc is not None:
                    err_v = V_prop[vi] - np.array(tgt_xy)
                    en = float(math.hypot(err_v[0], err_v[1]))
                    if en > h_acc:
                        V_prop[vi] = np.array(tgt_xy) + err_v * (h_acc / en)

            # Respect max local snap trust radius from macro shift
            delta_tot = V_prop - V_macro
            dn = np.hypot(delta_tot[:, 0], delta_tot[:, 1])
            over_l = dn > eff_max_snap
            if np.any(over_l):
                V_prop[over_l] = V_macro[over_l] + delta_tot[over_l] * (eff_max_snap / dn[over_l, None])

            # Check diffeomorphic barrier cleanly at end of each scale + intermediate half-scale
            eff_max_ratio = 2.40 if is_gcp_regime else 1.38
            eff_min_ratio = 0.35 if is_gcp_regime else 0.55
            if (it == n_iter // 2) or (it == n_iter - 1):
                V, b_cnt = _apply_barrier_bisection(
                    V_safe,
                    V_prop,
                    mesh,
                    check_crossings=True,
                    max_rounds=4,
                    min_rel_area_ratio=eff_min_ratio,
                    max_rel_area_ratio=eff_max_ratio,
                )
                total_bisections += b_cnt
                V_safe = V.copy()
            else:
                V = V_prop

    eff_max_ratio = 2.40 if is_gcp_regime else 1.38
    eff_min_ratio = 0.35 if is_gcp_regime else 0.55
    # Ultimate clean verification against V_safe
    V_final, b_fin = _apply_barrier_bisection(
        V_safe,
        V,
        mesh,
        check_crossings=True,
        max_rounds=4,
        min_rel_area_ratio=eff_min_ratio,
        max_rel_area_ratio=eff_max_ratio,
    )
    return V_final, total_bisections + b_fin


def _post_convergence_straightening(
    V: np.ndarray,
    mesh: SharedPlanarMesh,
    protected_vids: set[int],
    *,
    tol_m: float = 1.25,
) -> tuple[np.ndarray, int]:
    """Post-convergence collinear straightening (tol <= 1.25m) protecting junctions, corridors & GCPs."""
    if len(mesh.edge_paths) == 0 or tol_m <= 0.0:
        return V, 0

    V_out = V.copy()
    moved_count = 0
    for path, is_perim, is_corr in zip(mesh.edge_paths, mesh.edge_is_perimeter, mesh.edge_is_corridor):
        if len(path) < 3 or is_perim or is_corr:
            continue
        p0 = V_out[int(path[0])]
        p1 = V_out[int(path[-1])]
        dx, dy = float(p1[0] - p0[0]), float(p1[1] - p0[1])
        chord_len = math.hypot(dx, dy)
        if chord_len < 5.0:
            continue
        ux, uy = dx / chord_len, dy / chord_len
        nx, ny = -uy, ux

        candidates: list[tuple[int, np.ndarray]] = []
        for vi in path[1:-1].tolist():
            if mesh.is_junction[vi] or mesh.is_perimeter[vi] or mesh.is_corridor[vi] or mesh.is_conflict_seam[vi] or vi in protected_vids:
                continue
            pv = V_out[vi]
            off_perp = (pv[0] - p0[0]) * nx + (pv[1] - p0[1]) * ny
            if abs(off_perp) <= tol_m and abs(off_perp) > 0.02:
                proj = ((pv[0] - p0[0]) * ux + (pv[1] - p0[1]) * uy)
                if 0.0 < proj < chord_len:
                    candidates.append((vi, np.array([p0[0] + proj * ux, p0[1] + proj * uy], dtype=np.float64)))

        if candidates:
            V_trial = V_out.copy()
            for vi, new_xy in candidates:
                V_trial[vi] = new_xy
            ok, _, _ = evaluate_mesh_diffeomorphism(
                V_trial,
                mesh.face_ext_idxs,
                mesh.face_hole_idxs,
                mesh.face_orig_areas,
                mesh.edge_paths,
                mesh.edge_endpoints,
                min_rel_area_ratio=0.40,
                max_rel_area_ratio=1.60,
                check_edge_crossings=False,
            )
            if ok:
                V_out = V_trial
                moved_count += len(candidates)

    if moved_count > 0:
        V_out, _ = _apply_barrier_bisection(
            V,
            V_out,
            mesh,
            check_crossings=True,
            max_rounds=3,
            min_rel_area_ratio=0.40,
            max_rel_area_ratio=1.60,
        )
    return V_out, moved_count


def _reconstruct_parcel_diffs(
    dataset: RawVillageDataset,
    mesh: SharedPlanarMesh,
    V_final: np.ndarray,
    *,
    was_frozen: bool,
) -> list[CandidateParcelDiff]:
    """Reconstruct exact candidate polygons from unified planar faces cleanly."""
    to_wgs84 = Transformer.from_crs(dataset.resolved_metric_epsg, 4326, always_xy=True)

    # Rebuild deformed planar face polygons once
    cand_faces: list[Polygon] = []
    for fi, ext_idx in enumerate(mesh.face_ext_idxs):
        ext_coords = [(float(V_final[vi, 0]), float(V_final[vi, 1])) for vi in ext_idx]
        ext_coords.append(ext_coords[0])
        holes = []
        for h_idx in mesh.face_hole_idxs[fi]:
            hc = [(float(V_final[vi, 0]), float(V_final[vi, 1])) for vi in h_idx]
            hc.append(hc[0])
            holes.append(hc)
        cand_faces.append(orient(Polygon(ext_coords, holes if holes else None), sign=1.0))

    raw_disp_v = np.hypot(V_final[:, 0] - mesh.V0[:, 0], V_final[:, 1] - mesh.V0[:, 1]) if len(mesh.V0) else np.zeros(1)
    diffs: list[CandidateParcelDiff] = []

    for p in dataset.parcels:
        fids = mesh.parcel_to_face_ids.get(p.parcel_id, ())
        frozen_p = was_frozen or (len(fids) == 0)
        if not fids:
            cand_utm = shapely_wkb.loads(p.geom_utm.wkb)
            max_v_s = 0.0
        else:
            p_faces = [cand_faces[fid] for fid in fids]
            cand_utm = p_faces[0] if len(p_faces) == 1 else unary_union(p_faces)
            p_vids: set[int] = set()
            for fid in fids:
                p_vids.update(int(x) for x in mesh.face_ext_idxs[fid])
            max_v_s = float(np.max(raw_disp_v[list(p_vids)])) if p_vids else 0.0

        cand_wgs = shapely.transform(
            cand_utm,
            lambda coords: np.column_stack(to_wgs84.transform(coords[:, 0], coords[:, 1])),
        )
        raw_area = float(p.measured_area_sqm)
        cand_area = float(cand_utm.area)
        area_pct = ((cand_area - raw_area) / max(raw_area, 1e-4)) * 100.0
        raw_perim = float(p.perimeter_m)
        cand_perim = float(cand_utm.length)
        perim_pct = ((cand_perim - raw_perim) / max(raw_perim, 1e-4)) * 100.0
        c_shift = float(p.geom_utm.centroid.distance(cand_utm.centroid))
        cand_hash = hashlib.sha256(cand_wgs.wkb).hexdigest()

        diffs.append(
            CandidateParcelDiff(
                parcel_id=p.parcel_id,
                gat_no=p.gat_no,
                raw_geom_version_id=p.geom_version_id,
                raw_source_hash=p.source_hash,
                raw_area_sqm=round(raw_area, 4),
                candidate_area_sqm=round(cand_area, 4),
                area_change_pct=round(area_pct, 4),
                raw_perimeter_m=round(raw_perim, 4),
                candidate_perimeter_m=round(cand_perim, 4),
                perimeter_change_pct=round(perim_pct, 4),
                centroid_shift_m=round(c_shift, 3),
                max_vertex_shift_m=round(max_v_s, 3),
                is_valid_after=bool(cand_utm.is_valid and not cand_utm.is_empty),
                is_frozen_unresolved=frozen_p,
                is_displacement_outlier=abs(area_pct) > 5.0,
                candidate_geom_utm=cand_utm,
                candidate_geom_wgs84=cand_wgs,
                candidate_hash=cand_hash,
            )
        )

    return diffs


def solve_shared_vertex_alignment(
    dataset: RawVillageDataset,
    *,
    evidence_segments: Sequence[WmsEvidenceSegment] = (),
    wms_polygons: Sequence[WmsRecoveredPolygonRef] = (),
    gcps: Sequence[GcpConstraint] = (),
    raw_graph: VillagePlanarGraph | None = None,
    conflict_seam_geoms: Sequence[BaseGeometry] = (),
    quarantined_conflict_seam_count: int = 0,
    pending_seam_count: int = 0,
    imagery_residual_uncertainty_m: float = 0.0,
    config: SolverConfig | None = None,
) -> VillageAlignmentResult:
    """Solve constrained diffeomorphic candidate alignment cleanly for one village."""
    t0 = time.perf_counter()
    cfg = config or SolverConfig()

    # 1. Phase 4 shared topology & diagnostics
    graph = raw_graph or build_village_planar_graph(dataset)
    adj = build_village_adjacency(graph, AdjacencyConfig())
    sliv_inputs = [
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
    topo_rep = detect_topology_issues(
        sliv_inputs,
        graph,
        adj,
        config=TopologyDetectionConfig(),
    )
    sliv_rep = detect_slivers(
        sliv_inputs,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        adjacency=adj,
        topology_report=topo_rep,
        config=SliverDetectorConfig(),
    )
    corridor_pids = {
        s.parcel_id
        for s in sliv_rep.parcel_profiles
        if s.sliver_class == "ELONGATED_CORRIDOR_PARCEL" or "ROAD" in s.gat_no.upper()
    }
    comp_sep_pairs = [
        (c.parcel_ids[0], topo_rep.component_separations[c.nearest_component_index - 1].parcel_ids[0], c.min_separation_m)
        for c in topo_rep.component_separations
        if c.separation_category == "LEGITIMATE_CORRIDOR_SEPARATION"
        and c.parcel_ids
        and 1 <= c.nearest_component_index <= len(topo_rep.component_separations)
        and topo_rep.component_separations[c.nearest_component_index - 1].parcel_ids
    ]

    # 2. Local point-wise WMS corridor width filtering + review-only uncertainty exclusions
    filtered_ev = filter_wms_evidence_by_local_width(
        evidence_segments,
        wms_polygons,
        max_valid_corridor_width_m=cfg.max_valid_corridor_width_m,
        min_calibration_confidence=cfg.min_wms_calibration_confidence,
    )
    accepted_ev = filtered_ev.accepted_segments
    corr_lines = [
        e.geom_utm for e in accepted_ev if "ROAD" in e.evidence_class or "CANAL" in e.evidence_class
    ]

    mesh = extract_shared_planar_mesh(
        dataset,
        graph,
        corridor_parcel_ids=corridor_pids,
        conflict_seam_geoms=conflict_seam_geoms,
        component_separation_pairs=comp_sep_pairs,
        corridor_evidence_geoms=corr_lines,
    )

    # 3. Strict holdout split partitioning (AUDIT strictly unseen by solver and selector!)
    fit_gcps = [g for g in gcps if g.split_role == "FIT"]
    val_gcps = [g for g in gcps if g.split_role == "VALIDATE"]
    audit_gcps = [g for g in gcps if g.split_role == "AUDIT"]

    was_frozen = False
    bisections = 0
    straightened = 0

    if len(fit_gcps) >= 3:
        V_macro, macro_mode, coarse_shift_t, b_m = _fit_and_select_gcp_macro_transform(mesh, fit_gcps, val_gcps, cfg)
        bisections += b_m
        coarse_snr = 99.0
    else:
        coarse_vec, coarse_snr, macro_mode = _solve_coarse_evidence_shift(mesh, accepted_ev, cfg)
        coarse_shift_t = (round(float(coarse_vec[0]), 3), round(float(coarse_vec[1]), 3))
        if macro_mode == "INSUFFICIENT_EVIDENCE_FROZEN":
            V_macro = mesh.V0.copy()
            was_frozen = True
        else:
            V_macro = mesh.V0 + coarse_vec

    # 4. Stage B + Stage C (skip if frozen due to zero reliable evidence)
    if was_frozen or len(mesh.V0) == 0:
        V_final = mesh.V0.copy()
    else:
        V_snapped, b_s = _run_diffeomorphic_huber_snap(mesh, V_macro, accepted_ev, fit_gcps, cfg)
        bisections += b_s

        protected_vids: set[int] = set()
        if fit_gcps and len(mesh.V0) > 0:
            vtree = cKDTree(mesh.V0)
            for g in fit_gcps:
                d, vi = vtree.query([g.orig_x, g.orig_y], distance_upper_bound=20.0)
                if math.isfinite(d):
                    protected_vids.add(int(vi))

        V_final, straightened = _post_convergence_straightening(
            V_snapped,
            mesh,
            protected_vids,
            tol_m=cfg.straighten_tolerance_m,
        )

    # 5. Reconstruct parcel polygons + rebuild candidate planar graph for exact 10-D validation
    diffs = _reconstruct_parcel_diffs(dataset, mesh, V_final, was_frozen=was_frozen)
    from app.gis.planar_graph import PlanarGraphParcelInput

    cand_pg_inputs = [
        PlanarGraphParcelInput(
            parcel_id=d.parcel_id,
            gat_no=d.gat_no,
            geom_utm=d.candidate_geom_utm,
            parcel_kind="SQLITE_GAT",
            geom_version_id=d.raw_geom_version_id,
            source_hash=d.candidate_hash,
        )
        for d in diffs
    ]
    cand_graph = build_planar_graph(
        cand_pg_inputs,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        config=PlanarGraphConfig(),
    )

    val_report = validate_candidate_village_alignment(
        dataset,
        raw_graph=graph,
        candidate_diffs=diffs,
        candidate_graph=cand_graph,
        V0=mesh.V0,
        V_final=V_final,
        is_perimeter_mask=mesh.is_perimeter,
        is_conflict_seam_mask=mesh.is_conflict_seam,
        accepted_evidence=accepted_ev,
        corridor_stats=filtered_ev.corridor_stats,
        audit_gcps=audit_gcps,
        fit_gcp_count=len(fit_gcps),
        validate_gcp_count=len(val_gcps),
        quarantined_conflict_seam_count=quarantined_conflict_seam_count,
        pending_seam_count=pending_seam_count,
        imagery_residual_uncertainty_m=imagery_residual_uncertainty_m,
        solver_version=cfg.solver_version,
    )

    cfg_hash = cfg.config_hash()
    run_payload = (
        f"{cfg.solver_version}|{cfg_hash}|{dataset.village_code}|{graph.graph_hash}|"
        f"{len(fit_gcps)}:{len(val_gcps)}:{len(accepted_ev)}:{val_report.report_hash}"
    )
    run_hash = hashlib.sha256(run_payload.encode("utf-8")).hexdigest()
    rt = round(time.perf_counter() - t0, 3)

    return VillageAlignmentResult(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        solver_version=cfg.solver_version,
        config_hash=cfg_hash,
        run_hash=run_hash,
        macro_model_selected=macro_mode,
        coarse_shift_m=coarse_shift_t,
        coarse_snr=coarse_snr,
        was_frozen_unresolved=was_frozen,
        barrier_bisections_triggered=bisections,
        straightened_vertices_count=straightened,
        fit_gcp_count=len(fit_gcps),
        validate_gcp_count=len(val_gcps),
        audit_gcp_count=len(audit_gcps),
        runtime_sec=rt,
        V0=mesh.V0,
        V_final=V_final,
        candidate_diffs=tuple(diffs),
        validation_report=val_report,
    )


def load_village_alignment_inputs(
    session: Session,
    dataset: RawVillageDataset,
) -> tuple[
    tuple[WmsEvidenceSegment, ...],
    tuple[WmsRecoveredPolygonRef, ...],
    tuple[GcpConstraint, ...],
    tuple[BaseGeometry, ...],
    int,
    int,
    float,
]:
    """Load persisted Phase 5.1–5.3 & 4.7 inputs strictly read-only for one village."""
    vid = dataset.village_id
    ev_rows = session.execute(
        text(
            """
            SELECT evidence_id, evidence_class, confidence::float8 AS conf,
                   persistence_score::float8 AS pscore, model_version,
                   ST_AsBinary(geom_utm, 'NDR') AS wkb
            FROM boundary_evidence
            WHERE village_id = :vid
            ORDER BY evidence_id ASC
            """
        ),
        {"vid": vid},
    ).mappings().all()
    ev_list = tuple(
        WmsEvidenceSegment(
            evidence_id=int(r["evidence_id"]),
            evidence_class=str(r["evidence_class"]),
            geom_utm=shapely_wkb.loads(bytes(r["wkb"])),
            confidence=float(r["conf"]),
            persistence_score=float(r["pscore"]) if r["pscore"] is not None else None,
            model_version=r["model_version"],
        )
        for r in ev_rows
    )

    wms_rows = session.execute(
        text(
            """
            SELECT p.parcel_id, p.parcel_kind, pgv.metadata_json, ST_AsBinary(pgv.geom_utm, 'NDR') AS wkb
            FROM parcel_geometry_versions pgv
            JOIN parcels p ON p.parcel_id = pgv.parcel_id
            WHERE p.village_id = :vid AND pgv.stage = 'WMS_RECOVERED'
            ORDER BY p.parcel_id ASC
            """
        ),
        {"vid": vid},
    ).mappings().all()
    wms_polys: list[WmsRecoveredPolygonRef] = []
    for r in wms_rows:
        mj = r["metadata_json"] or {}
        wms_polys.append(
            WmsRecoveredPolygonRef(
                parcel_id=int(r["parcel_id"]),
                parcel_kind=str(r["parcel_kind"]),
                geom_utm=shapely_wkb.loads(bytes(r["wkb"])),
                calibration_confidence=float(mj.get("calibration_confidence", 0.7)),
                mean_width_m=float(mj.get("mean_width_m", 12.0)),
                evidence_class=str(mj.get("evidence_class", "WMS_UNCERTAIN_CORRIDOR")),
            )
        )

    gcp_rows = session.execute(
        text(
            """
            SELECT gcp_id, source, split_role, constraint_tier,
                   horizontal_accuracy_m::float8 AS acc, confidence::float8 AS conf,
                   ST_X(orig_pt_utm) AS ox, ST_Y(orig_pt_utm) AS oy,
                   ST_X(target_pt_utm) AS tx, ST_Y(target_pt_utm) AS ty
            FROM ground_control_points
            WHERE village_id = :vid
            ORDER BY gcp_id ASC
            """
        ),
        {"vid": vid},
    ).mappings().all()
    gcp_list = tuple(
        GcpConstraint(
            gcp_id=int(r["gcp_id"]),
            orig_x=float(r["ox"]),
            orig_y=float(r["oy"]),
            target_x=float(r["tx"]),
            target_y=float(r["ty"]),
            source=str(r["source"]),
            split_role=str(r["split_role"]),
            constraint_tier=str(r["constraint_tier"]),
            horizontal_accuracy_m=float(r["acc"]),
            confidence=float(r["conf"]),
        )
        for r in gcp_rows
    )

    seam_rows = session.execute(
        text(
            """
            SELECT reconciliation_status, ST_AsBinary(shared_geom_utm, 'NDR') AS wkb
            FROM village_seams
            WHERE village_a_id = :vid OR village_b_id = :vid
            """
        ),
        {"vid": vid},
    ).mappings().all()
    conflict_geoms: list[BaseGeometry] = []
    q_cnt = 0
    pend_cnt = 0
    for sr in seam_rows:
        if sr["reconciliation_status"] == "CONFLICT_FLAGGED":
            q_cnt += 1
            if sr["wkb"] is not None:
                conflict_geoms.append(shapely_wkb.loads(bytes(sr["wkb"])))
        else:
            pend_cnt += 1

    # Average imagery cross-provider residual uncertainty near village bounds
    bnds = unary_union([p.geom_wgs84 for p in dataset.parcels]).bounds
    img_res = session.execute(
        text(
            """
            SELECT MAX(registration_residual_m)::float8
            FROM imagery_sources
            WHERE footprint_wgs84 IS NOT NULL
              AND registration_residual_m IS NOT NULL
              AND ST_Intersects(footprint_wgs84, ST_MakeEnvelope(:x0, :y0, :x1, :y1, 4326))
            """
        ),
        {"x0": bnds[0], "y0": bnds[1], "x1": bnds[2], "y1": bnds[3]},
    ).scalar_one_or_none()

    return (
        ev_list,
        tuple(wms_polys),
        gcp_list,
        tuple(conflict_geoms),
        q_cnt,
        pend_cnt,
        float(img_res) if img_res is not None else 0.0,
    )


def _to_multipolygon(geom: BaseGeometry) -> MultiPolygon:
    if isinstance(geom, MultiPolygon):
        return geom
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon) and not g.is_empty and g.area > 0]
    return MultiPolygon(polys) if polys else MultiPolygon([])


def persist_candidate_village_alignment(
    session: Session,
    result: VillageAlignmentResult,
    *,
    config: SolverConfig | None = None,
) -> PersistedCandidateSummary:
    """Persist strictly isolated `CANDIDATE_ALIGNED` geometries & audit trails without overwriting raw or prior candidates."""
    t0 = time.perf_counter()
    cfg = config or SolverConfig()
    vr = result.validation_report

    # 1. Check idempotency across existing CANDIDATE_ALIGNED rows for identical run_hash
    existing_cnt = int(
        session.execute(
            text(
                """
                SELECT COUNT(DISTINCT pgv.parcel_id)
                FROM parcel_geometry_versions pgv
                JOIN parcels p ON p.parcel_id = pgv.parcel_id
                WHERE p.village_id = :vid
                  AND pgv.stage = 'CANDIDATE_ALIGNED'
                  AND pgv.metadata_json->>'solver_run_hash' = :rhash
                """
            ),
            {"vid": result.village_id, "rhash": result.run_hash},
        ).scalar_one()
    )
    if existing_cnt == len(result.candidate_diffs) and len(result.candidate_diffs) > 0:
        cur_ver = int(
            session.execute(
                text(
                    """
                    SELECT MAX(pgv.version_no)
                    FROM parcel_geometry_versions pgv
                    JOIN parcels p ON p.parcel_id = pgv.parcel_id
                    WHERE p.village_id = :vid
                      AND pgv.stage = 'CANDIDATE_ALIGNED'
                      AND pgv.metadata_json->>'solver_run_hash' = :rhash
                    """
                ),
                {"vid": result.village_id, "rhash": result.run_hash},
            ).scalar_one()
            or 1
        )
        existing_val = session.execute(
            text(
                """
                SELECT val_id, job_id::text FROM validation_results
                WHERE village_id = :vid AND parcel_id IS NULL
                ORDER BY val_id DESC LIMIT 1
                """
            ),
            {"vid": result.village_id},
        ).first()
        return PersistedCandidateSummary(
            village_id=result.village_id,
            village_code=result.village_code,
            village_name_en=result.village_name_en,
            job_id=str(existing_val[1]) if existing_val else "",
            val_id=int(existing_val[0]) if existing_val else 0,
            candidate_version_no=cur_ver,
            candidates_inserted=0,
            candidates_reused=existing_cnt,
            reused_existing_run=True,
            run_hash=result.run_hash,
            validation_status=vr.validation_status,
            positional_accuracy_claim=vr.positional_accuracy_claim,
            runtime_sec=round(time.perf_counter() - t0, 3),
        )

    # 2. Ensure AlgorithmConfig exists idempotently
    algo_row = session.execute(
        select(AlgorithmConfig).where(
            AlgorithmConfig.version_tag == ALGO_VERSION_TAG,
            AlgorithmConfig.model_version == cfg.solver_version,
        )
    ).scalar_one_or_none()
    if algo_row is None:
        algo_row = AlgorithmConfig(
            version_tag=ALGO_VERSION_TAG,
            model_version=cfg.solver_version,
            params_json=asdict(cfg),
        )
        session.add(algo_row)
        session.flush()

    now_utc = datetime.now(timezone.utc)
    job = ProcessingJob(
        scope_type="VILLAGE",
        scope_id=result.village_code,
        algorithm_config_id=algo_row.config_id,
        status="SUCCEEDED",
        started_at=now_utc,
        finished_at=now_utc,
        runtime_sec=_dec(result.runtime_sec, 3),
    )
    session.add(job)
    session.flush()

    # Determine next monotonic version_no per parcel (never overwriting existing candidates!)
    pids = [d.parcel_id for d in result.candidate_diffs]
    existing_vers_rows = session.execute(
        text(
            """
            SELECT parcel_id, MAX(version_no) AS max_ver
            FROM parcel_geometry_versions
            WHERE parcel_id = ANY(:pids) AND stage = 'CANDIDATE_ALIGNED'
            GROUP BY parcel_id
            """
        ),
        {"pids": pids},
    ).all()
    max_ver_map = {int(r[0]): int(r[1]) for r in existing_vers_rows}

    already_this_hash = set(
        session.execute(
            text(
                """
                SELECT pgv.parcel_id
                FROM parcel_geometry_versions pgv
                WHERE pgv.parcel_id = ANY(:pids)
                  AND pgv.stage = 'CANDIDATE_ALIGNED'
                  AND pgv.metadata_json->>'solver_run_hash' = :rhash
                """
            ),
            {"pids": pids, "rhash": result.run_hash},
        ).scalars().all()
    )

    inserted = 0
    reused = 0
    ver_used = 1
    bulk_rows: list[dict] = []
    srid = int(result.metric_epsg)

    for d in result.candidate_diffs:
        if d.parcel_id in already_this_hash:
            reused += 1
            continue
        nxt_ver = max_ver_map.get(d.parcel_id, 0) + 1
        ver_used = max(ver_used, nxt_ver)
        mp_wgs = _to_multipolygon(d.candidate_geom_wgs84)
        mp_utm = _to_multipolygon(d.candidate_geom_utm)
        bulk_rows.append(
            {
                "parcel_id": d.parcel_id,
                "job_id": str(job.job_id),
                "stage": "CANDIDATE_ALIGNED",
                "version_no": nxt_ver,
                "wkt_wgs84": mp_wgs.wkt,
                "wkt_utm": mp_utm.wkt,
                "srid": srid,
                "source_dataset": f"ACIS_V6_SOLVER:{result.village_code}",
                "source_feature_id": f"{result.village_code}:gat:{d.gat_no}",
                "source_crs_original": f"EPSG:{srid}",
                "target_utm_epsg": srid,
                "algorithm_version": ALGO_VERSION_TAG,
                "model_version": cfg.solver_version,
                "area_sqm": float(d.candidate_area_sqm),
                "area_change_pct": float(d.area_change_pct),
                "is_valid_geom": bool(d.is_valid_after),
                "validity_reason": "FROZEN_INSUFFICIENT_EVIDENCE" if d.is_frozen_unresolved else None,
                "source_authority": "AI_ALIGNED",
                "source_hash": d.candidate_hash,
                "validation_status": vr.validation_status,
                "review_status": "PENDING",
                "metadata_json": json.dumps(
                    {
                        "solver_run_hash": result.run_hash,
                        "config_hash": result.config_hash,
                        "parent_raw_geom_version_id": d.raw_geom_version_id,
                        "parent_raw_source_hash": d.raw_source_hash,
                        "raw_area_sqm": d.raw_area_sqm,
                        "raw_perimeter_m": d.raw_perimeter_m,
                        "candidate_perimeter_m": d.candidate_perimeter_m,
                        "perimeter_change_pct": d.perimeter_change_pct,
                        "centroid_shift_m": d.centroid_shift_m,
                        "max_vertex_shift_m": d.max_vertex_shift_m,
                        "macro_model": result.macro_model_selected,
                        "coarse_shift_m": list(result.coarse_shift_m),
                        "positional_accuracy_claim": vr.positional_accuracy_claim,
                        "is_displacement_outlier": d.is_displacement_outlier,
                    }
                ),
            }
        )

    if bulk_rows:
        session.execute(
            text(
                """
                INSERT INTO parcel_geometry_versions (
                    parcel_id, job_id, batch_id, stage, version_no, is_current,
                    geom_wgs84, geom_utm, source_dataset, source_feature_id,
                    source_crs_original, target_utm_epsg, algorithm_version, model_version,
                    area_sqm, area_change_pct, is_valid_geom, validity_reason,
                    source_authority, source_hash, validation_status, review_status, metadata_json, created_at
                )
                VALUES (
                    :parcel_id, CAST(:job_id AS uuid), NULL, :stage, :version_no, FALSE,
                    ST_GeomFromText(:wkt_wgs84, 4326), ST_GeomFromText(:wkt_utm, :srid),
                    :source_dataset, :source_feature_id, :source_crs_original, :target_utm_epsg,
                    :algorithm_version, :model_version, :area_sqm, :area_change_pct,
                    :is_valid_geom, :validity_reason, :source_authority, :source_hash,
                    :validation_status, :review_status, CAST(:metadata_json AS jsonb), NOW()
                )
                """
            ),
            bulk_rows,
        )
        inserted = len(bulk_rows)

    # Record village ValidationResult (strict: NULL survey error metrics unless survey_audit_count > 0!)
    val_row = ValidationResult(
        job_id=job.job_id,
        village_id=result.village_id,
        parcel_id=None,
        mean_error_m=_dec(vr.survey_audit_mean_error_m, 3) if vr.survey_audit_count > 0 else None,
        median_error_m=_dec(vr.survey_audit_median_error_m, 3) if vr.survey_audit_count > 0 else None,
        p95_error_m=_dec(vr.survey_audit_p95_error_m, 3) if vr.survey_audit_count > 0 else None,
        max_error_m=_dec(vr.survey_audit_max_error_m, 3) if vr.survey_audit_count > 0 else None,
        indep_check_count=vr.survey_audit_count,
        overlap_count=vr.newly_induced_overlap_count,
        gap_count=vr.newly_induced_gap_count,
        invalid_count=vr.after_invalid_count,
        foldover_count=vr.foldover_count,
        area_change_pct=_dec(vr.village_area_change_pct, 4),
        evidence_conf=_dec(vr.evidence_conf, 4),
        positional_conf=_dec(vr.positional_conf, 4),
        validation_status=vr.validation_status,
    )
    session.add(val_row)
    session.flush()

    session.add(
        AuditLog(
            action="PHASE_5_4_CANDIDATE_ALIGNMENT",
            entity_type="VILLAGE",
            entity_id=result.village_code,
            before_hash=vr.report_hash,
            after_hash=result.run_hash,
            metadata_json={
                "village_name_en": result.village_name_en,
                "solver_version": result.solver_version,
                "config_hash": result.config_hash,
                "macro_model_selected": result.macro_model_selected,
                "coarse_shift_m": list(result.coarse_shift_m),
                "coarse_snr": result.coarse_snr,
                "barrier_bisections_triggered": result.barrier_bisections_triggered,
                "straightened_vertices_count": result.straightened_vertices_count,
                "positional_accuracy_claim": vr.positional_accuracy_claim,
                "validation_status": vr.validation_status,
                "visual_audit_count": vr.visual_audit_count,
                "visual_audit_median_error_m": vr.visual_audit_median_error_m,
                "visual_audit_p95_error_m": vr.visual_audit_p95_error_m,
                "max_shared_vertex_mismatch_m": vr.max_shared_vertex_mismatch_m,
                "adjacency_preservation_pct": vr.adjacency_preservation_pct,
                "newly_induced_overlap_count": vr.newly_induced_overlap_count,
                "newly_induced_gap_count": vr.newly_induced_gap_count,
                "vertex_disp_median_m": vr.vertex_disp_median_m,
                "vertex_disp_max_m": vr.vertex_disp_max_m,
                "quarantined_conflict_seam_count": vr.quarantined_conflict_seam_count,
                "corridor_wide_void_rejected": vr.corridor_stats.wms_wide_void_rejected,
                "wms_low_cal_quarantined": vr.corridor_stats.wms_low_cal_quarantined,
                "optical_review_only_excluded": vr.corridor_stats.optical_review_only_excluded,
                "candidates_inserted": inserted,
                "candidates_reused": reused,
            },
        )
    )
    session.flush()

    return PersistedCandidateSummary(
        village_id=result.village_id,
        village_code=result.village_code,
        village_name_en=result.village_name_en,
        job_id=str(job.job_id),
        val_id=int(val_row.val_id),
        candidate_version_no=ver_used,
        candidates_inserted=inserted,
        candidates_reused=reused,
        reused_existing_run=False,
        run_hash=result.run_hash,
        validation_status=vr.validation_status,
        positional_accuracy_claim=vr.positional_accuracy_claim,
        runtime_sec=round(time.perf_counter() - t0, 3),
    )
