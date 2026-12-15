"""Module 7 — Cross-Village Seam Analysis & Historical Baseline Comparison (ACIS V6 Phase 4.7).

Establishes the authoritative raw cross-village seam baseline (`RAW_BHUNAKSHA`)
strictly without clipping, snapping, merging, or arbitrating boundary ownership:
- Identifies matching seams (`SHARED_EDGE`), border overlaps (`BORDER_OVERLAP`),
  border gaps (`BORDER_GAP`), wide unmapped corridors (`WIDE_CORRIDOR_SEPARATION`),
  endpoint mismatches (`ENDPOINT_MISMATCH`), disconnected segments (`DISCONNECTED_SEGMENT`),
  and duplicate overlapping edges (`DUPLICATE_SEGMENT`).
- Compares raw seams read-only against historical V4/V5 audit CSVs while preserving
  full village, parcel, geometry-version, source-hash, and planar-edge lineage.
- Clearly separates topological geometric consistency in BhuNaksha space from
  independently verified positional ground accuracy, flagging every seam lacking
  reliable GCP references.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
from typing import Iterable, Sequence

from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.strtree import STRtree

from app.gis.adjacency import VillageAdjacencyReport
from app.gis.planar_graph import PlanarEdge, SourceParcelLineage, VillagePlanarGraph
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.gis.topology_issues import ParcelRefLineage

VILLAGE_SEAMS_ALGORITHM_VERSION = "v6_village_seams_1.0"


@dataclass(frozen=True)
class SeamAnalysisConfig:
    """Configurable metric UTM tolerances for cross-village seam detection."""

    max_seam_probe_m: float = 150.0
    shared_edge_match_tol_m: float = 0.50
    border_gap_max_m: float = 25.0
    endpoint_mismatch_warn_m: float = 1.0
    min_segment_len_m: float = 0.05
    min_overlap_sqm: float = 0.05
    raw_conflict_threshold_ha: float = 0.01


@dataclass(frozen=True)
class BorderEdgeLineage:
    """Preserved outer-hull planar edge reference for one village seam."""

    edge_id: int
    length_m: float
    parcel_ids: tuple[int, ...]
    gat_nos: tuple[str, ...]
    geom_version_ids: tuple[int, ...]


@dataclass(frozen=True)
class V5SeamReference:
    """Read-only historical seam validation baseline from V5 CSV outputs."""

    village_a: str
    village_b: str
    status_a: str
    status_b: str
    shared_len_m: float
    overlap_ha: float
    seam_mismatch_m: float
    seam_ok: bool


@dataclass(frozen=True)
class V5VillageAuditReference:
    """Read-only per-village V5 accuracy & trimming metadata."""

    village_name: str
    method: str | None
    global_shift_m: float | None
    seam_trimmed_ha: float | None
    overlap_pct: float | None
    area_change_pct: float | None
    control_point_count: int
    independent_validation_count: int
    validation_status: str | None


@dataclass(frozen=True)
class CrossVillageOverlapPair:
    """Conflicting parcel pair across a cross-village overlap (never arbitrated)."""

    parcel_a: ParcelRefLineage
    parcel_b: ParcelRefLineage
    overlap_area_sqm: float
    geom_utm: BaseGeometry


@dataclass(frozen=True)
class SeamSegmentRecord:
    """Segment-level geometric classification along a village seam."""

    segment_id: int
    segment_type: str  # 'SHARED_EDGE' | 'BORDER_OVERLAP' | 'BORDER_GAP' | 'ENDPOINT_MISMATCH' | 'DISCONNECTED_SEGMENT' | 'DUPLICATE_SEGMENT'
    geom_utm: BaseGeometry
    length_m: float
    overlap_sqm: float
    gap_width_m: float | None
    edge_ids_a: tuple[int, ...]
    edge_ids_b: tuple[int, ...]
    parcels_a: tuple[ParcelRefLineage, ...]
    parcels_b: tuple[ParcelRefLineage, ...]
    diagnostic_msg: str


@dataclass(frozen=True)
class VillageBorderBundle:
    """Pre-indexed immutable outer-border & parcel bundle for one village."""

    village_id: int | None
    village_code: str
    village_name_en: str
    metric_epsg: int
    dataset_hash: str
    planar_graph_hash: str
    parcels: tuple[RawParcelContext, ...]
    parcel_tree: STRtree
    parcel_geoms: tuple[BaseGeometry, ...]
    village_union: BaseGeometry
    perimeter_edges: tuple[PlanarEdge, ...]
    perimeter_geoms: tuple[LineString, ...]
    perimeter_tree: STRtree | None
    perimeter_union: BaseGeometry
    lineage_by_pid: dict[int, SourceParcelLineage]
    gcp_count: int = 0
    has_visual_benchmark: bool = False
    reference_source: str = "NO_INDEPENDENT_GCP"


@dataclass(frozen=True)
class VillageSeamRecord:
    """Complete raw-vs-historical analysis for one neighboring village pair (A < B)."""

    village_a_id: int | None
    village_a_code: str
    village_a_name: str
    village_b_id: int | None
    village_b_code: str
    village_b_name: str
    metric_epsg: int
    algorithm_version: str
    shared_len_m: float
    tight_shared_len_m: float
    overlap_sqm: float
    overlap_ha: float
    min_separation_m: float
    mean_facing_separation_m: float | None
    max_facing_mismatch_m: float | None
    endpoint_mismatch_m: float
    disconnected_segment_count: int
    duplicate_segment_count: int
    segment_count: int
    segments: tuple[SeamSegmentRecord, ...]
    border_overlap_pairs: tuple[CrossVillageOverlapPair, ...]
    border_edges_a: tuple[BorderEdgeLineage, ...]
    border_edges_b: tuple[BorderEdgeLineage, ...]
    geometric_consistency_status: str
    has_ground_control_reference: bool
    gcp_count_a: int
    gcp_count_b: int
    visual_ref_only_a: bool
    visual_ref_only_b: bool
    positional_accuracy_status: str
    ownership_arbitration_status: str
    v5_reference: V5SeamReference | None
    v5_audit_a: V5VillageAuditReference | None
    v5_audit_b: V5VillageAuditReference | None
    v5_comparison_diagnosis: str
    diagnostic_flags: tuple[str, ...]
    seam_hash: str

    def summary(self) -> dict:
        return {
            "village_a": self.village_a_name,
            "village_b": self.village_b_name,
            "shared_len_m": self.shared_len_m,
            "tight_shared_len_m": self.tight_shared_len_m,
            "overlap_ha": self.overlap_ha,
            "min_separation_m": self.min_separation_m,
            "endpoint_mismatch_m": self.endpoint_mismatch_m,
            "disconnected_segments": self.disconnected_segment_count,
            "duplicate_segments": self.duplicate_segment_count,
            "geometric_consistency": self.geometric_consistency_status,
            "has_ground_control_reference": self.has_ground_control_reference,
            "positional_accuracy_status": self.positional_accuracy_status,
            "v5_comparison_diagnosis": self.v5_comparison_diagnosis,
            "flags": list(self.diagnostic_flags),
            "seam_hash": self.seam_hash,
        }


@dataclass(frozen=True)
class TalukaSeamAnalysisReport:
    """Aggregate read-only taluka seam report across all candidate village pairs."""

    algorithm_version: str
    metric_epsg: int
    evaluated_at_utc: datetime
    village_count: int
    candidate_pair_count: int
    seams: tuple[VillageSeamRecord, ...]
    clean_shared_seam_count: int
    overlap_conflict_seam_count: int
    border_gap_seam_count: int
    wide_corridor_seam_count: int
    mismatched_seam_count: int
    unverified_no_gcp_seam_count: int
    visual_ref_only_seam_count: int
    gcp_verified_seam_count: int
    total_raw_overlap_ha: float
    total_shared_len_m: float
    v5_matched_pair_count: int
    v5_failed_pair_count: int
    raw_source_conflict_count: int
    v5_clipping_masked_count: int
    pure_v5_alignment_artifact_count: int
    missing_corridor_or_drift_count: int
    report_hash: str


def _extract_linestrings(geom: BaseGeometry) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, LineString):
        return [geom] if float(geom.length) > 0.0 else []
    if hasattr(geom, "geoms"):
        out: list[LineString] = []
        for g in geom.geoms:
            out.extend(_extract_linestrings(g))
        return out
    return []


def _extract_2d_part(geom: BaseGeometry) -> BaseGeometry | None:
    if geom is None or geom.is_empty:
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


def _linestring_from_pair(pa: tuple[float, float], pb: tuple[float, float]) -> LineString:
    return LineString([pa, pb])


def _parcel_ref(p: RawParcelContext) -> ParcelRefLineage:
    return ParcelRefLineage(
        parcel_id=int(p.parcel_id),
        gat_no=str(p.gat_no or ""),
        parcel_kind=p.parcel_kind,
        geom_version_id=p.geom_version_id,
        source_hash=p.source_hash,
    )


def _border_edge_lineage(e: PlanarEdge, lin_map: dict[int, SourceParcelLineage]) -> BorderEdgeLineage:
    pids = tuple(sorted(e.left_parcel_ids or e.right_parcel_ids))
    gats = tuple(lin_map[pid].gat_no for pid in pids if pid in lin_map)
    gvids = tuple(
        int(lin_map[pid].geom_version_id)
        for pid in pids
        if pid in lin_map and lin_map[pid].geom_version_id is not None
    )
    return BorderEdgeLineage(
        edge_id=e.edge_id,
        length_m=round(e.length_m, 4),
        parcel_ids=pids,
        gat_nos=gats,
        geom_version_ids=gvids,
    )


def build_village_border_bundle(
    dataset: RawVillageDataset,
    graph: VillagePlanarGraph,
    adjacency: VillageAdjacencyReport | None = None,
    *,
    gcp_count: int = 0,
    has_visual_benchmark: bool = False,
    reference_source: str = "NO_INDEPENDENT_GCP",
) -> VillageBorderBundle:
    """Pre-compute read-only outer hull & perimeter edge indices for a village."""
    lin_by_pid = {lin.parcel_id: lin for lin in graph.source_parcels if lin.is_included}
    p_geoms = tuple(p.geom_utm for p in dataset.parcels)
    v_union = unary_union(p_geoms) if p_geoms else Polygon()
    perim_edges = tuple(
        e for e in graph.edges if not e.is_dangling and ((e.left_face_id is None) != (e.right_face_id is None))
    )
    perim_geoms = tuple(e.geom for e in perim_edges)
    perim_tree = STRtree(perim_geoms) if perim_geoms else None
    perim_union = unary_union(perim_geoms) if perim_geoms else LineString()

    hasher = hashlib.sha256()
    hasher.update(f"{dataset.village_code}:{graph.graph_hash}:".encode())
    for p in dataset.parcels:
        hasher.update(f"{p.parcel_id}:{p.source_hash};".encode())

    return VillageBorderBundle(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        dataset_hash=hasher.hexdigest(),
        planar_graph_hash=graph.graph_hash,
        parcels=dataset.parcels,
        parcel_tree=STRtree(p_geoms) if p_geoms else STRtree([Point(0, 0)]),
        parcel_geoms=p_geoms,
        village_union=v_union,
        perimeter_edges=perim_edges,
        perimeter_geoms=perim_geoms,
        perimeter_tree=perim_tree,
        perimeter_union=perim_union,
        lineage_by_pid=lin_by_pid,
        gcp_count=int(gcp_count),
        has_visual_benchmark=bool(has_visual_benchmark),
        reference_source=reference_source,
    )


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def load_v5_seam_baselines(csv_path: str | Path) -> dict[tuple[str, str], V5SeamReference]:
    """Load historical Baramati_V5_Seam_Validation_Report.csv strictly read-only."""
    path = Path(csv_path)
    if not path.exists():
        return {}
    out: dict[tuple[str, str], V5SeamReference] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            va = str(row.get("village_a", "")).strip()
            vb = str(row.get("village_b", "")).strip()
            if not va or not vb:
                continue
            ref = V5SeamReference(
                village_a=va,
                village_b=vb,
                status_a=str(row.get("status_a", "")).strip(),
                status_b=str(row.get("status_b", "")).strip(),
                shared_len_m=float(row.get("shared_len_m") or 0.0),
                overlap_ha=float(row.get("overlap_ha") or 0.0),
                seam_mismatch_m=float(row.get("seam_mismatch_m") or 0.0),
                seam_ok=str(row.get("seam_ok", "")).strip().lower() == "true",
            )
            out[_pair_key(va, vb)] = ref
    return out


def _safe_opt_float(val: object) -> float | None:
    s = str(val or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_v5_village_audits(
    accuracy_csv_path: str | Path | None = None,
    ai_audit_csv_path: str | Path | None = None,
) -> dict[str, V5VillageAuditReference]:
    """Load read-only V5 per-village audit CSVs (Baramati_V5_Village_Accuracy_Audit & 117 AI audit)."""
    by_name: dict[str, dict] = {}
    if accuracy_csv_path is not None:
        p = Path(accuracy_csv_path)
        if p.exists():
            with p.open("r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    vn = str(row.get("village_name", "")).strip()
                    if not vn:
                        continue
                    by_name[vn] = {
                        "method": row.get("transformation_method") or None,
                        "global_shift_m": _safe_opt_float(row.get("global_shift_m")),
                        "area_change_pct": _safe_opt_float(row.get("area_change_pct")),
                        "control_point_count": int(float(row.get("control_point_count") or 0)),
                        "independent_validation_count": int(float(row.get("independent_validation_count") or 0)),
                        "validation_status": row.get("validation_status") or None,
                        "seam_trimmed_ha": None,
                        "overlap_pct": None,
                    }
    if ai_audit_csv_path is not None:
        p2 = Path(ai_audit_csv_path)
        if p2.exists():
            with p2.open("r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    vn = str(row.get("village_en", "")).strip()
                    if not vn:
                        continue
                    cur = by_name.setdefault(
                        vn,
                        {
                            "method": row.get("method") or None,
                            "global_shift_m": None,
                            "area_change_pct": None,
                            "control_point_count": 0,
                            "independent_validation_count": 0,
                            "validation_status": None,
                            "seam_trimmed_ha": None,
                            "overlap_pct": None,
                        },
                    )
                    cur["seam_trimmed_ha"] = _safe_opt_float(row.get("seam_trimmed_ha"))
                    cur["overlap_pct"] = _safe_opt_float(row.get("overlap_pct"))

    return {
        vn: V5VillageAuditReference(
            village_name=vn,
            method=vals["method"],
            global_shift_m=vals["global_shift_m"],
            seam_trimmed_ha=vals["seam_trimmed_ha"],
            overlap_pct=vals["overlap_pct"],
            area_change_pct=vals["area_change_pct"],
            control_point_count=vals["control_point_count"],
            independent_validation_count=vals["independent_validation_count"],
            validation_status=vals["validation_status"],
        )
        for vn, vals in by_name.items()
    }


def _classify_v5_diagnosis(
    *,
    raw_overlap_ha: float,
    raw_shared_len_m: float,
    raw_min_sep_m: float,
    v5_ref: V5SeamReference | None,
    cfg: SeamAnalysisConfig,
) -> str:
    if v5_ref is None:
        return "NO_V5_SEAM_RECORD"
    if raw_overlap_ha >= cfg.raw_conflict_threshold_ha:
        if v5_ref.overlap_ha <= 0.0005 and v5_ref.seam_ok:
            return "V5_CLIPPING_MASKED_RAW_CONFLICT"
        return "RAW_SOURCE_CONFLICT"
    if not v5_ref.seam_ok:
        if raw_min_sep_m > cfg.border_gap_max_m:
            return "MISSING_CORRIDOR_OR_BFS_DRIFT"
        if v5_ref.overlap_ha >= cfg.raw_conflict_threshold_ha or v5_ref.seam_mismatch_m > 1.0:
            return "PURE_V5_ALIGNMENT_ARTIFACT"
    if raw_shared_len_m > 0.0 and v5_ref.seam_ok:
        return "CONSISTENT_WITH_V5_PASS"
    return "RAW_GAP_WITH_V5_PASS"


def analyze_village_seam(
    bundle_a: VillageBorderBundle,
    bundle_b: VillageBorderBundle,
    *,
    v5_seams: dict[tuple[str, str], V5SeamReference] | None = None,
    v5_audits: dict[str, V5VillageAuditReference] | None = None,
    config: SeamAnalysisConfig | None = None,
) -> VillageSeamRecord:
    """Analyze seam geometry, conflicts, provenance, and GCP verification for village_a <-> village_b."""
    cfg = config or SeamAnalysisConfig()
    if bundle_a.village_code > bundle_b.village_code or (
        bundle_a.village_code == bundle_b.village_code and bundle_a.village_name_en > bundle_b.village_name_en
    ):
        bundle_a, bundle_b = bundle_b, bundle_a

    # 1. Raw Cross-Village Overlap Footprint & Conflicting Parcel Pairs (zero ownership arbitration)
    overlap_geom = _extract_2d_part(bundle_a.village_union.intersection(bundle_b.village_union))
    overlap_sqm = float(overlap_geom.area) if overlap_geom is not None else 0.0
    overlap_ha = overlap_sqm / 10000.0
    overlap_pairs: list[CrossVillageOverlapPair] = []

    if overlap_geom is not None and overlap_sqm > 1e-6 and bundle_a.parcels and bundle_b.parcels:
        cand_a = [int(i) for i in bundle_a.parcel_tree.query(overlap_geom, predicate="intersects")]
        cand_b = [int(j) for j in bundle_b.parcel_tree.query(overlap_geom, predicate="intersects")]
        if cand_a and cand_b:
            sub_geoms_b = [bundle_b.parcel_geoms[j] for j in cand_b]
            sub_tree_b = STRtree(sub_geoms_b)
            for idx_a in cand_a:
                pa = bundle_a.parcels[idx_a]
                ga = pa.geom_utm
                for local_j in sub_tree_b.query(ga, predicate="intersects"):
                    pb = bundle_b.parcels[cand_b[int(local_j)]]
                    part = _extract_2d_part(ga.intersection(pb.geom_utm))
                    if part is not None and float(part.area) > 1e-6:
                        overlap_pairs.append(
                            CrossVillageOverlapPair(
                                parcel_a=_parcel_ref(pa),
                                parcel_b=_parcel_ref(pb),
                                overlap_area_sqm=round(float(part.area), 4),
                                geom_utm=part,
                            )
                        )
        overlap_pairs.sort(key=lambda item: (item.parcel_a.parcel_id, item.parcel_b.parcel_id))

    # 2. Candidate Perimeter Edges Within Corridor & Coincident Linework Analysis
    edges_a_corr: list[PlanarEdge] = []
    edges_b_corr: list[PlanarEdge] = []
    if bundle_a.perimeter_tree is not None and not bundle_b.perimeter_union.is_empty:
        for i in bundle_a.perimeter_tree.query(
            bundle_b.perimeter_union, predicate="dwithin", distance=cfg.max_seam_probe_m
        ):
            edges_a_corr.append(bundle_a.perimeter_edges[int(i)])
    if bundle_b.perimeter_tree is not None and not bundle_a.perimeter_union.is_empty:
        for j in bundle_b.perimeter_tree.query(
            bundle_a.perimeter_union, predicate="dwithin", distance=cfg.max_seam_probe_m
        ):
            edges_b_corr.append(bundle_b.perimeter_edges[int(j)])

    edges_a_corr.sort(key=lambda e: e.edge_id)
    edges_b_corr.sort(key=lambda e: e.edge_id)

    union_perim_a = unary_union([e.geom for e in edges_a_corr]) if edges_a_corr else LineString()
    union_perim_b = unary_union([e.geom for e in edges_b_corr]) if edges_b_corr else LineString()

    raw_line_inter = _extract_linestrings(union_perim_a.intersection(union_perim_b)) if (edges_a_corr and edges_b_corr) else []
    overlap_boundary = overlap_geom.boundary if overlap_geom is not None else None

    segments: list[SeamSegmentRecord] = []
    seg_id = 0
    exact_shared_len_m = 0.0
    duplicate_seg_count = 0

    edge_map_a = {e.edge_id: e for e in edges_a_corr}
    edge_map_b = {e.edge_id: e for e in edges_b_corr}
    parcel_map_a = {p.parcel_id: p for p in bundle_a.parcels}
    parcel_map_b = {p.parcel_id: p for p in bundle_b.parcels}

    for ln in raw_line_inter:
        slen = float(ln.length)
        if slen < cfg.min_segment_len_m:
            continue
        mid = ln.interpolate(0.5, normalized=True)
        is_dup_along_overlap = False
        if overlap_boundary is not None and not overlap_boundary.is_empty:
            if float(mid.distance(overlap_boundary)) < 1e-4:
                is_dup_along_overlap = True

        # Find incident edges/parcels for this boundary line
        eids_a = tuple(e.edge_id for e in edges_a_corr if float(mid.distance(e.geom)) < 1e-3)
        eids_b = tuple(e.edge_id for e in edges_b_corr if float(mid.distance(e.geom)) < 1e-3)
        pids_a = sorted(
            {pid for eid in eids_a for pid in (edge_map_a[eid].left_parcel_ids or edge_map_a[eid].right_parcel_ids)}
        )
        pids_b = sorted(
            {pid for eid in eids_b for pid in (edge_map_b[eid].left_parcel_ids or edge_map_b[eid].right_parcel_ids)}
        )
        refs_a = tuple(_parcel_ref(parcel_map_a[pid]) for pid in pids_a if pid in parcel_map_a)
        refs_b = tuple(_parcel_ref(parcel_map_b[pid]) for pid in pids_b if pid in parcel_map_b)

        if is_dup_along_overlap:
            duplicate_seg_count += 1
            segments.append(
                SeamSegmentRecord(
                    segment_id=seg_id,
                    segment_type="DUPLICATE_SEGMENT",
                    geom_utm=ln,
                    length_m=round(slen, 4),
                    overlap_sqm=0.0,
                    gap_width_m=None,
                    edge_ids_a=eids_a,
                    edge_ids_b=eids_b,
                    parcels_a=refs_a,
                    parcels_b=refs_b,
                    diagnostic_msg=f"Duplicate collinear boundary segment ({slen:.2f} m) bordering cross-village overlap",
                )
            )
        else:
            exact_shared_len_m += slen
            segments.append(
                SeamSegmentRecord(
                    segment_id=seg_id,
                    segment_type="SHARED_EDGE",
                    geom_utm=ln,
                    length_m=round(slen, 4),
                    overlap_sqm=0.0,
                    gap_width_m=0.0,
                    edge_ids_a=eids_a,
                    edge_ids_b=eids_b,
                    parcels_a=refs_a,
                    parcels_b=refs_b,
                    diagnostic_msg=f"Exact shared border arc ({slen:.2f} m)",
                )
            )
        seg_id += 1

    # Add BORDER_OVERLAP polygon segment if raw overlap exists
    if overlap_geom is not None and overlap_sqm > 1e-6:
        pa_refs = tuple({op.parcel_a.parcel_id: op.parcel_a for op in overlap_pairs}.values())
        pb_refs = tuple({op.parcel_b.parcel_id: op.parcel_b for op in overlap_pairs}.values())
        segments.append(
            SeamSegmentRecord(
                segment_id=seg_id,
                segment_type="BORDER_OVERLAP",
                geom_utm=overlap_geom,
                length_m=round(float(overlap_geom.length), 4),
                overlap_sqm=round(overlap_sqm, 4),
                gap_width_m=None,
                edge_ids_a=tuple(e.edge_id for e in edges_a_corr),
                edge_ids_b=tuple(e.edge_id for e in edges_b_corr),
                parcels_a=pa_refs,
                parcels_b=pb_refs,
                diagnostic_msg=(
                    f"Cross-village raw overlap: {overlap_ha:.4f} Ha ({overlap_sqm:.1f} sqm) "
                    f"involving {len(overlap_pairs)} conflicting parcel pair(s)"
                ),
            )
        )
        seg_id += 1

    # 3. Symmetric Elementary Facing-Subsegment Analysis (filters perpendicular departing parcel walls)
    from shapely.ops import nearest_points

    min_sep_m = float(bundle_a.village_union.distance(bundle_b.village_union))
    facing_dists: list[float] = []
    endpoint_dists: list[float] = []
    tight_shared_extra_m = 0.0
    disconnected_count = 0
    disconnected_len_m = 0.0
    best_gap_pair: tuple[tuple[float, float], tuple[float, float], float] | None = None
    best_mismatch_pair: tuple[tuple[float, float], tuple[float, float], float] | None = None
    first_disc_line: LineString | None = None

    def _scan_facing(edges_src: list[PlanarEdge], target_union: BaseGeometry) -> None:
        nonlocal tight_shared_extra_m, disconnected_count, disconnected_len_m, best_gap_pair, best_mismatch_pair, first_disc_line
        if target_union.is_empty:
            return
        max_allow = cfg.border_gap_max_m if min_sep_m <= cfg.border_gap_max_m else min(cfg.max_seam_probe_m, min_sep_m + 30.0)
        for edge in edges_src:
            rem = edge.geom.difference(target_union)
            for sub_ln in _extract_linestrings(rem):
                coords = list(sub_ln.coords)
                for idx_c in range(len(coords) - 1):
                    p0 = Point(coords[idx_c][0], coords[idx_c][1])
                    p1 = Point(coords[idx_c + 1][0], coords[idx_c + 1][1])
                    slen = float(p0.distance(p1))
                    if slen < cfg.min_segment_len_m:
                        continue
                    mid = Point(0.5 * (p0.x + p1.x), 0.5 * (p0.y + p1.y))
                    if overlap_geom is not None and overlap_geom.covers(mid):
                        continue
                    d0 = float(p0.distance(target_union))
                    d1 = float(p1.distance(target_union))
                    d_mid = float(mid.distance(target_union))
                    if d_mid > max_allow or max(d0, d1) > max_allow:
                        continue
                    # Reject perpendicular/departing segments (> ~45 deg away from target seam)
                    if abs(d0 - d1) > 0.707 * slen:
                        continue

                    facing_dists.append(d_mid)
                    endpoint_dists.extend([d0, d1])
                    if 1e-4 < d_mid <= cfg.shared_edge_match_tol_m:
                        tight_shared_extra_m += slen
                    elif cfg.shared_edge_match_tol_m < d_mid <= cfg.border_gap_max_m:
                        disconnected_count += 1
                        disconnected_len_m += slen
                        if first_disc_line is None:
                            first_disc_line = LineString([p0, p1])
                        p_a, p_b = nearest_points(mid, target_union)
                        if best_gap_pair is None or d_mid < best_gap_pair[2]:
                            best_gap_pair = ((p_a.x, p_a.y), (p_b.x, p_b.y), d_mid)
                    elif d_mid > cfg.border_gap_max_m and min_sep_m > cfg.border_gap_max_m:
                        p_a, p_b = nearest_points(mid, target_union)
                        if best_gap_pair is None or d_mid < best_gap_pair[2]:
                            best_gap_pair = ((p_a.x, p_a.y), (p_b.x, p_b.y), d_mid)

                    for pt_end, ed in ((p0, d0), (p1, d1)):
                        if cfg.endpoint_mismatch_warn_m < ed <= max_allow:
                            _, p_b = nearest_points(pt_end, target_union)
                            if best_mismatch_pair is None or ed > best_mismatch_pair[2]:
                                best_mismatch_pair = ((pt_end.x, pt_end.y), (p_b.x, p_b.y), ed)

    _scan_facing(edges_a_corr, union_perim_b)
    if min_sep_m > 1e-4:
        _scan_facing(edges_b_corr, union_perim_a)

    # Halve tight_shared_extra_m when counted from both sides
    if min_sep_m > 1e-4 and tight_shared_extra_m > 0.0:
        tight_shared_extra_m *= 0.5

    mean_facing_sep = round(sum(facing_dists) / len(facing_dists), 4) if facing_dists else None
    max_facing_mismatch = round(max(facing_dists), 4) if facing_dists else None
    endpoint_mismatch_m = round(max(endpoint_dists), 4) if endpoint_dists else (0.0 if exact_shared_len_m > 0.0 else round(min_sep_m, 4))

    if best_gap_pair is not None and exact_shared_len_m == 0.0:
        pa, pb, gw = best_gap_pair
        segments.append(
            SeamSegmentRecord(
                segment_id=seg_id,
                segment_type="BORDER_GAP",
                geom_utm=_linestring_from_pair(pa, pb),
                length_m=round(gw, 4),
                overlap_sqm=0.0,
                gap_width_m=round(gw, 4),
                edge_ids_a=tuple(e.edge_id for e in edges_a_corr),
                edge_ids_b=tuple(e.edge_id for e in edges_b_corr),
                parcels_a=(),
                parcels_b=(),
                diagnostic_msg=f"Uncovered cross-village separation gap (~{gw:.2f} m width)",
            )
        )
        seg_id += 1

    if best_mismatch_pair is not None:
        pa, pb, ed = best_mismatch_pair
        segments.append(
            SeamSegmentRecord(
                segment_id=seg_id,
                segment_type="ENDPOINT_MISMATCH",
                geom_utm=_linestring_from_pair(pa, pb),
                length_m=round(ed, 4),
                overlap_sqm=0.0,
                gap_width_m=round(ed, 4),
                edge_ids_a=tuple(e.edge_id for e in edges_a_corr),
                edge_ids_b=tuple(e.edge_id for e in edges_b_corr),
                parcels_a=(),
                parcels_b=(),
                diagnostic_msg=f"Endpoint offset between facing village border edges ({ed:.2f} m)",
            )
        )
        seg_id += 1

    if disconnected_count > 0 and first_disc_line is not None:
        segments.append(
            SeamSegmentRecord(
                segment_id=seg_id,
                segment_type="DISCONNECTED_SEGMENT",
                geom_utm=first_disc_line,
                length_m=round(float(first_disc_line.length), 4),
                overlap_sqm=0.0,
                gap_width_m=None,
                edge_ids_a=tuple(e.edge_id for e in edges_a_corr),
                edge_ids_b=tuple(e.edge_id for e in edges_b_corr),
                parcels_a=(),
                parcels_b=(),
                diagnostic_msg=f"{disconnected_count} facing border segment(s) fail to close within {cfg.shared_edge_match_tol_m} m",
            )
        )
        seg_id += 1

    # 4. Separate Geometric Consistency vs Positional Verification vs Historical V5 Audit
    shared_total_m = exact_shared_len_m + tight_shared_extra_m
    if overlap_sqm >= cfg.min_overlap_sqm:
        geom_status = "OVERLAP_CONFLICT"
    elif min_sep_m > cfg.border_gap_max_m:
        geom_status = "WIDE_CORRIDOR_SEPARATION"
    elif disconnected_count > 0 and shared_total_m == 0.0:
        geom_status = "BORDER_GAP_DETECTED"
    elif shared_total_m > 0.0 and disconnected_len_m <= 0.15 * shared_total_m and (disconnected_count == 0 or endpoint_mismatch_m <= cfg.border_gap_max_m):
        geom_status = "CONSISTENT_SHARED_EDGE"
    elif endpoint_mismatch_m > cfg.endpoint_mismatch_warn_m or disconnected_count > 0:
        geom_status = "MISMATCHED_SEGMENTS"
    elif shared_total_m > 0.0:
        geom_status = "CONSISTENT_SHARED_EDGE"
    else:
        geom_status = "BORDER_GAP_DETECTED"

    has_gcp = (bundle_a.gcp_count > 0) and (bundle_b.gcp_count > 0)
    if has_gcp:
        pos_status = "GCP_VERIFIED"
    elif bundle_a.has_visual_benchmark or bundle_b.has_visual_benchmark:
        pos_status = "VISUAL_REFERENCE_ONLY_ONE_SIDE"
    else:
        pos_status = "UNVERIFIED_NO_GCP"

    flags: list[str] = []
    if not has_gcp:
        flags.append("FLAG_NO_GROUND_CONTROL_REFERENCE")
    if geom_status == "OVERLAP_CONFLICT":
        flags.append("FLAG_RAW_BORDER_OVERLAP_UNARBITRATED")
    if geom_status == "BORDER_GAP_DETECTED":
        flags.append("FLAG_BORDER_GAP")
    if geom_status == "WIDE_CORRIDOR_SEPARATION":
        flags.append("FLAG_WIDE_CANAL_OR_RIVER_CORRIDOR")
    if endpoint_mismatch_m > cfg.endpoint_mismatch_warn_m:
        flags.append("FLAG_ENDPOINT_MISMATCH")
    if duplicate_seg_count > 0:
        flags.append("FLAG_DUPLICATE_BORDER_SEGMENT")

    v5_ref = v5_seams.get(_pair_key(bundle_a.village_name_en, bundle_b.village_name_en)) if v5_seams else None
    v5_aud_a = v5_audits.get(bundle_a.village_name_en) if v5_audits else None
    v5_aud_b = v5_audits.get(bundle_b.village_name_en) if v5_audits else None
    diagnosis = _classify_v5_diagnosis(
        raw_overlap_ha=overlap_ha,
        raw_shared_len_m=exact_shared_len_m,
        raw_min_sep_m=min_sep_m,
        v5_ref=v5_ref,
        cfg=cfg,
    )
    if diagnosis in ("RAW_SOURCE_CONFLICT", "V5_CLIPPING_MASKED_RAW_CONFLICT", "PURE_V5_ALIGNMENT_ARTIFACT"):
        flags.append(f"FLAG_{diagnosis}")

    b_edges_a = tuple(_border_edge_lineage(e, bundle_a.lineage_by_pid) for e in edges_a_corr)
    b_edges_b = tuple(_border_edge_lineage(e, bundle_b.lineage_by_pid) for e in edges_b_corr)

    hasher = hashlib.sha256()
    hasher.update(
        f"{VILLAGE_SEAMS_ALGORITHM_VERSION}:{bundle_a.village_code}:{bundle_b.village_code}:{exact_shared_len_m:.4f}:{overlap_sqm:.4f}:{min_sep_m:.4f}".encode()
    )

    return VillageSeamRecord(
        village_a_id=bundle_a.village_id,
        village_a_code=bundle_a.village_code,
        village_a_name=bundle_a.village_name_en,
        village_b_id=bundle_b.village_id,
        village_b_code=bundle_b.village_code,
        village_b_name=bundle_b.village_name_en,
        metric_epsg=bundle_a.metric_epsg,
        algorithm_version=VILLAGE_SEAMS_ALGORITHM_VERSION,
        shared_len_m=round(exact_shared_len_m, 4),
        tight_shared_len_m=round(exact_shared_len_m + tight_shared_extra_m, 4),
        overlap_sqm=round(overlap_sqm, 4),
        overlap_ha=round(overlap_ha, 6),
        min_separation_m=round(min_sep_m, 4),
        mean_facing_separation_m=mean_facing_sep,
        max_facing_mismatch_m=max_facing_mismatch,
        endpoint_mismatch_m=endpoint_mismatch_m,
        disconnected_segment_count=disconnected_count,
        duplicate_segment_count=duplicate_seg_count,
        segment_count=len(segments),
        segments=tuple(segments),
        border_overlap_pairs=tuple(overlap_pairs),
        border_edges_a=b_edges_a,
        border_edges_b=b_edges_b,
        geometric_consistency_status=geom_status,
        has_ground_control_reference=has_gcp,
        gcp_count_a=bundle_a.gcp_count,
        gcp_count_b=bundle_b.gcp_count,
        visual_ref_only_a=bundle_a.has_visual_benchmark,
        visual_ref_only_b=bundle_b.has_visual_benchmark,
        positional_accuracy_status=pos_status,
        ownership_arbitration_status="NOT_ARBITRATED_RAW_PRESERVED",
        v5_reference=v5_ref,
        v5_audit_a=v5_aud_a,
        v5_audit_b=v5_aud_b,
        v5_comparison_diagnosis=diagnosis,
        diagnostic_flags=tuple(flags),
        seam_hash=hasher.hexdigest(),
    )


def analyze_taluka_seams(
    bundles: Sequence[VillageBorderBundle],
    *,
    v5_seams: dict[tuple[str, str], V5SeamReference] | None = None,
    v5_audits: dict[str, V5VillageAuditReference] | None = None,
    config: SeamAnalysisConfig | None = None,
) -> TalukaSeamAnalysisReport:
    """Discover all candidate cross-village seams (within max_seam_probe_m) across a taluka."""
    cfg = config or SeamAnalysisConfig()
    ordered = sorted(bundles, key=lambda b: (b.village_code, b.village_name_en))
    unions = [b.village_union for b in ordered]
    seams: list[VillageSeamRecord] = []

    if len(ordered) >= 2:
        tree = STRtree(unions)
        seen_pairs: set[tuple[int, int]] = set()
        for i, ua in enumerate(unions):
            if ua.is_empty:
                continue
            for j in tree.query(ua, predicate="dwithin", distance=cfg.max_seam_probe_m):
                j_int = int(j)
                if j_int <= i or unions[j_int].is_empty:
                    continue
                if (i, j_int) in seen_pairs:
                    continue
                seen_pairs.add((i, j_int))
                seams.append(
                    analyze_village_seam(
                        ordered[i],
                        ordered[j_int],
                        v5_seams=v5_seams,
                        v5_audits=v5_audits,
                        config=cfg,
                    )
                )

    seams.sort(key=lambda s: (-s.overlap_ha, s.village_a_name, s.village_b_name))
    hasher = hashlib.sha256()
    hasher.update(f"{VILLAGE_SEAMS_ALGORITHM_VERSION}:{len(ordered)}:".encode())
    for s in seams:
        hasher.update(f"{s.seam_hash};".encode())

    return TalukaSeamAnalysisReport(
        algorithm_version=VILLAGE_SEAMS_ALGORITHM_VERSION,
        metric_epsg=ordered[0].metric_epsg if ordered else 32643,
        evaluated_at_utc=datetime.now(timezone.utc),
        village_count=len(ordered),
        candidate_pair_count=len(seams),
        seams=tuple(seams),
        clean_shared_seam_count=sum(1 for s in seams if s.geometric_consistency_status == "CONSISTENT_SHARED_EDGE"),
        overlap_conflict_seam_count=sum(1 for s in seams if s.geometric_consistency_status == "OVERLAP_CONFLICT"),
        border_gap_seam_count=sum(1 for s in seams if s.geometric_consistency_status == "BORDER_GAP_DETECTED"),
        wide_corridor_seam_count=sum(1 for s in seams if s.geometric_consistency_status == "WIDE_CORRIDOR_SEPARATION"),
        mismatched_seam_count=sum(1 for s in seams if s.geometric_consistency_status == "MISMATCHED_SEGMENTS"),
        unverified_no_gcp_seam_count=sum(1 for s in seams if s.positional_accuracy_status == "UNVERIFIED_NO_GCP"),
        visual_ref_only_seam_count=sum(1 for s in seams if s.positional_accuracy_status == "VISUAL_REFERENCE_ONLY_ONE_SIDE"),
        gcp_verified_seam_count=sum(1 for s in seams if s.positional_accuracy_status == "GCP_VERIFIED"),
        total_raw_overlap_ha=round(sum(s.overlap_ha for s in seams), 6),
        total_shared_len_m=round(sum(s.shared_len_m for s in seams), 4),
        v5_matched_pair_count=sum(1 for s in seams if s.v5_reference is not None),
        v5_failed_pair_count=sum(1 for s in seams if s.v5_reference is not None and not s.v5_reference.seam_ok),
        raw_source_conflict_count=sum(1 for s in seams if s.v5_comparison_diagnosis == "RAW_SOURCE_CONFLICT"),
        v5_clipping_masked_count=sum(1 for s in seams if s.v5_comparison_diagnosis == "V5_CLIPPING_MASKED_RAW_CONFLICT"),
        pure_v5_alignment_artifact_count=sum(1 for s in seams if s.v5_comparison_diagnosis == "PURE_V5_ALIGNMENT_ARTIFACT"),
        missing_corridor_or_drift_count=sum(1 for s in seams if s.v5_comparison_diagnosis == "MISSING_CORRIDOR_OR_BFS_DRIFT"),
        report_hash=hasher.hexdigest(),
    )
