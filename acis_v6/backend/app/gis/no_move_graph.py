"""Isolated NO-MOVE Shared Planar Graph Verifier (Phase 4.1 Foundation).

Implements a deterministic Arc-Node planar graph in metric UTM coordinates:
- Exact GEOS/Shapely noding (`unary_union` + `polygonize`) with ZERO vertex movement.
- Stores both canonical Arc-Node junctions/endpoints (`vertices`) and all exact shape
  vertices along boundary arcs (`shape_vertex_count`, verified `0.0 m` shift).
- Properly evaluates left/right parcel incidence along local sub-segments (even on closed loops).
- Explicitly classifies `PARCEL_FACE`, `OVERLAP_FACE`, and `ENCLOSED_GAP_FACE`.
- Never clips overlaps, never snaps vertices, and never deletes small polygons.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
from typing import Sequence

import numpy as np
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import orient, polygonize, unary_union
from shapely.strtree import STRtree

from app.gis.precision import canonical_coord_key


@dataclass(frozen=True)
class InputParcelGeom:
    """Immutable parcel input in projected metric UTM coordinates."""

    parcel_id: int
    gat_no: str
    geom_utm: BaseGeometry


@dataclass(frozen=True)
class PlanarVertexRecord:
    vertex_id: int
    x: float
    y: float
    degree: int
    is_junction: bool
    incident_parcel_ids: tuple[int, ...]


@dataclass(frozen=True)
class PlanarEdgeRecord:
    edge_id: int
    start_vertex_id: int
    end_vertex_id: int
    geom: LineString
    length_m: float
    left_parcel_ids: tuple[int, ...]
    right_parcel_ids: tuple[int, ...]
    is_shared: bool
    is_dangling: bool
    edge_hash: str


@dataclass(frozen=True)
class PlanarFaceRecord:
    face_id: int
    role: str  # 'PARCEL_FACE' | 'OVERLAP_FACE' | 'ENCLOSED_GAP_FACE'
    covering_parcel_ids: tuple[int, ...]
    geom: Polygon
    area_sqm: float
    perimeter_m: float
    compactness: float


@dataclass(frozen=True)
class NoMovePlanarGraphResult:
    vertices: tuple[PlanarVertexRecord, ...]
    edges: tuple[PlanarEdgeRecord, ...]
    faces: tuple[PlanarFaceRecord, ...]
    shape_vertex_count: int
    dangling_edge_count: int
    component_count: int
    crossing_nodes_count: int
    near_miss_vertex_pairs: int
    max_input_vertex_shift_m: float
    graph_hash: str


def _iter_polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return []


def _extract_linestrings(noded: BaseGeometry) -> list[LineString]:
    if isinstance(noded, LineString):
        return [noded] if len(noded.coords) >= 2 and noded.length > 0 else []
    if hasattr(noded, "geoms"):
        out: list[LineString] = []
        for g in noded.geoms:
            out.extend(_extract_linestrings(g))
        return out
    return []


def _canonicalize_closed_loop(coords: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Rotate a closed loop deterministically to start at its lexicographically smallest vertex."""
    if len(coords) < 4:
        return coords
    ring = coords[:-1]
    min_idx = min(range(len(ring)), key=lambda i: canonical_coord_key(ring[i][0], ring[i][1]))
    rotated = ring[min_idx:] + ring[:min_idx]
    rotated.append(rotated[0])
    return rotated


