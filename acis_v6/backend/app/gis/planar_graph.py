"""Module 3 — Shared Planar Graph Engine (`NO-MOVE` Topology Extraction, ACIS V6 Phase 4.4).

Constructs a deterministic Arc-Node topological planar decomposition directly from
immutable metric UTM copies of authoritative RAW_BHUNAKSHA geometries.

Strict Phase 4 Guarantees:
- ZERO-SNAP POLICY: SNAP_PRECISION_M == 0.0 (never moves, snaps, or clusters vertices).
- Preserves all gaps, overlaps, narrow slivers, and tiny polygons (< 40 sqm / < 150 sqm).
- Preserves full parcel lineage (parcel_id, gat_no, geom_version_id, source_hash).
- Supports explicit many-to-many face-to-parcel relationships (PARCEL_FACE,
  OVERLAP_FACE, ENCLOSED_GAP_FACE) and undirected shared boundary edges.
- Uses 1e-6 m precision rounding solely for deterministic hash-key lookup, never altering
  stored float64 vertex coordinates.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
from typing import Protocol, Sequence

from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import linemerge, orient, polygonize, unary_union
from shapely.strtree import STRtree

from app.gis.precision import COORD_HASH_PRECISION, NO_MOVE_SNAP_TOLERANCE_M, canonical_coord_key
from app.gis.raw_geometry import RawVillageDataset

PLANAR_GRAPH_ALGORITHM_VERSION = "v6_planar_graph_1.0"


class PlanarParcelLike(Protocol):
    parcel_id: int
    gat_no: str
    geom_utm: BaseGeometry
    parcel_kind: str
    geom_version_id: int | None
    source_hash: str | None
    source_dataset: str | None


@dataclass(frozen=True)
class PlanarGraphParcelInput:
    """Lightweight immutable input wrapper supporting synthetic and raw parcels."""

    parcel_id: int
    gat_no: str
    geom_utm: BaseGeometry
    parcel_kind: str = "SQLITE_GAT"
    geom_version_id: int | None = None
    source_hash: str | None = None
    source_dataset: str | None = None


@dataclass(frozen=True)
class PlanarGraphConfig:
    """Configuration for deterministic NO-MOVE planar graph extraction."""

    snap_precision_m: float = NO_MOVE_SNAP_TOLERANCE_M
    coord_hash_precision: int = COORD_HASH_PRECISION
    near_miss_probe_m: float = 0.50
    short_edge_threshold_m: float = 0.10
    high_degree_junction_min: int = 5
    min_face_area_sqm: float = 1e-9

    def __post_init__(self) -> None:
        if self.snap_precision_m != 0.0:
            raise ValueError(
                f"Phase 4 enforces strict NO-MOVE policy (snap_precision_m=0.0); got {self.snap_precision_m}"
            )


@dataclass(frozen=True)
class SourceParcelLineage:
    """Lineage trace for every input parcel submitted to planar graph extraction."""

    parcel_id: int
    gat_no: str
    parcel_kind: str
    geom_version_id: int | None
    source_hash: str | None
    source_dataset: str | None
    source_area_sqm: float
    source_perimeter_m: float
    is_included: bool
    exclusion_reason: str | None = None


@dataclass(frozen=True)
class PlanarVertex:
    """Topological graph node (edge endpoint or junction >= 3) at exact UTM coordinates."""

    vertex_id: int
    coord_key: tuple[float, float]
    x: float
    y: float
    degree: int
    is_junction: bool
    is_high_degree_suspect: bool
    incident_edge_ids: tuple[int, ...]
    incident_parcel_ids: tuple[int, ...]


@dataclass(frozen=True)
class PlanarEdge:
    """Single undirected canonical boundary arc shared between adjacent topological faces."""

    edge_id: int
    start_vertex_id: int
    end_vertex_id: int
    geom: LineString
    length_m: float
    left_face_id: int | None
    right_face_id: int | None
    left_parcel_ids: tuple[int, ...]
    right_parcel_ids: tuple[int, ...]
    left_geom_version_ids: tuple[int, ...]
    right_geom_version_ids: tuple[int, ...]
    is_shared: bool
    is_dangling: bool
    is_short_suspect: bool
    boundary_type: str
    provenance_parcel_ids: tuple[int, ...]
    edge_hash: str


@dataclass(frozen=True)
class PlanarFace:
    """Elementary planar face covering 0 (gap), 1 (parcel), or 2+ (overlap) source parcels."""

    face_id: int
    role: str  # 'PARCEL_FACE' | 'OVERLAP_FACE' | 'ENCLOSED_GAP_FACE'
    covering_parcel_ids: tuple[int, ...]
    covering_gat_nos: tuple[str, ...]
    covering_geom_version_ids: tuple[int, ...]
    covering_source_hashes: tuple[str, ...]
    boundary_edge_ids: tuple[int, ...]
    geom: Polygon
    area_sqm: float
    perimeter_m: float
    compactness: float
    face_hash: str


@dataclass(frozen=True)
class ParcelFaceRelationship:
    """Explicit many-to-many link row associating planar faces with original source parcels."""

    face_id: int
    face_role: str
    parcel_id: int
    gat_no: str
    geom_version_id: int | None
    source_hash: str | None
    face_area_sqm: float
    parcel_area_share_pct: float


@dataclass(frozen=True)
class NearMissVertexPair:
    """Read-only diagnostic probe marking close vertices from distinct parcels (never snapped)."""

    parcel_id_a: int
    parcel_id_b: int
    coord_a: tuple[float, float]
    coord_b: tuple[float, float]
    distance_m: float


@dataclass(frozen=True)
class VillagePlanarGraph:
    """Complete deterministic NO-MOVE Shared Planar Graph representation for a village."""

    village_id: int | None
    village_code: str
    village_name_en: str
    metric_epsg: int
    algorithm_version: str
    snap_precision_m: float
    coord_hash_precision: int
    built_at_utc: datetime
    source_parcels: tuple[SourceParcelLineage, ...]
    vertices: tuple[PlanarVertex, ...]
    edges: tuple[PlanarEdge, ...]
    faces: tuple[PlanarFace, ...]
    face_parcel_links: tuple[ParcelFaceRelationship, ...]
    near_misses: tuple[NearMissVertexPair, ...]
    input_parcel_count: int
    included_parcel_count: int
    excluded_parcel_count: int
    vertex_count: int
    edge_count: int
    shared_edge_count: int
    perimeter_edge_count: int
    shape_vertex_count: int
    face_count: int
    parcel_face_count: int
    overlap_face_count: int
    gap_face_count: int
    dangling_edge_count: int
    component_count: int
    crossing_nodes_count: int
    suspicious_junction_count: int
    short_edge_count: int
    near_miss_vertex_pairs: int
    max_input_vertex_shift_m: float
    graph_hash: str

    def parcel_to_face_ids(self, parcel_id: int) -> tuple[int, ...]:
        """Return all face IDs associated with a source parcel (supports overlaps/splits)."""
        return tuple(link.face_id for link in self.face_parcel_links if link.parcel_id == parcel_id)

    def face_to_parcel_ids(self, face_id: int) -> tuple[int, ...]:
        """Return all source parcel IDs covering a given face."""
        if 0 <= face_id < len(self.faces):
            return self.faces[face_id].covering_parcel_ids
        return ()

    def summary(self) -> dict:
        """Compact diagnostic summary dictionary for QA reporting."""
        return {
            "village_code": self.village_code,
            "village_name_en": self.village_name_en,
            "metric_epsg": self.metric_epsg,
            "algorithm_version": self.algorithm_version,
            "snap_precision_m": self.snap_precision_m,
            "input_parcels": self.input_parcel_count,
            "included_parcels": self.included_parcel_count,
            "excluded_parcels": self.excluded_parcel_count,
            "vertices": self.vertex_count,
            "shape_vertices": self.shape_vertex_count,
            "edges": self.edge_count,
            "shared_edges": self.shared_edge_count,
            "perimeter_edges": self.perimeter_edge_count,
            "faces": self.face_count,
            "parcel_faces": self.parcel_face_count,
            "overlap_faces": self.overlap_face_count,
            "gap_faces": self.gap_face_count,
            "face_parcel_links": len(self.face_parcel_links),
            "dangling_edges": self.dangling_edge_count,
            "components": self.component_count,
            "crossing_nodes": self.crossing_nodes_count,
            "suspicious_junctions": self.suspicious_junction_count,
            "short_edges": self.short_edge_count,
            "near_miss_pairs": self.near_miss_vertex_pairs,
            "max_input_vertex_shift_m": self.max_input_vertex_shift_m,
            "graph_hash": self.graph_hash,
        }


def _iter_polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return []


def _extract_linestrings(geom: BaseGeometry) -> list[LineString]:
    if isinstance(geom, LineString):
        return [geom] if len(geom.coords) >= 2 and float(geom.length) > 0.0 else []
    if hasattr(geom, "geoms"):
        out: list[LineString] = []
        for g in geom.geoms:
            out.extend(_extract_linestrings(g))
        return out
    return []


def _canonicalize_closed_loop(
    coords: list[tuple[float, float]], precision: int
) -> list[tuple[float, float]]:
    """Rotate closed ring deterministically without shifting any coordinate."""
    if len(coords) < 4:
        return coords
    ring = coords[:-1]
    min_idx = min(range(len(ring)), key=lambda i: canonical_coord_key(ring[i][0], ring[i][1], precision))
    rotated = ring[min_idx:] + ring[:min_idx]
    rotated.append(rotated[0])
    return rotated


def _segment_midpoint_and_normal(seg: LineString) -> tuple[Point, float, float, float]:
    """Compute a valid sub-segment midpoint and unit left normal for fallback probe."""
    coords = list(seg.coords)
    mid_i = max(0, (len(coords) - 2) // 2)
    for offset in range(len(coords) - 1):
        i = (mid_i + offset) % (len(coords) - 1)
        x0, y0 = float(coords[i][0]), float(coords[i][1])
        x1, y1 = float(coords[i + 1][0]), float(coords[i + 1][1])
        dx, dy = x1 - x0, y1 - y0
        seg_len = math.hypot(dx, dy)
        if seg_len > 1e-9:
            return Point(x0 + 0.5 * dx, y0 + 0.5 * dy), -dy / seg_len, dx / seg_len, seg_len
    return seg.interpolate(0.5, normalized=True), 0.0, 0.0, 0.0


def _classify_boundary_type(
    *,
    is_dangling: bool,
    left_face: PlanarFace | None,
    right_face: PlanarFace | None,
    left_parcels: tuple[int, ...],
    right_parcels: tuple[int, ...],
) -> str:
    if is_dangling:
        return "DANGLING_STUB"
    if (left_face and left_face.role == "OVERLAP_FACE") or (right_face and right_face.role == "OVERLAP_FACE"):
        return "OVERLAP_BOUNDARY"
    if len(left_parcels) >= 2 or len(right_parcels) >= 2:
        return "OVERLAP_BOUNDARY"
    if not left_parcels or not right_parcels:
        if (left_face and left_face.role == "ENCLOSED_GAP_FACE") or (
            right_face and right_face.role == "ENCLOSED_GAP_FACE"
        ):
            return "ENCLOSED_GAP_BOUNDARY"
        return "VILLAGE_PERIMETER"
    if left_parcels != right_parcels:
        return "INTERNAL_SHARED"
    return "INTERNAL_SELF"


def _compute_covering_parcels(
    pt: Point,
    src_tree: STRtree,
    src_geoms: list[Polygon],
    src_pids: list[int],
) -> tuple[int, ...]:
    covering: set[int] = set()
    for ci in src_tree.query(pt, predicate="intersects"):
        poly = src_geoms[int(ci)]
        if poly.contains(pt) or poly.covers(pt):
            covering.add(src_pids[int(ci)])
    return tuple(sorted(covering))


def build_planar_graph(
    parcels: Sequence[PlanarParcelLike],
    *,
    village_id: int | None = None,
    village_code: str = "UNKNOWN",
    village_name_en: str = "UnknownVillage",
    metric_epsg: int = 32643,
    config: PlanarGraphConfig | None = None,
) -> VillagePlanarGraph:
    """Build a deterministic NO-MOVE Shared Planar Graph from metric UTM parcels."""
    cfg = config or PlanarGraphConfig()
    prec = cfg.coord_hash_precision
    ordered = sorted(parcels, key=lambda p: (int(p.parcel_id), str(p.gat_no)))

    lineage_list: list[SourceParcelLineage] = []
    lineage_by_pid: dict[int, SourceParcelLineage] = {}
    input_polygons: list[tuple[int, Polygon]] = []
    raw_linework: list[LineString] = []
    raw_input_coord_keys: set[tuple[float, float]] = set()
    raw_input_pts: list[Point] = []
    raw_input_pt_pids: list[int] = []
    included_pids: set[int] = set()

    for p in ordered:
        pid = int(p.parcel_id)
        gat = str(p.gat_no or "")
        g = p.geom_utm
        src_area = float(g.area) if g is not None and not g.is_empty else 0.0
        src_perim = float(g.length) if g is not None and not g.is_empty else 0.0

        polys = _iter_polygons(g) if g is not None else []
        valid_polys = [poly for poly in polys if not poly.is_empty and poly.is_valid and float(poly.area) > 0.0]

        if g is None or g.is_empty or not polys:
            rec = SourceParcelLineage(
                parcel_id=pid,
                gat_no=gat,
                parcel_kind=p.parcel_kind,
                geom_version_id=p.geom_version_id,
                source_hash=p.source_hash,
                source_dataset=p.source_dataset,
                source_area_sqm=src_area,
                source_perimeter_m=src_perim,
                is_included=False,
                exclusion_reason="EMPTY_OR_NON_POLYGON_GEOMETRY",
            )
            lineage_list.append(rec)
            lineage_by_pid[pid] = rec
            continue

        if not valid_polys:
            rec = SourceParcelLineage(
                parcel_id=pid,
                gat_no=gat,
                parcel_kind=p.parcel_kind,
                geom_version_id=p.geom_version_id,
                source_hash=p.source_hash,
                source_dataset=p.source_dataset,
                source_area_sqm=src_area,
                source_perimeter_m=src_perim,
                is_included=False,
                exclusion_reason="INVALID_OR_ZERO_AREA_POLYGON",
            )
            lineage_list.append(rec)
            lineage_by_pid[pid] = rec
            continue

        included_pids.add(pid)
        rec = SourceParcelLineage(
            parcel_id=pid,
            gat_no=gat,
            parcel_kind=p.parcel_kind,
            geom_version_id=p.geom_version_id,
            source_hash=p.source_hash,
            source_dataset=p.source_dataset,
            source_area_sqm=src_area,
            source_perimeter_m=src_perim,
            is_included=True,
            exclusion_reason=None if len(valid_polys) == len(polys) else "PARTIAL_INVALID_SUBPOLYGON_SKIPPED",
        )
        lineage_list.append(rec)
        lineage_by_pid[pid] = rec

        for poly in valid_polys:
            input_polygons.append((pid, poly))
            ext_coords = [(float(c[0]), float(c[1])) for c in poly.exterior.coords]
            raw_linework.append(LineString(ext_coords))
            for x, y in ext_coords[:-1]:
                raw_input_coord_keys.add(canonical_coord_key(x, y, prec))
                raw_input_pts.append(Point(x, y))
                raw_input_pt_pids.append(pid)
            for hole in poly.interiors:
                h_coords = [(float(c[0]), float(c[1])) for c in hole.coords]
                raw_linework.append(LineString(h_coords))
                for x, y in h_coords[:-1]:
                    raw_input_coord_keys.add(canonical_coord_key(x, y, prec))
                    raw_input_pts.append(Point(x, y))
                    raw_input_pt_pids.append(pid)

    now_utc = datetime.now(timezone.utc)
    if not raw_linework:
        return VillagePlanarGraph(
            village_id=village_id,
            village_code=village_code,
            village_name_en=village_name_en,
            metric_epsg=metric_epsg,
            algorithm_version=PLANAR_GRAPH_ALGORITHM_VERSION,
            snap_precision_m=cfg.snap_precision_m,
            coord_hash_precision=prec,
            built_at_utc=now_utc,
            source_parcels=tuple(lineage_list),
            vertices=(),
            edges=(),
            faces=(),
            face_parcel_links=(),
            near_misses=(),
            input_parcel_count=len(ordered),
            included_parcel_count=0,
            excluded_parcel_count=len(ordered),
            vertex_count=0,
            edge_count=0,
            shared_edge_count=0,
            perimeter_edge_count=0,
            shape_vertex_count=0,
            face_count=0,
            parcel_face_count=0,
            overlap_face_count=0,
            gap_face_count=0,
            dangling_edge_count=0,
            component_count=0,
            crossing_nodes_count=0,
            suspicious_junction_count=0,
            short_edge_count=0,
            near_miss_vertex_pairs=0,
            max_input_vertex_shift_m=0.0,
            graph_hash=hashlib.sha256(f"{village_code}:empty".encode()).hexdigest(),
        )

    # 1. Exact NO-MOVE noding & degree-2 chain coalescing without moving vertices
    noded = unary_union(raw_linework)
    noded_segs = _extract_linestrings(noded)
    merged_arcs = _extract_linestrings(linemerge(noded_segs)) if noded_segs else []

    endpoint_map: dict[tuple[float, float], tuple[float, float]] = {}
    shape_coord_map: dict[tuple[float, float], tuple[float, float]] = {}
    arc_records_raw: list[tuple[tuple[float, float], tuple[float, float], LineString]] = []

    for arc in merged_arcs:
        coords = [(float(c[0]), float(c[1])) for c in arc.coords]
        k_start = canonical_coord_key(coords[0][0], coords[0][1], prec)
        k_end = canonical_coord_key(coords[-1][0], coords[-1][1], prec)
        if k_start == k_end and len(coords) >= 4:
            coords = _canonicalize_closed_loop(coords, prec)
            arc = LineString(coords)
            k_start = canonical_coord_key(coords[0][0], coords[0][1], prec)
            k_end = canonical_coord_key(coords[-1][0], coords[-1][1], prec)
        endpoint_map.setdefault(k_start, coords[0])
        endpoint_map.setdefault(k_end, coords[-1])
        for cx, cy in coords:
            shape_coord_map.setdefault(canonical_coord_key(cx, cy, prec), (cx, cy))
        arc_records_raw.append((k_start, k_end, arc))

    sorted_v_keys = sorted(endpoint_map.keys())
    key_to_vid = {k: idx for idx, k in enumerate(sorted_v_keys)}

    # 2. Verify zero coordinate shift across all retained exact shape vertices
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

    crossing_nodes_count = sum(1 for k in sorted_shape_keys if k not in raw_input_coord_keys)

    # 3. Near-miss diagnostic probe between distinct parcels (never snapped or merged)
    near_misses: list[NearMissVertexPair] = []
    if len(raw_input_pts) >= 2 and cfg.near_miss_probe_m > 0.0:
        pt_tree = STRtree(raw_input_pts)
        seen_pairs: set[tuple[tuple[float, float], tuple[float, float]]] = set()
        for idx_a, pt_a in enumerate(raw_input_pts):
            pid_a = raw_input_pt_pids[idx_a]
            ka = canonical_coord_key(pt_a.x, pt_a.y, prec)
            for idx_b in pt_tree.query(pt_a, predicate="dwithin", distance=cfg.near_miss_probe_m):
                ib = int(idx_b)
                pid_b = raw_input_pt_pids[ib]
                if ib <= idx_a or pid_b == pid_a:
                    continue
                d = float(pt_a.distance(raw_input_pts[ib]))
                if 1e-9 < d <= cfg.near_miss_probe_m:
                    kb = canonical_coord_key(raw_input_pts[ib].x, raw_input_pts[ib].y, prec)
                    pair_key = (ka, kb) if ka <= kb else (kb, ka)
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        p1, p2 = (pid_a, pid_b) if ka <= kb else (pid_b, pid_a)
                        c1, c2 = (
                            ((float(pt_a.x), float(pt_a.y)), (float(raw_input_pts[ib].x), float(raw_input_pts[ib].y)))
                            if ka <= kb
                            else ((float(raw_input_pts[ib].x), float(raw_input_pts[ib].y)), (float(pt_a.x), float(pt_a.y)))
                        )
                        near_misses.append(
                            NearMissVertexPair(
                                parcel_id_a=p1,
                                parcel_id_b=p2,
                                coord_a=c1,
                                coord_b=c2,
                                distance_m=round(d, 6),
                            )
                        )
        near_misses.sort(key=lambda item: (item.coord_a, item.coord_b, item.parcel_id_a, item.parcel_id_b))

    # 4. Sort edges deterministically & index directed elementary segments -> edge_id
    arc_items_sorted = sorted(
        arc_records_raw,
        key=lambda item: (
            min(key_to_vid[item[0]], key_to_vid[item[1]]),
            max(key_to_vid[item[0]], key_to_vid[item[1]]),
            round(float(item[2].centroid.x), prec),
            round(float(item[2].centroid.y), prec),
            round(float(item[2].length), prec),
        ),
    )

    edge_seg_lookup: dict[tuple[tuple[float, float], tuple[float, float]], tuple[int, int]] = {}
    edge_first_dseg: list[tuple[tuple[float, float], tuple[float, float]] | None] = []
    for e_id, (_, _, seg) in enumerate(arc_items_sorted):
        coords = list(seg.coords)
        first_pair: tuple[tuple[float, float], tuple[float, float]] | None = None
        for i in range(len(coords) - 1):
            ka = canonical_coord_key(coords[i][0], coords[i][1], prec)
            kb = canonical_coord_key(coords[i + 1][0], coords[i + 1][1], prec)
            if ka != kb:
                if first_pair is None:
                    first_pair = (ka, kb)
                edge_seg_lookup[(ka, kb)] = (e_id, +1)
                edge_seg_lookup[(kb, ka)] = (e_id, -1)
        edge_first_dseg.append(first_pair)

    # 5. Planar face decomposition & half-edge ring incidence (exact even on sub-mm slivers)
    raw_faces = list(polygonize(noded))
    oriented_faces = sorted(
        (orient(f, sign=1.0) for f in raw_faces if float(f.area) > cfg.min_face_area_sqm),
        key=lambda f: (
            round(float(f.representative_point().x), prec),
            round(float(f.representative_point().y), prec),
            round(float(f.area), prec),
        ),
    )

    src_geoms = [poly for _, poly in input_polygons]
    src_pids = [pid for pid, _ in input_polygons]
    src_tree = STRtree(src_geoms)

    # Map directed elementary sub-segment (k_a, k_b) -> face_id sitting on its LEFT side
    dseg_left_face: dict[tuple[tuple[float, float], tuple[float, float]], int] = {}
    face_list: list[PlanarFace] = []
    face_links: list[ParcelFaceRelationship] = []

    for f_id, face in enumerate(oriented_faces):
        rp = face.representative_point()
        cov_pids = _compute_covering_parcels(rp, src_tree, src_geoms, src_pids)
        if len(cov_pids) == 1:
            role = "PARCEL_FACE"
        elif len(cov_pids) >= 2:
            role = "OVERLAP_FACE"
        else:
            role = "ENCLOSED_GAP_FACE"

        boundary_eids_set: set[int] = set()
        for ring in [face.exterior, *face.interiors]:
            rcoords = list(ring.coords)
            for i in range(len(rcoords) - 1):
                ka = canonical_coord_key(rcoords[i][0], rcoords[i][1], prec)
                kb = canonical_coord_key(rcoords[i + 1][0], rcoords[i + 1][1], prec)
                if ka != kb:
                    dseg_left_face[(ka, kb)] = f_id
                    hit = edge_seg_lookup.get((ka, kb))
                    if hit is not None:
                        boundary_eids_set.add(hit[0])

        cov_gats = tuple(lineage_by_pid[pid].gat_no for pid in cov_pids)
        cov_gvids = tuple(
            int(lineage_by_pid[pid].geom_version_id)
            for pid in cov_pids
            if lineage_by_pid[pid].geom_version_id is not None
        )
        cov_hashes = tuple(
            str(lineage_by_pid[pid].source_hash)
            for pid in cov_pids
            if lineage_by_pid[pid].source_hash is not None
        )

        f_area = float(face.area)
        f_perim = float(face.length)
        comp = float(4.0 * math.pi * f_area / max(f_perim * f_perim, 1e-12))
        f_hash = hashlib.sha256(face.wkb).hexdigest()

        face_obj = PlanarFace(
            face_id=f_id,
            role=role,
            covering_parcel_ids=cov_pids,
            covering_gat_nos=cov_gats,
            covering_geom_version_ids=cov_gvids,
            covering_source_hashes=cov_hashes,
            boundary_edge_ids=tuple(sorted(boundary_eids_set)),
            geom=face,
            area_sqm=f_area,
            perimeter_m=f_perim,
            compactness=comp,
            face_hash=f_hash,
        )
        face_list.append(face_obj)

        for pid in cov_pids:
            lin = lineage_by_pid[pid]
            share_pct = (f_area / lin.source_area_sqm * 100.0) if lin.source_area_sqm > 0.0 else 0.0
            face_links.append(
                ParcelFaceRelationship(
                    face_id=f_id,
                    face_role=role,
                    parcel_id=pid,
                    gat_no=lin.gat_no,
                    geom_version_id=lin.geom_version_id,
                    source_hash=lin.source_hash,
                    face_area_sqm=f_area,
                    parcel_area_share_pct=round(share_pct, 4),
                )
            )

    # 6. Build vertex incidence & canonical undirected shared edges
    deg_map: dict[int, int] = {vid: 0 for vid in range(len(sorted_v_keys))}
    adj_graph: dict[int, list[int]] = {vid: [] for vid in range(len(sorted_v_keys))}
    v_incident_edges: dict[int, list[int]] = {vid: [] for vid in range(len(sorted_v_keys))}
    v_incident_parcels: dict[int, set[int]] = {vid: set() for vid in range(len(sorted_v_keys))}

    for e_id, (k_start, k_end, _) in enumerate(arc_items_sorted):
        u = key_to_vid[k_start]
        v = key_to_vid[k_end]
        deg_map[u] += 1
        deg_map[v] += 1
        adj_graph[u].append(v)
        adj_graph[v].append(u)
        v_incident_edges[u].append(e_id)
        if u != v:
            v_incident_edges[v].append(e_id)

    edges: list[PlanarEdge] = []
    dangling_count = 0
    shared_count = 0
    perimeter_count = 0
    short_count = 0

    for e_id, (k_start, k_end, seg) in enumerate(arc_items_sorted):
        u = key_to_vid[k_start]
        v = key_to_vid[k_end]
        is_dang = deg_map[u] == 1 or deg_map[v] == 1
        if is_dang:
            dangling_count += 1

        left_fid: int | None = None
        right_fid: int | None = None
        first_dseg = edge_first_dseg[e_id]
        if first_dseg is not None:
            left_fid = dseg_left_face.get(first_dseg)
            right_fid = dseg_left_face.get((first_dseg[1], first_dseg[0]))

        if left_fid is not None:
            left_pids = face_list[left_fid].covering_parcel_ids
        elif is_dang:
            mid_pt, nx, ny, sub_len = _segment_midpoint_and_normal(seg)
            eps = min(0.01, 0.05 * max(sub_len, 1e-6))
            left_pids = _compute_covering_parcels(Point(mid_pt.x + eps * nx, mid_pt.y + eps * ny), src_tree, src_geoms, src_pids)
        else:
            left_pids = ()

        if right_fid is not None:
            right_pids = face_list[right_fid].covering_parcel_ids
        elif is_dang:
            mid_pt, nx, ny, sub_len = _segment_midpoint_and_normal(seg)
            eps = min(0.01, 0.05 * max(sub_len, 1e-6))
            right_pids = _compute_covering_parcels(Point(mid_pt.x - eps * nx, mid_pt.y - eps * ny), src_tree, src_geoms, src_pids)
        else:
            right_pids = ()

        left_gvids = tuple(
            int(lineage_by_pid[pid].geom_version_id)
            for pid in left_pids
            if lineage_by_pid[pid].geom_version_id is not None
        )
        right_gvids = tuple(
            int(lineage_by_pid[pid].geom_version_id)
            for pid in right_pids
            if lineage_by_pid[pid].geom_version_id is not None
        )

        both_pids = tuple(sorted(set(left_pids) | set(right_pids)))
        v_incident_parcels[u].update(both_pids)
        v_incident_parcels[v].update(both_pids)

        is_shared = len(both_pids) >= 2 and bool(left_pids) and bool(right_pids)
        left_face_obj = face_list[left_fid] if left_fid is not None else None
        right_face_obj = face_list[right_fid] if right_fid is not None else None
        btype = _classify_boundary_type(
            is_dangling=is_dang,
            left_face=left_face_obj,
            right_face=right_face_obj,
            left_parcels=left_pids,
            right_parcels=right_pids,
        )

        if is_shared:
            shared_count += 1
        if btype == "VILLAGE_PERIMETER":
            perimeter_count += 1
        elen = float(seg.length)
        is_short = elen < cfg.short_edge_threshold_m
        if is_short:
            short_count += 1

        edges.append(
            PlanarEdge(
                edge_id=e_id,
                start_vertex_id=u,
                end_vertex_id=v,
                geom=seg,
                length_m=elen,
                left_face_id=left_fid,
                right_face_id=right_fid,
                left_parcel_ids=left_pids,
                right_parcel_ids=right_pids,
                left_geom_version_ids=left_gvids,
                right_geom_version_ids=right_gvids,
                is_shared=is_shared,
                is_dangling=is_dang,
                is_short_suspect=is_short,
                boundary_type=btype,
                provenance_parcel_ids=both_pids,
                edge_hash=hashlib.sha256(seg.wkb).hexdigest(),
            )
        )

    vertices: list[PlanarVertex] = []
    suspicious_junctions = 0
    for vid, k in enumerate(sorted_v_keys):
        deg = deg_map[vid]
        is_hi = deg >= cfg.high_degree_junction_min
        if is_hi:
            suspicious_junctions += 1
        vertices.append(
            PlanarVertex(
                vertex_id=vid,
                coord_key=k,
                x=endpoint_map[k][0],
                y=endpoint_map[k][1],
                degree=deg,
                is_junction=deg >= 3,
                is_high_degree_suspect=is_hi,
                incident_edge_ids=tuple(sorted(v_incident_edges[vid])),
                incident_parcel_ids=tuple(sorted(v_incident_parcels[vid])),
            )
        )

    # 7. Connected components via deterministic BFS
    visited: set[int] = set()
    component_count = 0
    for vid in range(len(vertices)):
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

    # 8. Canonical deterministic graph SHA-256 hash
    hasher = hashlib.sha256()
    hasher.update(f"{PLANAR_GRAPH_ALGORITHM_VERSION}:{village_code}:".encode())
    for vr in vertices:
        hasher.update(f"V:{vr.vertex_id}:{vr.x:.6f}:{vr.y:.6f}:{vr.degree};".encode())
    for er in edges:
        hasher.update(f"E:{er.start_vertex_id}:{er.end_vertex_id}:{er.edge_hash};".encode())
    for fr in face_list:
        hasher.update(f"F:{fr.face_id}:{fr.role}:{fr.covering_parcel_ids}:{fr.face_hash};".encode())

    parcel_faces_n = sum(1 for f in face_list if f.role == "PARCEL_FACE")
    overlap_faces_n = sum(1 for f in face_list if f.role == "OVERLAP_FACE")
    gap_faces_n = sum(1 for f in face_list if f.role == "ENCLOSED_GAP_FACE")

    return VillagePlanarGraph(
        village_id=village_id,
        village_code=village_code,
        village_name_en=village_name_en,
        metric_epsg=metric_epsg,
        algorithm_version=PLANAR_GRAPH_ALGORITHM_VERSION,
        snap_precision_m=cfg.snap_precision_m,
        coord_hash_precision=prec,
        built_at_utc=now_utc,
        source_parcels=tuple(lineage_list),
        vertices=tuple(vertices),
        edges=tuple(edges),
        faces=tuple(face_list),
        face_parcel_links=tuple(face_links),
        near_misses=tuple(near_misses),
        input_parcel_count=len(ordered),
        included_parcel_count=len(included_pids),
        excluded_parcel_count=len(ordered) - len(included_pids),
        vertex_count=len(vertices),
        edge_count=len(edges),
        shared_edge_count=shared_count,
        perimeter_edge_count=perimeter_count,
        shape_vertex_count=len(sorted_shape_keys),
        face_count=len(face_list),
        parcel_face_count=parcel_faces_n,
        overlap_face_count=overlap_faces_n,
        gap_face_count=gap_faces_n,
        dangling_edge_count=dangling_count,
        component_count=component_count,
        crossing_nodes_count=crossing_nodes_count,
        suspicious_junction_count=suspicious_junctions,
        short_edge_count=short_count,
        near_miss_vertex_pairs=len(near_misses),
        max_input_vertex_shift_m=max_shift,
        graph_hash=hasher.hexdigest(),
    )


def build_village_planar_graph(
    dataset: RawVillageDataset,
    config: PlanarGraphConfig | None = None,
) -> VillagePlanarGraph:
    """Construct a Shared Planar Graph from a verified PostGIS RawVillageDataset."""
    return build_planar_graph(
        dataset.parcels,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        config=config,
    )
