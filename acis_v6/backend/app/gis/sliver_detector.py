"""Module 6 — Configurable Sliver Detection Engine (ACIS V6 Phase 4.6).

Core Policy: Small cadastral parcels (wells, house sites, split parts, narrow
road/canal corridors) can be 100% legitimate. NEVER auto-delete or auto-clip.
Instead, compute transparent multi-metric morphometrics in metric UTM alongside
lineage & 7/12 context and emit clear classifications distinguishing:
- DEGENERATE_SHARD_CANDIDATE (collapsed digitization shards)
- ELONGATED_STRIP_OR_SLIVER (very narrow sliver strips < 250 sqm)
- ELONGATED_CORRIDOR_PARCEL (legitimate wide road/canal/nalla/farm corridors)
- LEGITIMATE_SMALL_PARCEL (compact small parcels < 500 sqm retained intact)
- STANDARD_PARCEL (normal parcels >= 500 sqm)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
from typing import Protocol, Sequence

from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from app.gis.adjacency import VillageAdjacencyReport
from app.gis.raw_geometry import RawVillageDataset
from app.gis.topology_issues import GapIssueRecord, VillageTopologyIssuesReport

SLIVER_DETECTOR_ALGORITHM_VERSION = "v6_sliver_detector_1.0"


class SliverParcelLike(Protocol):
    parcel_id: int
    gat_no: str
    parcel_kind: str
    geom_version_id: int | None
    source_hash: str | None
    geom_utm: BaseGeometry
    recorded_area_ha: float | None


@dataclass(frozen=True)
class SliverParcelInput:
    """Lightweight immutable parcel input supporting synthetic & candidate evaluation."""

    parcel_id: int
    gat_no: str
    geom_utm: BaseGeometry
    parcel_kind: str = "SQLITE_GAT"
    geom_version_id: int | None = None
    source_hash: str | None = None
    recorded_area_ha: float | None = None


@dataclass(frozen=True)
class SliverDetectorConfig:
    """Configurable morphometric classification thresholds."""

    degenerate_area_max_sqm: float = 10.0
    degenerate_compactness_max: float = 0.12
    degenerate_min_width_m: float = 1.5

    elongated_area_max_sqm: float = 250.0
    elongated_compactness_max: float = 0.08
    elongated_min_width_m: float = 3.0

    corridor_min_width_m: float = 3.0
    corridor_compactness_max: float = 0.08
    corridor_aspect_ratio_min: float = 4.0

    small_parcel_area_max_sqm: float = 500.0
    recorded_area_tolerance_pct: float = 25.0


@dataclass(frozen=True)
class PolygonMorphometrics:
    """Deterministic UTM morphometric profile for any polygonal geometry."""

    area_sqm: float
    perimeter_m: float
    perimeter_to_area_ratio: float
    compactness: float  # Polsby-Popper 4*pi*A / P^2 in (0, 1]
    max_inscribed_width_proxy_m: float  # 2 * A / P
    major_len_m: float
    minor_width_m: float
    aspect_ratio: float


@dataclass(frozen=True)
class ParcelSliverProfile:
    """Complete sliver classification & lineage record for a single parcel."""

    village_code: str
    parcel_id: int
    gat_no: str
    parcel_kind: str
    geom_version_id: int | None
    source_hash: str | None
    morphometrics: PolygonMorphometrics
    recorded_area_ha: float | None
    area_discrepancy_pct: float | None
    overlap_area_sqm: float
    overlap_ratio_pct: float
    neighbor_count: int
    is_village_border: bool
    sliver_class: str  # 'DEGENERATE_SHARD_CANDIDATE' | 'ELONGATED_STRIP_OR_SLIVER' | 'ELONGATED_CORRIDOR_PARCEL' | 'LEGITIMATE_SMALL_PARCEL' | 'STANDARD_PARCEL'
    severity: str  # 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO'
    is_flagged_for_review: bool
    diagnostic_msg: str
    recommended_action: str


@dataclass(frozen=True)
class GapSliverAssessment:
    """Morphometric sliver classification applied to enclosed gaps."""

    village_code: str
    gap_id: int
    face_id: int
    morphometrics: PolygonMorphometrics
    gap_sliver_class: str  # 'RAZOR_GAP_SLIVER' | 'CORRIDOR_GAP_STRIP' | 'BLOCK_GAP_POLYGON'
    adjacent_parcel_ids: tuple[int, ...]
    severity: str


@dataclass(frozen=True)
class VillageSliverReport:
    """Village-wide sliver analysis summary covering parcels and enclosed gaps."""

    village_id: int | None
    village_code: str
    village_name_en: str
    metric_epsg: int
    algorithm_version: str
    evaluated_at_utc: datetime
    parcel_profiles: tuple[ParcelSliverProfile, ...]
    gap_assessments: tuple[GapSliverAssessment, ...]
    total_parcels_checked: int
    degenerate_shard_count: int
    elongated_sliver_count: int
    elongated_corridor_count: int
    legitimate_small_parcel_count: int
    standard_parcel_count: int
    flagged_parcel_count: int
    total_gaps_assessed: int
    razor_gap_sliver_count: int
    corridor_gap_strip_count: int
    block_gap_polygon_count: int
    report_hash: str

    def summary(self) -> dict:
        return {
            "village_code": self.village_code,
            "village_name_en": self.village_name_en,
            "metric_epsg": self.metric_epsg,
            "algorithm_version": self.algorithm_version,
            "parcels_checked": self.total_parcels_checked,
            "degenerate_shards": self.degenerate_shard_count,
            "elongated_slivers": self.elongated_sliver_count,
            "elongated_corridors": self.elongated_corridor_count,
            "legitimate_small_parcels": self.legitimate_small_parcel_count,
            "standard_parcels": self.standard_parcel_count,
            "flagged_for_review": self.flagged_parcel_count,
            "gaps_assessed": self.total_gaps_assessed,
            "razor_gap_slivers": self.razor_gap_sliver_count,
            "corridor_gap_strips": self.corridor_gap_strip_count,
            "block_gap_polygons": self.block_gap_polygon_count,
            "report_hash": self.report_hash,
        }


def compute_morphometrics(geom: BaseGeometry) -> PolygonMorphometrics:
    """Compute exact Polsby-Popper, MRR width/length, and perimeter-to-area metrics in UTM."""
    if geom is None or geom.is_empty:
        return PolygonMorphometrics(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    area = float(geom.area)
    perim = float(geom.length)
    if area <= 0.0 or perim <= 0.0:
        return PolygonMorphometrics(max(area, 0.0), max(perim, 0.0), 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)

    pa_ratio = perim / area
    compactness = min(1.0, (4.0 * math.pi * area) / (perim * perim))
    inscribed_proxy = (2.0 * area) / perim

    major = 0.0
    minor = 0.0
    aspect = 1.0
    mrr = geom.minimum_rotated_rectangle
    if isinstance(mrr, Polygon):
        coords = list(mrr.exterior.coords)
        if len(coords) >= 4:
            edge_lens = [
                math.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1])
                for i in range(4)
            ]
            major = max(edge_lens)
            minor = min(edge_lens)
            if major > 1e-12:
                aspect = major / max(minor, 1e-12)
    if major <= 1e-12:
        minor = inscribed_proxy
        major = max(minor, area / max(minor, 1e-12))
        aspect = major / max(minor, 1e-12)

    return PolygonMorphometrics(
        area_sqm=round(area, 6),
        perimeter_m=round(perim, 4),
        perimeter_to_area_ratio=round(pa_ratio, 6),
        compactness=round(compactness, 6),
        max_inscribed_width_proxy_m=round(inscribed_proxy, 4),
        major_len_m=round(major, 4),
        minor_width_m=round(minor, 4),
        aspect_ratio=round(aspect, 3),
    )


def _classify_parcel_sliver(
    m: PolygonMorphometrics,
    rec_ha: float | None,
    diff_pct: float | None,
    cfg: SliverDetectorConfig,
) -> tuple[str, str, bool, str, str]:
    # 1. Degenerate minuscule shard candidates (< 10 sqm and thin/needle-like)
    if m.area_sqm < cfg.degenerate_area_max_sqm and (
        m.compactness < cfg.degenerate_compactness_max or m.minor_width_m < cfg.degenerate_min_width_m
    ):
        return (
            "DEGENERATE_SHARD_CANDIDATE",
            "HIGH",
            True,
            (
                f"Degenerate shard candidate: area={m.area_sqm:.4f} sqm, minor_width={m.minor_width_m:.3f} m, "
                f"C={m.compactness:.5f}"
            ),
            "QGIS_HUMAN_INSPECT_SHARD",
        )

    # 2. Elongated strip or thin sliver (< 250 sqm, very low compactness & narrow width < 3 m)
    if (
        m.area_sqm < cfg.elongated_area_max_sqm
        and m.compactness < cfg.elongated_compactness_max
        and m.minor_width_m < cfg.elongated_min_width_m
    ):
        return (
            "ELONGATED_STRIP_OR_SLIVER",
            "MEDIUM",
            True,
            (
                f"Narrow sliver candidate: area={m.area_sqm:.2f} sqm, width={m.minor_width_m:.2f} m, "
                f"C={m.compactness:.4f}"
            ),
            "VERIFY_ROAD_STRIP_OR_DIGITIZER_SLIVER",
        )

    # 3. Wide elongated road/canal/agricultural corridor strip (retain as corridor feature, not artifact sliver!)
    if m.minor_width_m >= cfg.corridor_min_width_m and (
        m.aspect_ratio >= cfg.corridor_aspect_ratio_min or m.compactness < cfg.corridor_compactness_max
    ):
        return (
            "ELONGATED_CORRIDOR_PARCEL",
            "INFO",
            False,
            (
                f"Elongated functional corridor/strip parcel ({m.major_len_m:.1f}x{m.minor_width_m:.1f} m, "
                f"aspect={m.aspect_ratio:.1f})"
            ),
            "RETAIN_ELONGATED_CORRIDOR_INTACT",
        )

    # 4. Compact legitimate small parcel (< 500 sqm; well, house site, or small sub-plot)
    if m.area_sqm < cfg.small_parcel_area_max_sqm:
        area_note = (
            f"; matches 7/12 recorded within {diff_pct:.1f}%"
            if diff_pct is not None and abs(diff_pct) <= cfg.recorded_area_tolerance_pct
            else ""
        )
        return (
            "LEGITIMATE_SMALL_PARCEL",
            "INFO",
            False,
            (
                f"Compact small parcel preserved intact (area={m.area_sqm:.2f} sqm, "
                f"width={m.minor_width_m:.2f} m, C={m.compactness:.3f}{area_note})"
            ),
            "RETAIN_LEGITIMATE_SMALL_PARCEL",
        )

    # 5. Standard parcel (>= 500 sqm)
    return (
        "STANDARD_PARCEL",
        "INFO",
        False,
        f"Standard parcel geometry (area={m.area_sqm:.2f} sqm, C={m.compactness:.3f})",
        "NO_SLIVER_ACTION",
    )


def detect_slivers(
    parcels: Sequence[SliverParcelLike],
    *,
    village_id: int | None = None,
    village_code: str = "UNKNOWN",
    village_name_en: str = "UnknownVillage",
    metric_epsg: int = 32643,
    gaps: Sequence[GapIssueRecord] = (),
    adjacency: VillageAdjacencyReport | None = None,
    topology_report: VillageTopologyIssuesReport | None = None,
    config: SliverDetectorConfig | None = None,
) -> VillageSliverReport:
    """Classify all parcels and enclosed gaps with morphometric sliver profiles (never deletes)."""
    cfg = config or SliverDetectorConfig()
    ordered = sorted(parcels, key=lambda p: (int(p.parcel_id), str(p.gat_no)))

    # Accumulate overlap totals per parcel if topology_report provided
    ov_area_by_pid: dict[int, float] = {}
    if topology_report is not None:
        for ov in topology_report.overlaps:
            ov_area_by_pid[ov.parcel_a.parcel_id] = ov_area_by_pid.get(ov.parcel_a.parcel_id, 0.0) + ov.area_sqm
            ov_area_by_pid[ov.parcel_b.parcel_id] = ov_area_by_pid.get(ov.parcel_b.parcel_id, 0.0) + ov.area_sqm

    adj_profile_by_pid = adjacency._profile_by_pid if adjacency is not None else {}

    parcel_profiles: list[ParcelSliverProfile] = []
    for p in ordered:
        pid = int(p.parcel_id)
        m = compute_morphometrics(p.geom_utm)
        rec_ha = float(p.recorded_area_ha) if p.recorded_area_ha is not None else None
        diff_pct: float | None = None
        if rec_ha is not None and rec_ha > 0.0 and m.area_sqm > 0.0:
            diff_pct = round(((m.area_sqm / (rec_ha * 10000.0)) - 1.0) * 100.0, 2)

        prof_adj = adj_profile_by_pid.get(pid)
        nb_count = len(set(prof_adj.edge_neighbor_ids) | set(prof_adj.overlap_neighbor_ids)) if prof_adj else 0
        is_border = prof_adj.is_village_border if prof_adj else False
        ov_sqm = round(ov_area_by_pid.get(pid, 0.0), 4)
        ov_ratio = round((ov_sqm / max(m.area_sqm, 1e-12)) * 100.0, 2) if m.area_sqm > 0.0 else 0.0

        s_class, sev, flagged, msg, action = _classify_parcel_sliver(m, rec_ha, diff_pct, cfg)
        parcel_profiles.append(
            ParcelSliverProfile(
                village_code=village_code,
                parcel_id=pid,
                gat_no=str(p.gat_no or ""),
                parcel_kind=p.parcel_kind,
                geom_version_id=p.geom_version_id,
                source_hash=p.source_hash,
                morphometrics=m,
                recorded_area_ha=rec_ha,
                area_discrepancy_pct=diff_pct,
                overlap_area_sqm=ov_sqm,
                overlap_ratio_pct=ov_ratio,
                neighbor_count=nb_count,
                is_village_border=is_border,
                sliver_class=s_class,
                severity=sev,
                is_flagged_for_review=flagged,
                diagnostic_msg=msg,
                recommended_action=action,
            )
        )

    gap_source = topology_report.gaps if (topology_report is not None and not gaps) else gaps
    gap_assessments: list[GapSliverAssessment] = []
    for gp in gap_source:
        gm = compute_morphometrics(gp.geom_utm)
        if gp.gap_category == "CORRIDOR_SEPARATION_GAP" or (
            gm.minor_width_m >= cfg.corridor_min_width_m and gm.aspect_ratio >= cfg.corridor_aspect_ratio_min
        ):
            g_cls = "CORRIDOR_GAP_STRIP"
            g_sev = "INFO"
        elif gm.area_sqm < cfg.elongated_area_max_sqm or gm.compactness < cfg.degenerate_compactness_max:
            g_cls = "RAZOR_GAP_SLIVER"
            g_sev = gp.severity
        else:
            g_cls = "BLOCK_GAP_POLYGON"
            g_sev = gp.severity
        gap_assessments.append(
            GapSliverAssessment(
                village_code=village_code,
                gap_id=gp.gap_id,
                face_id=gp.face_id,
                morphometrics=gm,
                gap_sliver_class=g_cls,
                adjacent_parcel_ids=tuple(ref.parcel_id for ref in gp.adjacent_parcels),
                severity=g_sev,
            )
        )

    hasher = hashlib.sha256()
    hasher.update(f"{SLIVER_DETECTOR_ALGORITHM_VERSION}:{village_code}:".encode())
    for pr in parcel_profiles:
        hasher.update(f"P:{pr.parcel_id}:{pr.sliver_class}:{pr.morphometrics.area_sqm:.6f};".encode())
    for ga in gap_assessments:
        hasher.update(f"G:{ga.gap_id}:{ga.gap_sliver_class}:{ga.morphometrics.area_sqm:.6f};".encode())

    return VillageSliverReport(
        village_id=village_id,
        village_code=village_code,
        village_name_en=village_name_en,
        metric_epsg=metric_epsg,
        algorithm_version=SLIVER_DETECTOR_ALGORITHM_VERSION,
        evaluated_at_utc=datetime.now(timezone.utc),
        parcel_profiles=tuple(parcel_profiles),
        gap_assessments=tuple(gap_assessments),
        total_parcels_checked=len(parcel_profiles),
        degenerate_shard_count=sum(1 for p in parcel_profiles if p.sliver_class == "DEGENERATE_SHARD_CANDIDATE"),
        elongated_sliver_count=sum(1 for p in parcel_profiles if p.sliver_class == "ELONGATED_STRIP_OR_SLIVER"),
        elongated_corridor_count=sum(1 for p in parcel_profiles if p.sliver_class == "ELONGATED_CORRIDOR_PARCEL"),
        legitimate_small_parcel_count=sum(1 for p in parcel_profiles if p.sliver_class == "LEGITIMATE_SMALL_PARCEL"),
        standard_parcel_count=sum(1 for p in parcel_profiles if p.sliver_class == "STANDARD_PARCEL"),
        flagged_parcel_count=sum(1 for p in parcel_profiles if p.is_flagged_for_review),
        total_gaps_assessed=len(gap_assessments),
        razor_gap_sliver_count=sum(1 for g in gap_assessments if g.gap_sliver_class == "RAZOR_GAP_SLIVER"),
        corridor_gap_strip_count=sum(1 for g in gap_assessments if g.gap_sliver_class == "CORRIDOR_GAP_STRIP"),
        block_gap_polygon_count=sum(1 for g in gap_assessments if g.gap_sliver_class == "BLOCK_GAP_POLYGON"),
        report_hash=hasher.hexdigest(),
    )


def detect_village_slivers(
    dataset: RawVillageDataset,
    *,
    adjacency: VillageAdjacencyReport | None = None,
    topology_report: VillageTopologyIssuesReport | None = None,
    config: SliverDetectorConfig | None = None,
) -> VillageSliverReport:
    """Convenience wrapper running Module 6 directly against a RawVillageDataset."""
    return detect_slivers(
        dataset.parcels,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        adjacency=adjacency,
        topology_report=topology_report,
        config=config,
    )