def _segment_midpoint_and_normal(seg: LineString) -> tuple[Point, float, float, float]:
    """Compute a valid sub-segment midpoint and unit left normal (works on closed rings too)."""
    coords = list(seg.coords)
    # Choose middle non-degenerate two-point segment
    mid_i = max(0, (len(coords) - 2) // 2)
    best_pair = None
    for offset in range(len(coords) - 1):
        i = (mid_i + offset) % (len(coords) - 1)
        x0, y0 = coords[i][0], coords[i][1]
        x1, y1 = coords[i + 1][0], coords[i + 1][1]
        dx, dy = x1 - x0, y1 - y0
        seg_len = (dx * dx + dy * dy) ** 0.5
        if seg_len > 1e-9:
            best_pair = (x0, y0, dx, dy, seg_len)
            break
    if best_pair is None:
        pt = seg.interpolate(0.5, normalized=True)
        return pt, 0.0, 0.0, 0.0
    x0, y0, dx, dy, seg_len = best_pair
    mx, my = x0 + 0.5 * dx, y0 + 0.5 * dy
    return Point(mx, my), -dy / seg_len, dx / seg_len, seg_len


def build_no_move_planar_graph(
    parcels: Sequence[InputParcelGeom],
    near_miss_probe_m: float = 0.50,
) -> NoMovePlanarGraphResult:
    """Construct a deterministic NO-MOVE Arc-Node planar graph from metric UTM parcels."""
    ordered_parcels = sorted(parcels, key=lambda p: int(p.parcel_id))
    input_polygons: list[tuple[int, Polygon]] = []
    raw_linework: list[LineString] = []
    raw_input_coord_keys: set[tuple[float, float]] = set()
    raw_input_pts: list[Point] = []
    raw_input_pt_parcels: list[int] = []

    for item in ordered_parcels:
        for poly in _iter_polygons(item.geom_utm):
            if poly.is_empty or not poly.is_valid or poly.area <= 0:
                continue
            input_polygons.append((item.parcel_id, poly))
            ext_coords = list(poly.exterior.coords)
            raw_linework.append(LineString(ext_coords))
            for x, y in ext_coords[:-1]:
                raw_input_coord_keys.add(canonical_coord_key(x, y))
                raw_input_pts.append(Point(x, y))
                raw_input_pt_parcels.append(item.parcel_id)
            for hole in poly.interiors:
                h_coords = list(hole.coords)
                raw_linework.append(LineString(h_coords))
                for x, y in h_coords[:-1]:
                    raw_input_coord_keys.add(canonical_coord_key(x, y))
                    raw_input_pts.append(Point(x, y))
                    raw_input_pt_parcels.append(item.parcel_id)

    if not raw_linework:
        return NoMovePlanarGraphResult(
            vertices=(),
            edges=(),
            faces=(),
            shape_vertex_count=0,
            dangling_edge_count=0,
            component_count=0,
            crossing_nodes_count=0,
            near_miss_vertex_pairs=0,
            max_input_vertex_shift_m=0.0,
            graph_hash=hashlib.sha256(b"empty").hexdigest(),
        )

    # Exact GEOS noding: splits intersecting segments strictly at intersection points
    noded = unary_union(raw_linework)
    noded_segments = _extract_linestrings(noded)

    # Collect Arc-Node endpoints AND every shape coordinate along all arcs
    endpoint_map: dict[tuple[float, float], tuple[float, float]] = {}
    shape_coord_map: dict[tuple[float, float], tuple[float, float]] = {}
    seg_endpoints: list[tuple[tuple[float, float], tuple[float, float], LineString]] = []

    for seg in noded_segments:
        coords = [(float(c[0]), float(c[1])) for c in seg.coords]
        k_start = canonical_coord_key(coords[0][0], coords[0][1])
        k_end = canonical_coord_key(coords[-1][0], coords[-1][1])
        if k_start == k_end and len(coords) >= 4:
            coords = _canonicalize_closed_loop(coords)
            seg = LineString(coords)
            k_start = canonical_coord_key(coords[0][0], coords[0][1])
            k_end = canonical_coord_key(coords[-1][0], coords[-1][1])
        endpoint_map.setdefault(k_start, coords[0])
        endpoint_map.setdefault(k_end, coords[-1])
        for cx, cy in coords:
            shape_coord_map.setdefault(canonical_coord_key(cx, cy), (cx, cy))
        seg_endpoints.append((k_start, k_end, seg))

    sorted_keys = sorted(endpoint_map.keys())
    key_to_vid = {k: idx for idx, k in enumerate(sorted_keys)}

    # Verify ZERO input vertex displacement against ALL retained exact boundary shape vertices
    sorted_shape_keys = sorted(shape_coord_map.keys())
    if raw_input_pts and sorted_shape_keys:
        all_shape_pts = [Point(shape_coord_map[k]) for k in sorted_shape_keys]
        shape_tree = STRtree(all_shape_pts)
        nearest_idxs = shape_tree.nearest(raw_input_pts)
        max_shift = max(
            float(pt.distance(all_shape_pts[int(ni)])) for pt, ni in zip(raw_input_pts, nearest_idxs)
        )
    else:
        max_shift = 0.0

    # New crossing/T-junction coordinates introduced by exact noding where original lines intersected
    crossing_nodes_count = sum(1 for k in sorted_shape_keys if k not in raw_input_coord_keys)

    # Probe near-miss vertices belonging to DIFFERENT parcels (flag only, NEVER merge/snap)
    near_miss_pairs = 0
    if len(raw_input_pts) >= 2 and near_miss_probe_m > 0:
        pt_tree = STRtree(raw_input_pts)
        seen_near_pairs: set[tuple[tuple[float, float], tuple[float, float]]] = set()
        for idx_a, pt_a in enumerate(raw_input_pts):
            pid_a = raw_input_pt_parcels[idx_a]
            ka = canonical_coord_key(pt_a.x, pt_a.y)
            for idx_b in pt_tree.query(pt_a, predicate="dwithin", distance=near_miss_probe_m):
                ib = int(idx_b)
                if ib <= idx_a or raw_input_pt_parcels[ib] == pid_a:
                    continue
                d = float(pt_a.distance(raw_input_pts[ib]))
                if 1e-9 < d <= near_miss_probe_m:
                    kb = canonical_coord_key(raw_input_pts[ib].x, raw_input_pts[ib].y)
                    pair_key = (ka, kb) if ka <= kb else (kb, ka)
                    seen_near_pairs.add(pair_key)
        near_miss_pairs = len(seen_near_pairs)

    # Decompose into elementary planar faces deterministically
    raw_faces = list(polygonize(noded))
    oriented_faces = sorted(
        (orient(f, sign=1.0) for f in raw_faces if f.area > 1e-9),
        key=lambda f: (
            round(f.representative_point().x, 6),
            round(f.representative_point().y, 6),
            round(f.area, 6),
        ),
    )

    src_geoms = [p for _, p in input_polygons]
    src_pids = [pid for pid, _ in input_polygons]
    src_tree = STRtree(src_geoms)

    face_records: list[PlanarFaceRecord] = []
    for f_id, face in enumerate(oriented_faces):
        rp = face.representative_point()
        covering: set[int] = set()
        for ci in src_tree.query(rp, predicate="intersects"):
            if src_geoms[int(ci)].contains(rp) or src_geoms[int(ci)].covers(rp):
                covering.add(src_pids[int(ci)])
        sorted_cov = tuple(sorted(covering))
        if len(sorted_cov) == 1:
            role = "PARCEL_FACE"
        elif len(sorted_cov) >= 2:
            role = "OVERLAP_FACE"
        else:
            role = "ENCLOSED_GAP_FACE"

        area = float(face.area)
        perim = float(face.length)
        comp = float(4.0 * np.pi * area / max(perim * perim, 1e-12))
        face_records.append(
            PlanarFaceRecord(
                face_id=f_id,
                role=role,
                covering_parcel_ids=sorted_cov,
                geom=face,
                area_sqm=area,
                perimeter_m=perim,
                compactness=comp,
            )
        )

    deg_map: dict[int, int] = {vid: 0 for vid in range(len(sorted_keys))}
    adj_graph: dict[int, list[int]] = {vid: [] for vid in range(len(sorted_keys))}
    incident_parcels_by_v: dict[int, set[int]] = {vid: set() for vid in range(len(sorted_keys))}

    edge_items_sorted = sorted(
        seg_endpoints,
        key=lambda item: (
            min(key_to_vid[item[0]], key_to_vid[item[1]]),
            max(key_to_vid[item[0]], key_to_vid[item[1]]),
            round(item[2].centroid.x, 6),
            round(item[2].centroid.y, 6),
            round(float(item[2].length), 6),
        ),
    )

    prelim_edges: list[tuple[int, int, LineString, tuple[int, ...], tuple[int, ...]]] = []
    for k_start, k_end, seg in edge_items_sorted:
        u = key_to_vid[k_start]
        v = key_to_vid[k_end]
        deg_map[u] += 1
        deg_map[v] += 1
        adj_graph[u].append(v)
        adj_graph[v].append(u)

        mid_pt, nx, ny, sub_len = _segment_midpoint_and_normal(seg)
        eps = min(0.01, 0.05 * max(sub_len, 1e-6))
        pt_left = Point(mid_pt.x + eps * nx, mid_pt.y + eps * ny)
        pt_right = Point(mid_pt.x - eps * nx, mid_pt.y - eps * ny)

        left_cov = tuple(
            sorted({src_pids[int(ci)] for ci in src_tree.query(pt_left, predicate="intersects") if src_geoms[int(ci)].contains(pt_left)})
        )
        right_cov = tuple(
            sorted({src_pids[int(ci)] for ci in src_tree.query(pt_right, predicate="intersects") if src_geoms[int(ci)].contains(pt_right)})
        )
        incident_parcels_by_v[u].update(left_cov)
        incident_parcels_by_v[u].update(right_cov)
        incident_parcels_by_v[v].update(left_cov)
        incident_parcels_by_v[v].update(right_cov)
        prelim_edges.append((u, v, seg, left_cov, right_cov))

    edge_records: list[PlanarEdgeRecord] = []
    dangling_count = 0
    for e_id, (u, v, seg, left_cov, right_cov) in enumerate(prelim_edges):
        is_dang = deg_map[u] == 1 or deg_map[v] == 1
        if is_dang:
            dangling_count += 1
        both_sides = set(left_cov) | set(right_cov)
        is_shared = len(both_sides) >= 2 and bool(left_cov) and bool(right_cov)
        eh = hashlib.sha256(seg.wkb).hexdigest()
        edge_records.append(
            PlanarEdgeRecord(
                edge_id=e_id,
                start_vertex_id=u,
                end_vertex_id=v,
                geom=seg,
                length_m=float(seg.length),
                left_parcel_ids=left_cov,
                right_parcel_ids=right_cov,
                is_shared=is_shared,
                is_dangling=is_dang,
                edge_hash=eh,
            )
        )

    vertex_records = tuple(
        PlanarVertexRecord(
            vertex_id=vid,
            x=endpoint_map[k][0],
            y=endpoint_map[k][1],
            degree=deg_map[vid],
            is_junction=deg_map[vid] >= 3,
            incident_parcel_ids=tuple(sorted(incident_parcels_by_v[vid])),
        )
        for vid, k in enumerate(sorted_keys)
    )

    visited: set[int] = set()
    component_count = 0
    for vid in range(len(sorted_keys)):
        if vid in visited:
            continue
        component_count += 1
        queue = deque([vid])
        visited.add(vid)
        while queue:
            cur = queue.popleft()
            for nb in adj_graph[cur]:
                if nb not in visited:
                    visited.add(nb)
                    queue.append(nb)

    hasher = hashlib.sha256()
    for vr in vertex_records:
        hasher.update(f"V:{vr.vertex_id}:{vr.x:.6f}:{vr.y:.6f}:{vr.degree};".encode())
    for er in edge_records:
        hasher.update(f"E:{er.start_vertex_id}:{er.end_vertex_id}:{er.edge_hash};".encode())

    return NoMovePlanarGraphResult(
        vertices=vertex_records,
        edges=tuple(edge_records),
        faces=tuple(face_records),
        shape_vertex_count=len(sorted_shape_keys),
        dangling_edge_count=dangling_count,
        component_count=component_count,
        crossing_nodes_count=crossing_nodes_count,
        near_miss_vertex_pairs=near_miss_pairs,
        max_input_vertex_shift_m=max_shift,
        graph_hash=hasher.hexdigest(),
    )
