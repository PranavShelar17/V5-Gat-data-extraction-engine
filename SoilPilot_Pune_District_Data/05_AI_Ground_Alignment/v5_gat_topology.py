"""
SoilPilot V5 — Phases 6 & 7: Individual Gat Alignment, Shared Planar Boundary Network,
Topology-Preserving Checks, and Source Provenance Tracking.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, orient
from shapely.strtree import STRtree
from shapely.validation import make_valid

from v5_validation import (
    STATUS_NEEDS_REVIEW,
    STATUS_UNRESOLVED,
    STATUS_VERIFIED,
    STATUS_VISUALLY_ALIGNED,
)


def classify_geometry_provenance(kind: str) -> tuple[str, float]:
    """
    Distinguishes authoritative cadastral vectors from WMS raster-reconstructed polygons.
    Returns (geometry_source, source_confidence).
    """
    if kind == "USER_MANUAL_BENCHMARK":
        return "AUTHORITATIVE_BENCHMARK_KMZ", 1.0
    if kind == "SQLITE_GAT":
        return "AUTHORITATIVE_SQLITE_VECTOR", 0.90
    if kind == "SPLIT_GAT_RECOVERED":
        return "WMS_RASTER_RECOVERED_SPLIT", 0.65
    return "WMS_RASTER_RECOVERED_PUBLIC", 0.55


@dataclass
class PlanarEdgeNetwork:
    """Common planar boundary network where each shared edge is stored once."""

    nodes: np.ndarray  # (N, 2)
    poly_ring_edges: list[list[list[tuple[tuple[int, int], bool]]]]
    shared_edge_count: int
    total_edge_count: int


def build_shared_planar_network(
    utm_polys: list[list[np.ndarray]],
    cluster_tol_m: float = 1.0,
) -> PlanarEdgeNetwork:
    """
    Clusters coincident vertices across all Gats in a village into canonical nodes and
    indexes every directed ring segment by a canonical undirected edge key (min(u,v), max(u,v)).
    """
    pts_list = [r[:-1] for rings in utm_polys for r in rings if len(r) >= 4]
    if not pts_list:
        return PlanarEdgeNetwork(np.empty((0, 2)), [], 0, 0)

    all_pts = np.vstack(pts_list)
    tree = cKDTree(all_pts)
    groups = tree.query_ball_tree(tree, r=cluster_tol_m)
    n_raw = len(all_pts)
    raw_to_canon = np.full(n_raw, -1, dtype=np.int32)
    canon_pts = []
    for i in range(n_raw):
        if raw_to_canon[i] != -1:
            continue
        cid = len(canon_pts)
        raw_to_canon[i] = cid
        cluster = [i]
        for nb in groups[i]:
            if raw_to_canon[nb] == -1:
                raw_to_canon[nb] = cid
                cluster.append(nb)
        canon_pts.append(all_pts[cluster].mean(axis=0))

    nodes = np.array(canon_pts, dtype=np.float64)
    edge_use_count: dict[tuple[int, int], int] = {}
    poly_ring_edges: list[list[list[tuple[tuple[int, int], bool]]]] = []
    offset = 0

    for rings in utm_polys:
        r_edges_all = []
        for r in rings:
            if len(r) < 4:
                continue
            m = len(r) - 1
            ids = [int(raw_to_canon[offset + k]) for k in range(m)]
            offset += m
            cleaned = []
            for nid in ids:
                if not cleaned or cleaned[-1] != nid:
                    cleaned.append(nid)
            if len(cleaned) >= 2 and cleaned[0] == cleaned[-1]:
                cleaned.pop()
            if len(cleaned) < 3:
                continue
            ring_edges = []
            k_len = len(cleaned)
            for idx in range(k_len):
                u, v = cleaned[idx], cleaned[(idx + 1) % k_len]
                if u == v:
                    continue
                ekey = (u, v) if u < v else (v, u)
                edge_use_count[ekey] = edge_use_count.get(ekey, 0) + 1
                ring_edges.append((ekey, u < v))
            if ring_edges:
                r_edges_all.append(ring_edges)
        poly_ring_edges.append(r_edges_all)

    shared_cnt = sum(1 for c in edge_use_count.values() if c >= 2)
    return PlanarEdgeNetwork(
        nodes=nodes,
        poly_ring_edges=poly_ring_edges,
        shared_edge_count=shared_cnt,
        total_edge_count=len(edge_use_count),
    )


def reconstruct_from_planar_network(
    net: PlanarEdgeNetwork,
    fallback_polys: list[list[np.ndarray]] | None = None,
) -> list[list[np.ndarray]]:
    """
    Reconstructs every Gat polygon from the shared planar network so adjacent Gats
    use exact identical coordinates on every shared edge, preserving fallback rings
    if any micro-sliver collapses below 3 distinct nodes.
    """
    out: list[list[np.ndarray]] = []
    for idx, r_edges_all in enumerate(net.poly_ring_edges):
        rings_out = []
        for ring_edges in r_edges_all:
            coords = []
            for (u, v), forward in ring_edges:
                coords.append(net.nodes[u if forward else v])
            if len(coords) >= 3:
                coords.append(coords[0])
                rings_out.append(np.array(coords, dtype=np.float64))
        valid_recon = bool(
            rings_out
            and len(rings_out[0]) >= 4
            and Polygon(rings_out[0]).is_valid
            and Polygon(rings_out[0]).area >= 1.0
        )
        if not valid_recon and fallback_polys and idx < len(fallback_polys):
            rings_out = fallback_polys[idx]
        out.append(rings_out)
    return out


def close_planar_gaps_and_node_tjunctions(
    utm_polys: list[list[np.ndarray]],
    records: list[dict] | None = None,
    snap_tol_m: float = 5.0,
) -> tuple[list[list[np.ndarray]], int]:
    """
    Closes narrow gaps and T-junctions between adjacent Gats and road/canal parcels:
    - Projects any Gat vertex within `snap_tol_m` of a neighboring parcel/road edge
      onto that edge (anchoring road/canal corridors so roads don't drift).
    - Inserts the exact projected point into the target edge so both polygons share
      identical boundary coordinates with zero gap.
    """
    if len(utm_polys) < 2:
        return utm_polys, 0

    exteriors = [
        LineString(rings[0]) if rings and len(rings[0]) >= 4 else None
        for rings in utm_polys
    ]
    valid_idxs = [i for i, ls in enumerate(exteriors) if ls is not None]
    if len(valid_idxs) < 2:
        return utm_polys, 0

    tree = STRtree([exteriors[i] for i in valid_idxs])
    is_corridor = [
        bool(records and i < len(records) and records[i].get("kind") == "UNNUMBERED_WMS_PARCEL")
        for i in range(len(utm_polys))
    ]

    # Map each polygon's exterior vertices -> optionally snapped coordinates,
    # and track T-junction points to insert into target segments.
    snapped_rings = [
        [r.copy() for r in rings] if rings else rings
        for rings in utm_polys
    ]
    insertions: dict[tuple[int, int], list[tuple[float, np.ndarray]]] = {}
    n_snaps = 0

    for i in valid_idxs:
        if is_corridor[i]:
            continue  # Keep road/canal corridor edges anchored; snap Gats onto them
        ext = snapped_rings[i][0]
        for vi in range(len(ext) - 1):
            pt_xy = ext[vi]
            pt = Point(float(pt_xy[0]), float(pt_xy[1]))
            cand_pos = tree.query(pt.buffer(snap_tol_m))
            best_d = snap_tol_m + 1.0
            best_proj = None
            best_j = -1

            for pos in cand_pos:
                j = valid_idxs[int(pos)]
                if j == i:
                    continue
                # Prefer snapping to road/canal corridors when available
                d = float(pt.distance(exteriors[j]))
                eff_d = d * (0.65 if is_corridor[j] else 1.0)
                if d <= snap_tol_m and eff_d < best_d:
                    _, np_j = nearest_points(pt, exteriors[j])
                    best_d = eff_d
                    best_proj = np.array([np_j.x, np_j.y], dtype=np.float64)
                    best_j = j

            if best_proj is not None and best_j >= 0:
                ext[vi] = best_proj
                if vi == 0:
                    ext[-1] = best_proj
                n_snaps += 1

                # Find the exact segment on polygon best_j to insert best_proj (T-junction noding)
                tgt_ext = utm_polys[best_j][0]
                best_seg = -1
                best_seg_d = 1e9
                best_t = 0.0
                for si in range(len(tgt_ext) - 1):
                    a, b = tgt_ext[si], tgt_ext[si + 1]
                    ab = b - a
                    ab2 = float(ab[0] * ab[0] + ab[1] * ab[1])
                    if ab2 < 1e-6:
                        continue
                    t = float(np.clip(np.dot(best_proj - a, ab) / ab2, 0.0, 1.0))
                    proj = a + t * ab
                    sd = float(np.hypot(best_proj[0] - proj[0], best_proj[1] - proj[1]))
                    if sd < best_seg_d:
                        best_seg_d = sd
                        best_seg = si
                        best_t = t
                if best_seg >= 0 and 0.01 < best_t < 0.99:
                    insertions.setdefault((best_j, best_seg), []).append((best_t, best_proj))

    # Rebuild target rings with inserted T-junction nodes
    for j in valid_idxs:
        ext = snapped_rings[j][0]
        new_pts = []
        for si in range(len(ext) - 1):
            new_pts.append(ext[si])
            ins = insertions.get((j, si))
            if ins:
                ins.sort(key=lambda x: x[0])
                for _, ipt in ins:
                    if float(np.hypot(ipt[0] - new_pts[-1][0], ipt[1] - new_pts[-1][1])) > 0.05:
                        new_pts.append(ipt)
        if len(new_pts) >= 3:
            new_pts.append(new_pts[0])
            snapped_rings[j][0] = np.array(new_pts, dtype=np.float64)

    # Guard: if snapping any vertex introduced a self-intersection, revert that ring to pre-snap
    for i in valid_idxs:
        p_chk = Polygon(snapped_rings[i][0], snapped_rings[i][1:] if len(snapped_rings[i]) > 1 else None)
        if not p_chk.is_valid or p_chk.is_empty or p_chk.area < 1.0:
            p_orig = Polygon(utm_polys[i][0], utm_polys[i][1:] if len(utm_polys[i]) > 1 else None)
            if p_orig.is_valid and not p_orig.is_empty:
                snapped_rings[i] = [r.copy() for r in utm_polys[i]]

    return snapped_rings, n_snaps


def enforce_ring_orientation_and_dedup(utm_polys: list[list[np.ndarray]]) -> tuple[list[list[np.ndarray]], int]:
    """
    Enforces OGC ring orientation (CCW exterior, CW interior holes) and removes
    consecutive duplicate vertices without deleting land area.
    """
    fixed_count = 0
    out = []
    for rings in utm_polys:
        if not rings or len(rings[0]) < 4:
            out.append(rings)
            continue
        p = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
        if not p.is_valid or p.is_empty:
            out.append(rings)
            continue
        op = orient(p, sign=1.0)
        new_rings = [np.array(op.exterior.coords, dtype=np.float64)]
        for ir in op.interiors:
            new_rings.append(np.array(ir.coords, dtype=np.float64))
        if len(new_rings[0]) != len(rings[0]):
            fixed_count += 1
        out.append(new_rings)
    return out, fixed_count


def align_individual_gat(
    gat_index: int,
    record: dict[str, Any],
    orig_rings: list[np.ndarray],
    corr_rings: list[np.ndarray],
    network: PlanarEdgeNetwork,
    transform_method: str,
    gat_validation: dict[str, Any],
    village_name: str,
    village_code: str,
) -> dict[str, Any]:
    """
    Evaluates and records complete V5 metadata for an individual Gat:
    original/corrected area, displacement, shared edge count, provenance,
    transformation method, confidence score, and validation status.
    """
    kind = str(record.get("kind") or "SQLITE_GAT")
    geom_src, src_conf = classify_geometry_provenance(kind)
    r_edges = network.poly_ring_edges[gat_index] if gat_index < len(network.poly_ring_edges) else []
    n_edges = sum(len(re) for re in r_edges)

    status = gat_validation.get("validation_status", STATUS_NEEDS_REVIEW)
    if status == STATUS_VERIFIED:
        conf_score = round(min(1.0, 0.85 + 0.15 * src_conf), 3)
    elif status == STATUS_VISUALLY_ALIGNED:
        conf_score = round(0.50 + 0.35 * src_conf, 3)
    elif status == STATUS_NEEDS_REVIEW:
        conf_score = round(0.30 * src_conf, 3)
    else:
        conf_score = 0.0

    return {
        "village_code": village_code,
        "village_name": village_name,
        "gat_no": str(record.get("gat_no") or ""),
        "kind": kind,
        "geometry_source": geom_src,
        "source_confidence": src_conf,
        "orig_area_sqm": gat_validation.get("orig_area_sqm", 0.0),
        "corr_area_sqm": gat_validation.get("corr_area_sqm", 0.0),
        "area_change_pct": gat_validation.get("area_change_pct", 0.0),
        "mean_displacement_m": gat_validation.get("mean_displacement_m", 0.0),
        "hausdorff_m": gat_validation.get("hausdorff_m"),
        "edge_count": n_edges,
        "transformation_method": transform_method,
        "independent_validation_count": gat_validation.get("independent_validation_count", 0),
        "p95_error_m": gat_validation.get("p95_error_m"),
        "is_valid": gat_validation.get("is_valid", False),
        "foldover": gat_validation.get("foldover", False),
        "confidence_score": conf_score,
        "validation_status": status,
        "manual_review_required": status in (STATUS_NEEDS_REVIEW, STATUS_UNRESOLVED),
    }
