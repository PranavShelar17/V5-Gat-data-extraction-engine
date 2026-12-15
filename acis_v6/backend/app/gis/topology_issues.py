"""Module 5 — Independent Gap & Overlap Detection Engine (ACIS V6 Phase 4.6).

Strictly implements: Detection != Correction.
- Detects enclosed gaps directly from Phase 4.4 `VillagePlanarGraph` (`ENCLOSED_GAP_FACE`)
  without deleting micro-gaps or misclassifying wide road/canal separations.
- Separately evaluates disconnected component corridors (`component_separations`) using
  Phase 4.5 adjacency / graph connectivity so legitimate road/canal separations remain
  distinct from digitization cracks.
- Performs independent `STRtree` pairwise intersection sweeps in projected metric UTM
  over immutable `RawParcelContext` copies and cross-validates against planar `OVERLAP_FACE`
  coverage using exact inclusion-exclusion weighting.
- Preserves full parcel, geometry-version, source-hash, face, and edge lineage.
- Zero clipping (`difference()`), zero deletion, zero vertex snapping.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
from typing import Protocol, Sequence

from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import orient, unary_union
from shapely.strtree import STRtree

from app.gis.adjacency import VillageAdjacencyReport
from app.gis.planar_graph import SourceParcelLineage, VillagePlanarGraph
from app.gis.raw_geometry import RawVillageDataset

TOPOLOGY_ISSUES_ALGORITHM_VERSION = "v6_topology_issues_1.0"


class TopologyParcelLike(Protocol):
    parcel_id: int
    gat_no: str
    geom_utm: BaseGeometry
    parcel_kind: str
    geom_version_id: int | None
    source_hash: str | None


@dataclass(frozen=True)
class TopologyDetectionConfig:
    """Configurable metric thresholds for gap, overlap, and separation classification."""

    min_gap_area_sqm: float = 0.05
    large_gap_area_sqm: float = 250.0
    sliver_compactness_max: float = 0.15
    sliver_max_width_m: float = 2.0
    corridor_gap_min_width_m: float = 4.0
    corridor_gap_min_aspect_ratio: float = 4.0
    corridor_gap_min_neighbor_parcels: int = 4
    component_corridor_min_sep_m: float = 3.0

    min_overlap_area_sqm: float = 0.05
    medium_overlap_area_sqm: float = 1.0
    high_overlap_area_sqm: float = 100.0
    duplicate_coverage_pct: float = 85.0


@dataclass(frozen=True)
class ParcelRefLineage:
    """Preserved source lineage reference attached to every detected topology issue."""

    parcel_id: int
    gat_no: str
    parcel_kind: str
    geom_version_id: int | None
    source_hash: str | None


@dataclass(frozen=True)
class GapIssueRecord:
    """Detected enclosed gap polygon inside a village (never clipped or deleted)."""

    village_code: str
    gap_id: int
    face_id: int
    gap_category: str  # 'MICRO_GAP_NOISE' | 'GAP_SLIVER' | 'CORRIDOR_SEPARATION_GAP' | 'LARGE_UNCOVERED_GAP'
    severity: str  # 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO'
    geom_utm: Polygon
    area_sqm: float
    perimeter_m: float
    compactness: float
    minor_width_m: float
    major_len_m: float
    aspect_ratio: float
    bounding_edge_ids: tuple[int, ...]
    adjacent_parcels: tuple[ParcelRefLineage, ...]
    detection_method: str
    review_status: str
    diagnostic_msg: str
    recommended_action: str
    issue_hash: str


@dataclass(frozen=True)
class ComponentSeparationRecord:
    """Minimum separation measured between disconnected parcel components (never merged)."""

    village_code: str
    component_index: int
    nearest_component_index: int
    parcel_count: int
    parcel_ids: tuple[int, ...]
    min_separation_m: float
    separation_category: str  # 'LEGITIMATE_CORRIDOR_SEPARATION' | 'NARROW_COMPONENT_GAP_CANDIDATE'
    severity: str
    diagnostic_msg: str
    recommended_action: str


@dataclass(frozen=True)
class OverlapIssueRecord:
    """Detected 2D pairwise parcel overlap (cross-checked between STRtree & planar graph)."""

    village_code: str
    overlap_id: int
    overlap_category: str  # 'MICRO_OVERLAP_NOISE' | 'PARCEL_OVERLAP' | 'DUPLICATE_COVERAGE'
    severity: str  # 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
    parcel_a: ParcelRefLineage
    parcel_b: ParcelRefLineage
    geom_utm: BaseGeometry
    area_sqm: float
    perimeter_m: float
    area_a_sqm: float
    area_b_sqm: float
    overlap_ratio_min_pct: float
    planar_face_ids: tuple[int, ...]
    planar_reported_area_sqm: float
    area_delta_sqm: float
    detection_method: str
    review_status: str
    diagnostic_msg: str
    recommended_action: str
    issue_hash: str


@dataclass(frozen=True)
class VillageTopologyIssuesReport:
    """Complete deterministic gap, separation, and overlap report for a village."""

    village_id: int | None
    village_code: str
    village_name_en: str
    metric_epsg: int
    algorithm_version: str
    planar_graph_hash: str
    evaluated_at_utc: datetime
    gaps: tuple[GapIssueRecord, ...]
    component_separations: tuple[ComponentSeparationRecord, ...]
    overlaps: tuple[OverlapIssueRecord, ...]
    gap_count: int
    micro_gap_count: int
    gap_sliver_count: int
    corridor_separation_gap_count: int
    large_uncovered_gap_count: int
    total_gap_area_sqm: float
    overlap_count: int
    micro_overlap_count: int
    parcel_overlap_count: int
    duplicate_coverage_count: int
    total_pairwise_overlap_area_sqm: float
    planar_overlap_footprint_sqm: float
    planar_weighted_overlap_area_sqm: float
    planar_vs_strtree_area_diff_sqm: float
    legitimate_corridor_component_count: int
    narrow_component_gap_count: int
    report_hash: str

    def summary(self) -> dict:
        return {
            "village_code": self.village_code,
            "village_name_en": self.village_name_en,
            "metric_epsg": self.metric_epsg,
            "algorithm_version": self.algorithm_version,
            "planar_graph_hash": self.planar_graph_hash,
            "gaps": self.gap_count,
            "micro_gaps": self.micro_gap_count,
            "gap_slivers": self.gap_sliver_count,
            "corridor_separation_gaps": self.corridor_separation_gap_count,
            "large_uncovered_gaps": self.large_uncovered_gap_count,
            "total_gap_area_sqm": self.total_gap_area_sqm,
            "overlaps": self.overlap_count,
            "micro_overlaps": self.micro_overlap_count,
            "parcel_overlaps": self.parcel_overlap_count,
            "duplicate_coverages": self.duplicate_coverage_count,
            "total_pairwise_overlap_area_sqm": self.total_pairwise_overlap_area_sqm,
            "planar_overlap_footprint_sqm": self.planar_overlap_footprint_sqm,
            "planar_vs_strtree_area_diff_sqm": self.planar_vs_strtree_area_diff_sqm,
            "legitimate_corridor_components": self.legitimate_corridor_component_count,
            "narrow_component_gaps": self.narrow_component_gap_count,
            "report_hash": self.report_hash,
        }


def _mrr_dimensions(geom: BaseGeometry) -> tuple[float, float, float]:
    """Compute (major_len_m, minor_width_m, aspect_ratio) via minimum_rotated_rectangle."""
    area = float(geom.area)
    perim = float(geom.length)
    if area <= 0.0:
        return 0.0, 0.0, 1.0
    mrr = geom.minimum_rotated_rectangle
    if isinstance(mrr, Polygon):
        coords = list(mrr.exterior.coords)
        if len(coords) >= 4:
            lengths = []
            for i in range(4):
                x0, y0 = coords[i][0], coords[i][1]
                x1, y1 = coords[i + 1][0], coords[i + 1][1]
                lengths.append(math.hypot(x1 - x0, y1 - y0))
            major = max(lengths)
            minor = min(lengths)
            if major > 1e-12:
                return major, minor, major / max(minor, 1e-12)
    width_proxy = (2.0 * area) / max(perim, 1e-12)
    len_proxy = max(width_proxy, area / max(width_proxy, 1e-12))
    return len_proxy, width_proxy, len_proxy / max(width_proxy, 1e-12)


def _extract_2d_part(geom: BaseGeometry) -> BaseGeometry | None:
    """Extract only 2D polygonal components from an intersection geometry."""
    if geom.is_empty:
        return None
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom if float(geom.area) > 0.0 else None
    if hasattr(geom, "geoms"):
        polys: list[Polygon] = []
        for g in geom.geoms:
            if isinstance(g, Polygon) and float(g.area) > 0.0:
                polys.append(g)
            elif isinstance(g, MultiPolygon):
                polys.extend([p for p in g.geoms if float(p.area) > 0.0])
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    return None


def _compute_parcel_components(
    pids: Sequence[int],
    graph: VillagePlanarGraph,
) -> list[list[int]]:
    """Group parcels into connected topological components (edges + touches + overlaps)."""
    adj: dict[int, set[int]] = {pid: set() for pid in pids}
    for e in graph.edges:
        both = [pid for pid in e.provenance_parcel_ids if pid in adj]
        if len(both) >= 2:
            anchor = both[0]
            for other in both[1:]:
                adj[anchor].add(other)
                adj[other].add(anchor)
    for f in graph.faces:
        if f.role == "OVERLAP_FACE" and len(f.covering_parcel_ids) >= 2:
            cov = [pid for pid in f.covering_parcel_ids if pid in adj]
            if len(cov) >= 2:
                anchor = cov[0]
                for other in cov[1:]:
                    adj[anchor].add(other)
                    adj[other].add(anchor)
    for v in graph.vertices:
        vpids = [pid for pid in v.incident_parcel_ids if pid in adj]
        if len(vpids) >= 2:
            anchor = vpids[0]
            for other in vpids[1:]:
                adj[anchor].add(other)
                adj[other].add(anchor)

    visited: set[int] = set()
    comps: list[list[int]] = []
    for pid in pids:
        if pid in visited:
            continue
        q = deque([pid])
        visited.add(pid)
        comp: list[int] = []
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        comp.sort()
        comps.append(comp)
    comps.sort(key=lambda c: (-len(c), c[0]))
    return comps


def detect_topology_issues(
    parcels: Sequence[TopologyParcelLike],
    graph: VillagePlanarGraph,
    adjacency: VillageAdjacencyReport | None = None,
    *,
    config: TopologyDetectionConfig | None = None,
) -> VillageTopologyIssuesReport:
    """Detect enclosed gaps, corridor separations, and pairwise parcel overlaps without modifying geometry."""
    cfg = config or TopologyDetectionConfig()
    lineage_by_pid: dict[int, SourceParcelLineage] = {
        lin.parcel_id: lin for lin in graph.source_parcels
    }
    parcel_geom_by_pid: dict[int, BaseGeometry] = {}
    parcel_ref_by_pid: dict[int, ParcelRefLineage] = {}

    for p in parcels:
        pid = int(p.parcel_id)
        if p.geom_utm is None or p.geom_utm.is_empty:
            continue
        parcel_geom_by_pid[pid] = p.geom_utm
        parcel_ref_by_pid[pid] = ParcelRefLineage(
            parcel_id=pid,
            gat_no=str(p.gat_no or ""),
            parcel_kind=p.parcel_kind,
            geom_version_id=p.geom_version_id,
            source_hash=p.source_hash,
        )

    # 1. Enclosed Gap Detection & Distinct Classification
    gaps: list[GapIssueRecord] = []
    gap_idx = 0
    for face in graph.faces:
        if face.role != "ENCLOSED_GAP_FACE":
            continue
        adj_pids: set[int] = set()
        for eid in face.boundary_edge_ids:
            edge = graph.edges[eid]
            adj_pids.update(edge.left_parcel_ids)
            adj_pids.update(edge.right_parcel_ids)
        adj_refs = tuple(
            parcel_ref_by_pid[pid]
            for pid in sorted(adj_pids)
            if pid in parcel_ref_by_pid
        )
        major_len, minor_width, aspect = _mrr_dimensions(face.geom)
        area = face.area_sqm
        perim = face.perimeter_m
        comp = face.compactness

        if area < cfg.min_gap_area_sqm:
            cat = "MICRO_GAP_NOISE"
            sev = "LOW"
            action = "IGNORE_BELOW_TOLERANCE_MONITOR"
            msg = f"Micro enclosed gap ({area:.4f} sqm < {cfg.min_gap_area_sqm} sqm); kept intact without snapping"
        elif area < cfg.large_gap_area_sqm or (
            comp < cfg.sliver_compactness_max and minor_width < cfg.sliver_max_width_m
        ):
            cat = "GAP_SLIVER"
            sev = "MEDIUM" if area >= 5.0 else "LOW"
            action = "INSPECT_DIGITIZATION_CRACK"
            msg = (
                f"Narrow enclosed gap sliver ({area:.2f} sqm, width={minor_width:.2f} m, C={comp:.4f}) "
                f"bounded by {len(adj_refs)} parcel(s)"
            )
        elif (
            minor_width >= cfg.corridor_gap_min_width_m
            and aspect >= cfg.corridor_gap_min_aspect_ratio
            and len(adj_refs) >= cfg.corridor_gap_min_neighbor_parcels
        ):
            cat = "CORRIDOR_SEPARATION_GAP"
            sev = "INFO"
            action = "CHECK_UNMAPPED_ROAD_CANAL_CORRIDOR"
            msg = (
                f"Linear enclosed corridor gap ({area:.1f} sqm, {major_len:.1f}x{minor_width:.1f} m, "
                f"aspect={aspect:.1f}) bordering {len(adj_refs)} parcels"
            )
        else:
            cat = "LARGE_UNCOVERED_GAP"
            sev = "HIGH"
            action = "AUDIT_MISSING_GAT_OR_WMS_PARCEL"
            msg = (
                f"Large uncovered interior gap ({area:.1f} sqm, {major_len:.1f}x{minor_width:.1f} m) "
                f"surrounded by {len(adj_refs)} parcel(s)"
            )

        gaps.append(
            GapIssueRecord(
                village_code=graph.village_code,
                gap_id=gap_idx,
                face_id=face.face_id,
                gap_category=cat,
                severity=sev,
                geom_utm=face.geom,
                area_sqm=round(area, 6),
                perimeter_m=round(perim, 6),
                compactness=round(comp, 6),
                minor_width_m=round(minor_width, 4),
                major_len_m=round(major_len, 4),
                aspect_ratio=round(aspect, 3),
                bounding_edge_ids=face.boundary_edge_ids,
                adjacent_parcels=adj_refs,
                detection_method="PLANAR_ENCLOSED_FACE",
                review_status="UNREVIEWED",
                diagnostic_msg=msg,
                recommended_action=action,
                issue_hash=face.face_hash,
            )
        )
        gap_idx += 1

    # 2. Disconnected Component Separation Diagnostics (Distinguishing Legitimate Corridor Gaps)
    included_pids = sorted(
        lin.parcel_id for lin in graph.source_parcels if lin.is_included and lin.parcel_id in parcel_geom_by_pid
    )
    comps = _compute_parcel_components(included_pids, graph)
    comp_separations: list[ComponentSeparationRecord] = []
    if len(comps) > 1:
        comp_unions = [unary_union([parcel_geom_by_pid[pid] for pid in c]) for c in comps]
        for idx in range(1, len(comps)):
            best_dist = float("inf")
            best_other = 0
            ug = comp_unions[idx]
            for j in range(len(comps)):
                if j == idx:
                    continue
                d = float(ug.distance(comp_unions[j]))
                if d < best_dist:
                    best_dist = d
                    best_other = j
            if best_dist >= cfg.component_corridor_min_sep_m:
                sep_cat = "LEGITIMATE_CORRIDOR_SEPARATION"
                sep_sev = "INFO"
                sep_act = "RETAIN_PUBLIC_CORRIDOR_SEPARATION"
                sep_msg = (
                    f"Component #{idx} ({len(comps[idx])} parcel(s)) separated by {best_dist:.2f} m "
                    f"from component #{best_other} (consistent with road/canal/nalla corridor)"
                )
            else:
                sep_cat = "NARROW_COMPONENT_GAP_CANDIDATE"
                sep_sev = "MEDIUM"
                sep_act = "INSPECT_BLOCK_SHIFT_OR_CRACK"
                sep_msg = (
                    f"Component #{idx} ({len(comps[idx])} parcel(s)) separated by narrow {best_dist:.3f} m "
                    f"gap (< {cfg.component_corridor_min_sep_m} m) from component #{best_other}"
                )
            comp_separations.append(
                ComponentSeparationRecord(
                    village_code=graph.village_code,
                    component_index=idx,
                    nearest_component_index=best_other,
                    parcel_count=len(comps[idx]),
                    parcel_ids=tuple(comps[idx]),
                    min_separation_m=round(best_dist, 4),
                    separation_category=sep_cat,
                    severity=sep_sev,
                    diagnostic_msg=sep_msg,
                    recommended_action=sep_act,
                )
            )

    # 3. Independent STRtree Pairwise Overlap Sweep Cross-Checked With Planar Graph
    planar_pair_faces: dict[tuple[int, int], list[int]] = {}
    planar_footprint_sqm = 0.0
    planar_weighted_sqm = 0.0
    for f in graph.faces:
        if f.role != "OVERLAP_FACE" or len(f.covering_parcel_ids) < 2:
            continue
        k = len(f.covering_parcel_ids)
        planar_footprint_sqm += f.area_sqm
        planar_weighted_sqm += f.area_sqm * (k * (k - 1) / 2.0)
        fpids = f.covering_parcel_ids
        for i in range(len(fpids)):
            for j in range(i + 1, len(fpids)):
                key = (fpids[i], fpids[j]) if fpids[i] < fpids[j] else (fpids[j], fpids[i])
                planar_pair_faces.setdefault(key, []).append(f.face_id)

    overlaps: list[OverlapIssueRecord] = []
    if len(included_pids) >= 2:
        geoms_ordered = [parcel_geom_by_pid[pid] for pid in included_pids]
        tree = STRtree(geoms_ordered)
        candidate_pairs: set[tuple[int, int]] = set()
        for i, geom_a in enumerate(geoms_ordered):
            for j in tree.query(geom_a, predicate="intersects"):
                j_int = int(j)
                if j_int <= i:
                    continue
                candidate_pairs.add((i, j_int))

        ov_idx = 0
        for i, j in sorted(candidate_pairs):
            pid_a = included_pids[i]
            pid_b = included_pids[j]
            geom_a = geoms_ordered[i]
            geom_b = geoms_ordered[j]
            inter_raw = geom_a.intersection(geom_b)
            inter_2d = _extract_2d_part(inter_raw)
            if inter_2d is None:
                continue
            ov_area = float(inter_2d.area)
            if ov_area <= 1e-9:
                continue
            ov_perim = float(inter_2d.length)
            area_a = float(geom_a.area)
            area_b = float(geom_b.area)
            ratio_pct = (ov_area / max(min(area_a, area_b), 1e-12)) * 100.0

            pf_ids = tuple(sorted(planar_pair_faces.get((pid_a, pid_b), [])))
            planar_pair_area = sum(graph.faces[fid].area_sqm for fid in pf_ids)
            delta_sqm = abs(ov_area - planar_pair_area)

            if ov_area < cfg.min_overlap_area_sqm:
                ov_cat = "MICRO_OVERLAP_NOISE"
                ov_sev = "LOW"
                ov_act = "MONITOR_MICRO_INTERSECTION"
            elif ratio_pct >= cfg.duplicate_coverage_pct:
                ov_cat = "DUPLICATE_COVERAGE"
                ov_sev = "CRITICAL"
                ov_act = "AUDIT_DUPLICATE_GAT_CLAIM"
            else:
                ov_cat = "PARCEL_OVERLAP"
                if ov_area >= cfg.high_overlap_area_sqm:
                    ov_sev = "HIGH"
                elif ov_area >= cfg.medium_overlap_area_sqm:
                    ov_sev = "MEDIUM"
                else:
                    ov_sev = "LOW"
                ov_act = "FLAG_SHARED_EDGE_RECONCILIATION"

            ref_a = parcel_ref_by_pid[pid_a]
            ref_b = parcel_ref_by_pid[pid_b]
            method = "PLANAR_AND_STRTREE" if pf_ids else "STRTREE_PAIRWISE_ONLY"
            msg = (
                f"Parcels Gat {ref_a.gat_no} & Gat {ref_b.gat_no} overlap by {ov_area:.2f} sqm "
                f"({ratio_pct:.1f}% of smaller parcel)"
            )
            overlaps.append(
                OverlapIssueRecord(
                    village_code=graph.village_code,
                    overlap_id=ov_idx,
                    overlap_category=ov_cat,
                    severity=ov_sev,
                    parcel_a=ref_a,
                    parcel_b=ref_b,
                    geom_utm=inter_2d,
                    area_sqm=round(ov_area, 6),
                    perimeter_m=round(ov_perim, 6),
                    area_a_sqm=round(area_a, 4),
                    area_b_sqm=round(area_b, 4),
                    overlap_ratio_min_pct=round(ratio_pct, 3),
                    planar_face_ids=pf_ids,
                    planar_reported_area_sqm=round(planar_pair_area, 6),
                    area_delta_sqm=round(delta_sqm, 6),
                    detection_method=method,
                    review_status="UNREVIEWED",
                    diagnostic_msg=msg,
                    recommended_action=ov_act,
                    issue_hash=hashlib.sha256(inter_2d.wkb).hexdigest(),
                )
            )
            ov_idx += 1

    total_gap_area = round(sum(g.area_sqm for g in gaps), 6)
    total_pairwise_ov_area = round(sum(o.area_sqm for o in overlaps), 6)
    planar_footprint_r = round(planar_footprint_sqm, 6)
    planar_weighted_r = round(planar_weighted_sqm, 6)
    area_diff = round(abs(total_pairwise_ov_area - planar_weighted_r), 6)

    hasher = hashlib.sha256()
    hasher.update(f"{TOPOLOGY_ISSUES_ALGORITHM_VERSION}:{graph.village_code}:{graph.graph_hash}:".encode())
    for g in gaps:
        hasher.update(f"G:{g.face_id}:{g.gap_category}:{g.area_sqm:.6f};".encode())
    for o in overlaps:
        hasher.update(f"O:{o.parcel_a.parcel_id}-{o.parcel_b.parcel_id}:{o.overlap_category}:{o.area_sqm:.6f};".encode())

    return VillageTopologyIssuesReport(
        village_id=graph.village_id,
        village_code=graph.village_code,
        village_name_en=graph.village_name_en,
        metric_epsg=graph.metric_epsg,
        algorithm_version=TOPOLOGY_ISSUES_ALGORITHM_VERSION,
        planar_graph_hash=graph.graph_hash,
        evaluated_at_utc=datetime.now(timezone.utc),
        gaps=tuple(gaps),
        component_separations=tuple(comp_separations),
        overlaps=tuple(overlaps),
        gap_count=len(gaps),
        micro_gap_count=sum(1 for g in gaps if g.gap_category == "MICRO_GAP_NOISE"),
        gap_sliver_count=sum(1 for g in gaps if g.gap_category == "GAP_SLIVER"),
        corridor_separation_gap_count=sum(1 for g in gaps if g.gap_category == "CORRIDOR_SEPARATION_GAP"),
        large_uncovered_gap_count=sum(1 for g in gaps if g.gap_category == "LARGE_UNCOVERED_GAP"),
        total_gap_area_sqm=total_gap_area,
        overlap_count=len(overlaps),
        micro_overlap_count=sum(1 for o in overlaps if o.overlap_category == "MICRO_OVERLAP_NOISE"),
        parcel_overlap_count=sum(1 for o in overlaps if o.overlap_category == "PARCEL_OVERLAP"),
        duplicate_coverage_count=sum(1 for o in overlaps if o.overlap_category == "DUPLICATE_COVERAGE"),
        total_pairwise_overlap_area_sqm=total_pairwise_ov_area,
        planar_overlap_footprint_sqm=planar_footprint_r,
        planar_weighted_overlap_area_sqm=planar_weighted_r,
        planar_vs_strtree_area_diff_sqm=area_diff,
        legitimate_corridor_component_count=sum(
            1 for cs in comp_separations if cs.separation_category == "LEGITIMATE_CORRIDOR_SEPARATION"
        ),
        narrow_component_gap_count=sum(
            1 for cs in comp_separations if cs.separation_category == "NARROW_COMPONENT_GAP_CANDIDATE"
        ),
        report_hash=hasher.hexdigest(),
    )


def detect_village_topology_issues(
    dataset: RawVillageDataset,
    graph: VillagePlanarGraph,
    adjacency: VillageAdjacencyReport | None = None,
    *,
    config: TopologyDetectionConfig | None = None,
) -> VillageTopologyIssuesReport:
    """Convenience wrapper executing Module 5 directly on a RawVillageDataset + VillagePlanarGraph."""
    return detect_topology_issues(dataset.parcels, graph, adjacency, config=config)
