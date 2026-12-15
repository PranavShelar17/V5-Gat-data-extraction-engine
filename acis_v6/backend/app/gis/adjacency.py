"""Module 4 — Edge-Derived Parcel Adjacency Engine (ACIS V6 Phase 4.5).

Derives parcel neighbor relationships strictly from the Phase 4.4 NO-MOVE Shared
Planar Graph (`VillagePlanarGraph`):
- SHARED_EDGE: Parcels separating an actual boundary arc (shared_boundary_len_m
  computed in metric UTM coordinates from planar edges).
- VERTEX_TOUCH: Parcels sharing only a planar vertex (0 shared edges, 0 overlap faces).
- OVERLAP / SHARED_EDGE_AND_OVERLAP: Parcels co-covering an OVERLAP_FACE.
- NEAR_MISS_NOT_ADJACENT: Tracked strictly apart from adjacency edges/neighbors so
  nearby disconnected parcels are NEVER misclassified as adjacent.

Zero geometry mutation, zero proximity buffering, zero database modifications.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib

from app.gis.planar_graph import SourceParcelLineage, VillagePlanarGraph

ADJACENCY_ALGORITHM_VERSION = "v6_adjacency_1.0"


@dataclass(frozen=True)
class AdjacencyConfig:
    """Configurable thresholds for neighbor-count anomaly diagnostics."""

    high_neighbor_threshold: int = 12
    include_vertex_touch_in_isolated_check: bool = True


@dataclass(frozen=True)
class ParcelAdjacencyEdge:
    """Undirected topological relationship between two distinct parcels (parcel_id_a < parcel_id_b)."""

    parcel_id_a: int
    gat_no_a: str
    geom_version_id_a: int | None
    source_hash_a: str | None
    parcel_id_b: int
    gat_no_b: str
    geom_version_id_b: int | None
    source_hash_b: str | None
    relationship_type: str  # 'SHARED_EDGE' | 'VERTEX_TOUCH' | 'OVERLAP' | 'SHARED_EDGE_AND_OVERLAP'
    shared_edge_ids: tuple[int, ...]
    shared_edge_count: int
    shared_boundary_len_m: float
    touch_vertex_ids: tuple[int, ...]
    overlap_face_ids: tuple[int, ...]
    overlap_area_sqm: float
    is_cross_village: bool = False


@dataclass(frozen=True)
class ParcelAdjacencyNeighborView:
    """Neighbor perspective returned by get_parcel_neighbors()."""

    parcel_id: int
    gat_no: str
    geom_version_id: int | None
    source_hash: str | None
    relationship_type: str
    shared_edge_ids: tuple[int, ...]
    shared_edge_count: int
    shared_boundary_len_m: float
    touch_vertex_ids: tuple[int, ...]
    overlap_face_ids: tuple[int, ...]
    overlap_area_sqm: float


@dataclass(frozen=True)
class ParcelTopologyProfile:
    """Topological connectivity and border-exposure profile for a single parcel."""

    parcel_id: int
    gat_no: str
    geom_version_id: int | None
    source_hash: str | None
    edge_neighbor_ids: tuple[int, ...]
    vertex_touch_only_ids: tuple[int, ...]
    overlap_neighbor_ids: tuple[int, ...]
    total_shared_boundary_len_m: float
    is_village_border: bool
    perimeter_edge_ids: tuple[int, ...]
    perimeter_exposure_m: float
    enclosed_gap_edge_ids: tuple[int, ...]
    enclosed_gap_exposure_m: float
    is_isolated: bool
    has_zero_edge_neighbors: bool


@dataclass(frozen=True)
class NeighborAnomaly:
    """Structured parcel neighbor-count diagnostic record (non-mutating)."""

    village_code: str
    parcel_id: int
    gat_no: str
    geom_version_id: int | None
    source_hash: str | None
    anomaly_category: str  # 'ISOLATED_PARCEL' | 'VERTEX_TOUCH_ONLY_PARCEL' | 'HIGH_NEIGHBOR_HUB'
    severity: str  # 'HIGH' | 'MEDIUM' | 'LOW'
    neighbor_count: int
    diagnostic_msg: str
    recommended_action: str


@dataclass(frozen=True)
class NearMissNonAdjacentPair:
    """Proximity-only pair carried from planar near-miss probe (never marked adjacent)."""

    parcel_id_a: int
    gat_no_a: str
    geom_version_id_a: int | None
    source_hash_a: str | None
    parcel_id_b: int
    gat_no_b: str
    geom_version_id_b: int | None
    source_hash_b: str | None
    min_vertex_distance_m: float
    classification: str = "NEAR_MISS_NOT_ADJACENT"
    is_adjacent: bool = False


@dataclass(frozen=True)
class VillageAdjacencyReport:
    """Complete deterministic parcel adjacency graph and diagnostics for a village."""

    village_id: int | None
    village_code: str
    village_name_en: str
    metric_epsg: int
    algorithm_version: str
    planar_graph_hash: str
    built_at_utc: datetime
    edges: tuple[ParcelAdjacencyEdge, ...]
    parcel_profiles: tuple[ParcelTopologyProfile, ...]
    anomalies: tuple[NeighborAnomaly, ...]
    near_miss_pairs: tuple[NearMissNonAdjacentPair, ...]
    parcel_count: int
    adjacency_pair_count: int
    shared_edge_pair_count: int
    vertex_touch_pair_count: int
    overlap_pair_count: int
    shared_edge_and_overlap_pair_count: int
    border_parcel_count: int
    isolated_parcel_count: int
    anomaly_count: int
    near_miss_pair_count: int
    total_shared_boundary_len_m: float
    adjacency_hash: str
    _views_by_pid: dict[int, tuple[ParcelAdjacencyNeighborView, ...]] = field(
        repr=False, compare=False, default_factory=dict
    )
    _profile_by_pid: dict[int, ParcelTopologyProfile] = field(
        repr=False, compare=False, default_factory=dict
    )

    def summary(self) -> dict:
        return {
            "village_code": self.village_code,
            "village_name_en": self.village_name_en,
            "metric_epsg": self.metric_epsg,
            "algorithm_version": self.algorithm_version,
            "planar_graph_hash": self.planar_graph_hash,
            "parcels": self.parcel_count,
            "adjacency_pairs": self.adjacency_pair_count,
            "shared_edge_pairs": self.shared_edge_pair_count,
            "vertex_touch_pairs": self.vertex_touch_pair_count,
            "overlap_pairs": self.overlap_pair_count,
            "shared_edge_and_overlap_pairs": self.shared_edge_and_overlap_pair_count,
            "border_parcels": self.border_parcel_count,
            "isolated_parcels": self.isolated_parcel_count,
            "anomalies": self.anomaly_count,
            "near_miss_non_adjacent_pairs": self.near_miss_pair_count,
            "total_shared_boundary_len_m": self.total_shared_boundary_len_m,
            "adjacency_hash": self.adjacency_hash,
        }


def build_village_adjacency(
    graph: VillagePlanarGraph,
    config: AdjacencyConfig | None = None,
) -> VillageAdjacencyReport:
    """Build exact edge/vertex/overlap adjacency directly from a VillagePlanarGraph."""
    cfg = config or AdjacencyConfig()
    lineage_by_pid: dict[int, SourceParcelLineage] = {
        lin.parcel_id: lin for lin in graph.source_parcels if lin.is_included
    }
    included_pids = sorted(lineage_by_pid.keys())

    pair_shared_edges: dict[tuple[int, int], set[int]] = {}
    pair_touch_verts: dict[tuple[int, int], set[int]] = {}
    pair_overlap_faces: dict[tuple[int, int], set[int]] = {}

    perim_edges_by_pid: dict[int, list[int]] = {pid: [] for pid in included_pids}
    perim_len_by_pid: dict[int, float] = {pid: 0.0 for pid in included_pids}
    gap_edges_by_pid: dict[int, list[int]] = {pid: [] for pid in included_pids}
    gap_len_by_pid: dict[int, float] = {pid: 0.0 for pid in included_pids}

    # 1. Shared boundary arcs & outer village/gap exposure from noded planar edges
    for e in graph.edges:
        if e.is_dangling:
            continue

        left_set = set(e.left_parcel_ids)
        right_set = set(e.right_parcel_ids)

        # True exterior-to-exterior boundary contact: parcel a on one side only, b on other only
        for a in left_set:
            if a in right_set or a not in lineage_by_pid:
                continue
            for b in right_set:
                if b in left_set or b == a or b not in lineage_by_pid:
                    continue
                key = (a, b) if a < b else (b, a)
                pair_shared_edges.setdefault(key, set()).add(e.edge_id)

        # Outer hull village perimeter edge (exactly one side outside all village faces)
        is_outer_hull = (e.left_face_id is None) != (e.right_face_id is None)
        if is_outer_hull:
            hull_pids = left_set if e.left_face_id is not None else right_set
            for pid in sorted(hull_pids):
                if pid in perim_edges_by_pid:
                    perim_edges_by_pid[pid].append(e.edge_id)
                    perim_len_by_pid[pid] += e.length_m

        # Enclosed internal gap contact
        left_is_gap = e.left_face_id is not None and graph.faces[e.left_face_id].role == "ENCLOSED_GAP_FACE"
        right_is_gap = e.right_face_id is not None and graph.faces[e.right_face_id].role == "ENCLOSED_GAP_FACE"
        if left_is_gap or right_is_gap:
            facing_pids = (right_set if left_is_gap else set()) | (left_set if right_is_gap else set())
            for pid in sorted(facing_pids):
                if pid in gap_edges_by_pid:
                    gap_edges_by_pid[pid].append(e.edge_id)
                    gap_len_by_pid[pid] += e.length_m

    # 2. Corner point touches from planar vertices
    for v in graph.vertices:
        vpids = [pid for pid in v.incident_parcel_ids if pid in lineage_by_pid]
        if len(vpids) < 2:
            continue
        for i in range(len(vpids)):
            a = vpids[i]
            for j in range(i + 1, len(vpids)):
                b = vpids[j]
                key = (a, b) if a < b else (b, a)
                pair_touch_verts.setdefault(key, set()).add(v.vertex_id)

    # 3. Raw overlaps from planar OVERLAP_FACEs
    for f in graph.faces:
        if f.role != "OVERLAP_FACE":
            continue
        fpids = [pid for pid in f.covering_parcel_ids if pid in lineage_by_pid]
        if len(fpids) < 2:
            continue
        for i in range(len(fpids)):
            a = fpids[i]
            for j in range(i + 1, len(fpids)):
                b = fpids[j]
                key = (a, b) if a < b else (b, a)
                pair_overlap_faces.setdefault(key, set()).add(f.face_id)

    # 4. Assemble sorted ParcelAdjacencyEdge records
    all_keys = sorted(set(pair_shared_edges.keys()) | set(pair_touch_verts.keys()) | set(pair_overlap_faces.keys()))
    adj_edges: list[ParcelAdjacencyEdge] = []
    views_accum: dict[int, list[ParcelAdjacencyNeighborView]] = {pid: [] for pid in included_pids}

    edge_neighbors_by_pid: dict[int, set[int]] = {pid: set() for pid in included_pids}
    touch_only_by_pid: dict[int, set[int]] = {pid: set() for pid in included_pids}
    overlap_neighbors_by_pid: dict[int, set[int]] = {pid: set() for pid in included_pids}
    shared_len_total_by_pid: dict[int, float] = {pid: 0.0 for pid in included_pids}

    c_shared = 0
    c_touch = 0
    c_overlap = 0
    c_shared_overlap = 0
    total_shared_len_m = 0.0

    for a, b in all_keys:
        se_ids = tuple(sorted(pair_shared_edges.get((a, b), set())))
        tv_ids = tuple(sorted(pair_touch_verts.get((a, b), set())))
        ov_ids = tuple(sorted(pair_overlap_faces.get((a, b), set())))

        se_len = round(sum(graph.edges[eid].length_m for eid in se_ids), 6) if se_ids else 0.0
        ov_area = round(sum(graph.faces[fid].area_sqm for fid in ov_ids), 6) if ov_ids else 0.0

        if se_ids and ov_ids:
            rel_type = "SHARED_EDGE_AND_OVERLAP"
            c_shared_overlap += 1
        elif ov_ids:
            rel_type = "OVERLAP"
            c_overlap += 1
        elif se_ids:
            rel_type = "SHARED_EDGE"
            c_shared += 1
        else:
            rel_type = "VERTEX_TOUCH"
            c_touch += 1

        if se_ids:
            edge_neighbors_by_pid[a].add(b)
            edge_neighbors_by_pid[b].add(a)
            shared_len_total_by_pid[a] += se_len
            shared_len_total_by_pid[b] += se_len
            total_shared_len_m += se_len
        if ov_ids:
            overlap_neighbors_by_pid[a].add(b)
            overlap_neighbors_by_pid[b].add(a)
        if rel_type == "VERTEX_TOUCH":
            touch_only_by_pid[a].add(b)
            touch_only_by_pid[b].add(a)

        la = lineage_by_pid[a]
        lb = lineage_by_pid[b]
        adj_edges.append(
            ParcelAdjacencyEdge(
                parcel_id_a=a,
                gat_no_a=la.gat_no,
                geom_version_id_a=la.geom_version_id,
                source_hash_a=la.source_hash,
                parcel_id_b=b,
                gat_no_b=lb.gat_no,
                geom_version_id_b=lb.geom_version_id,
                source_hash_b=lb.source_hash,
                relationship_type=rel_type,
                shared_edge_ids=se_ids,
                shared_edge_count=len(se_ids),
                shared_boundary_len_m=se_len,
                touch_vertex_ids=tv_ids,
                overlap_face_ids=ov_ids,
                overlap_area_sqm=ov_area,
                is_cross_village=False,
            )
        )

        views_accum[a].append(
            ParcelAdjacencyNeighborView(
                parcel_id=b,
                gat_no=lb.gat_no,
                geom_version_id=lb.geom_version_id,
                source_hash=lb.source_hash,
                relationship_type=rel_type,
                shared_edge_ids=se_ids,
                shared_edge_count=len(se_ids),
                shared_boundary_len_m=se_len,
                touch_vertex_ids=tv_ids,
                overlap_face_ids=ov_ids,
                overlap_area_sqm=ov_area,
            )
        )
        views_accum[b].append(
            ParcelAdjacencyNeighborView(
                parcel_id=a,
                gat_no=la.gat_no,
                geom_version_id=la.geom_version_id,
                source_hash=la.source_hash,
                relationship_type=rel_type,
                shared_edge_ids=se_ids,
                shared_edge_count=len(se_ids),
                shared_boundary_len_m=se_len,
                touch_vertex_ids=tv_ids,
                overlap_face_ids=ov_ids,
                overlap_area_sqm=ov_area,
            )
        )

    # 5. Filter near-misses strictly apart (NON-ADJACENT proximity diagnostics only)
    near_miss_out: list[NearMissNonAdjacentPair] = []
    min_nm_dist_by_pair: dict[tuple[int, int], float] = {}
    for nm in graph.near_misses:
        if nm.parcel_id_a not in lineage_by_pid or nm.parcel_id_b not in lineage_by_pid:
            continue
        a, b = (nm.parcel_id_a, nm.parcel_id_b) if nm.parcel_id_a < nm.parcel_id_b else (nm.parcel_id_b, nm.parcel_id_a)
        key = (a, b)
        # Skip if already connected by a shared edge or overlap; corner vertex touch also already resolved
        if key in pair_shared_edges or key in pair_overlap_faces or key in pair_touch_verts:
            continue
        prev = min_nm_dist_by_pair.get(key)
        if prev is None or nm.distance_m < prev:
            min_nm_dist_by_pair[key] = nm.distance_m

    for (a, b) in sorted(min_nm_dist_by_pair.keys()):
        la = lineage_by_pid[a]
        lb = lineage_by_pid[b]
        near_miss_out.append(
            NearMissNonAdjacentPair(
                parcel_id_a=a,
                gat_no_a=la.gat_no,
                geom_version_id_a=la.geom_version_id,
                source_hash_a=la.source_hash,
                parcel_id_b=b,
                gat_no_b=lb.gat_no,
                geom_version_id_b=lb.geom_version_id,
                source_hash_b=lb.source_hash,
                min_vertex_distance_m=round(min_nm_dist_by_pair[(a, b)], 6),
            )
        )

    # 6. Assemble parcel topology profiles and anomaly flags
    profiles: list[ParcelTopologyProfile] = []
    profile_by_pid: dict[int, ParcelTopologyProfile] = {}
    anomalies: list[NeighborAnomaly] = []
    border_count = 0
    isolated_count = 0

    for pid in included_pids:
        lin = lineage_by_pid[pid]
        e_nbs = tuple(sorted(edge_neighbors_by_pid[pid]))
        vt_nbs = tuple(sorted(touch_only_by_pid[pid]))
        ov_nbs = tuple(sorted(overlap_neighbors_by_pid[pid]))
        perim_eids = tuple(sorted(perim_edges_by_pid[pid]))
        perim_m = round(perim_len_by_pid[pid], 6)
        gap_eids = tuple(sorted(gap_edges_by_pid[pid]))
        gap_m = round(gap_len_by_pid[pid], 6)
        is_border = len(perim_eids) > 0
        if is_border:
            border_count += 1

        zero_edge_or_ov = (len(e_nbs) == 0 and len(ov_nbs) == 0)
        is_iso = zero_edge_or_ov and (not cfg.include_vertex_touch_in_isolated_check or len(vt_nbs) == 0)
        if is_iso:
            isolated_count += 1

        prof = ParcelTopologyProfile(
            parcel_id=pid,
            gat_no=lin.gat_no,
            geom_version_id=lin.geom_version_id,
            source_hash=lin.source_hash,
            edge_neighbor_ids=e_nbs,
            vertex_touch_only_ids=vt_nbs,
            overlap_neighbor_ids=ov_nbs,
            total_shared_boundary_len_m=round(shared_len_total_by_pid[pid], 6),
            is_village_border=is_border,
            perimeter_edge_ids=perim_eids,
            perimeter_exposure_m=perim_m,
            enclosed_gap_edge_ids=gap_eids,
            enclosed_gap_exposure_m=gap_m,
            is_isolated=is_iso,
            has_zero_edge_neighbors=zero_edge_or_ov,
        )
        profiles.append(prof)
        profile_by_pid[pid] = prof

        edge_or_ov_cnt = len(set(e_nbs) | set(ov_nbs))
        if is_iso:
            anomalies.append(
                NeighborAnomaly(
                    village_code=graph.village_code,
                    parcel_id=pid,
                    gat_no=lin.gat_no,
                    geom_version_id=lin.geom_version_id,
                    source_hash=lin.source_hash,
                    anomaly_category="ISOLATED_PARCEL",
                    severity="HIGH",
                    neighbor_count=0,
                    diagnostic_msg=f"Gat {lin.gat_no} has 0 shared edges, 0 corner touches, and 0 overlaps",
                    recommended_action="CHECK_MISSING_CORRIDOR_OR_CRS_OFFSET",
                )
            )
        elif zero_edge_or_ov and len(vt_nbs) > 0:
            anomalies.append(
                NeighborAnomaly(
                    village_code=graph.village_code,
                    parcel_id=pid,
                    gat_no=lin.gat_no,
                    geom_version_id=lin.geom_version_id,
                    source_hash=lin.source_hash,
                    anomaly_category="VERTEX_TOUCH_ONLY_PARCEL",
                    severity="MEDIUM",
                    neighbor_count=len(vt_nbs),
                    diagnostic_msg=f"Gat {lin.gat_no} touches {len(vt_nbs)} neighbor(s) at corners only (0 shared edges)",
                    recommended_action="INSPECT_SURROUNDING_GAP_OR_SLIVER",
                )
            )
        elif edge_or_ov_cnt > cfg.high_neighbor_threshold:
            anomalies.append(
                NeighborAnomaly(
                    village_code=graph.village_code,
                    parcel_id=pid,
                    gat_no=lin.gat_no,
                    geom_version_id=lin.geom_version_id,
                    source_hash=lin.source_hash,
                    anomaly_category="HIGH_NEIGHBOR_HUB",
                    severity="MEDIUM",
                    neighbor_count=edge_or_ov_cnt,
                    diagnostic_msg=(
                        f"Gat {lin.gat_no} contacts {edge_or_ov_cnt} edge/overlap neighbors "
                        f"(> threshold {cfg.high_neighbor_threshold})"
                    ),
                    recommended_action="VERIFY_CORRIDOR_OR_LARGE_GAT_BOUNDARY",
                )
            )

    views_by_pid = {
        pid: tuple(sorted(vlist, key=lambda v: v.parcel_id))
        for pid, vlist in views_accum.items()
    }

    hasher = hashlib.sha256()
    hasher.update(f"{ADJACENCY_ALGORITHM_VERSION}:{graph.village_code}:{graph.graph_hash}:".encode())
    for ae in adj_edges:
        hasher.update(
            f"{ae.parcel_id_a}-{ae.parcel_id_b}:{ae.relationship_type}:{ae.shared_boundary_len_m:.6f}:{ae.overlap_area_sqm:.6f};".encode()
        )

    return VillageAdjacencyReport(
        village_id=graph.village_id,
        village_code=graph.village_code,
        village_name_en=graph.village_name_en,
        metric_epsg=graph.metric_epsg,
        algorithm_version=ADJACENCY_ALGORITHM_VERSION,
        planar_graph_hash=graph.graph_hash,
        built_at_utc=datetime.now(timezone.utc),
        edges=tuple(adj_edges),
        parcel_profiles=tuple(profiles),
        anomalies=tuple(anomalies),
        near_miss_pairs=tuple(near_miss_out),
        parcel_count=len(profiles),
        adjacency_pair_count=len(adj_edges),
        shared_edge_pair_count=c_shared,
        vertex_touch_pair_count=c_touch,
        overlap_pair_count=c_overlap,
        shared_edge_and_overlap_pair_count=c_shared_overlap,
        border_parcel_count=border_count,
        isolated_parcel_count=isolated_count,
        anomaly_count=len(anomalies),
        near_miss_pair_count=len(near_miss_out),
        total_shared_boundary_len_m=round(total_shared_len_m, 6),
        adjacency_hash=hasher.hexdigest(),
        _views_by_pid=views_by_pid,
        _profile_by_pid=profile_by_pid,
    )


def get_parcel_neighbors(
    report: VillageAdjacencyReport,
    parcel_id: int,
    *,
    include_vertex_touch: bool = False,
    include_overlaps: bool = True,
) -> tuple[ParcelAdjacencyNeighborView, ...]:
    """Return topological neighbor contacts for parcel_id (never includes non-adjacent near-misses)."""
    views = report._views_by_pid.get(int(parcel_id), ())
    allowed = {"SHARED_EDGE"}
    if include_vertex_touch:
        allowed.add("VERTEX_TOUCH")
    if include_overlaps:
        allowed.update({"OVERLAP", "SHARED_EDGE_AND_OVERLAP"})
    return tuple(v for v in views if v.relationship_type in allowed)


def get_isolated_parcels(report: VillageAdjacencyReport) -> tuple[ParcelTopologyProfile, ...]:
    """Return parcels classified as isolated (zero topological neighbors)."""
    return tuple(p for p in report.parcel_profiles if p.is_isolated)


def get_unexpected_neighbor_anomalies(report: VillageAdjacencyReport) -> tuple[NeighborAnomaly, ...]:
    """Return all unexpected neighbor-count diagnostic anomalies in the village."""
    return report.anomalies


def get_village_border_parcels(report: VillageAdjacencyReport) -> tuple[ParcelTopologyProfile, ...]:
    """Return parcels sharing at least one edge along the outer village hull."""
    return tuple(p for p in report.parcel_profiles if p.is_village_border)
