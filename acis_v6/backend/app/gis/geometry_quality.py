"""Module 2 — Non-Destructive Geometry Quality Engine (ACIS V6 Phase 4.3).

Assesses raw cadastral parcels across 13 geometric, morphometric, area, and identifier
quality checks. Performs strictly classification and diagnostic reporting:
- Never auto-repairs, moves, snaps, simplifies, clips, or deletes source geometries.
- Surfaces both loaded RAW_BHUNAKSHA geometries and ingestion_rejections entries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import math
from typing import Iterable, Protocol, Sequence

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

from app.gis.raw_geometry import RawParcelContext, RawVillageDataset, RejectedRawRecord

GEOMETRY_QUALITY_ALGORITHM_VERSION = "v6_geom_quality_1.0"


class ParcelLike(Protocol):
    parcel_id: int | None
    gat_no: str
    parcel_kind: str
    geom_version_id: int | None
    geom_utm: BaseGeometry | None
    recorded_area_ha: float | None


@dataclass(frozen=True)
class QualityParcelInput:
    """Lightweight synthetic or candidate parcel container for quality engine testing."""

    parcel_id: int | None
    gat_no: str
    geom_utm: BaseGeometry | None
    parcel_kind: str = "SQLITE_GAT"
    geom_version_id: int | None = None
    recorded_area_ha: float | None = None


@dataclass(frozen=True)
class GeometryQualityConfig:
    """Configurable, documented thresholds for cadastral quality checks."""

    small_polygon_high_sqm: float = 10.0
    small_polygon_medium_sqm: float = 100.0
    area_mismatch_medium_pct: float = 25.0
    area_mismatch_critical_pct: float = 75.0
    min_segment_length_m: float = 0.01
    min_spike_angle_deg: float = 1.0
    max_village_outlier_dist_m: float = 15000.0
    small_hole_area_sqm: float = 250.0
    utm_min_easting_m: float = 100000.0
    utm_max_easting_m: float = 900000.0
    utm_min_northing_m: float = 0.0
    utm_max_northing_m: float = 9500000.0


@dataclass(frozen=True)
class GeometryQualityIssue:
    """Audit record describing a single detected quality issue (zero coordinate mutation)."""

    village_code: str
    parcel_id: int | None
    gat_no: str
    issue_category: str
    severity: str  # 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
    source_geom_version_id: int | None
    metric_value: float | None
    diagnostic_msg: str
    recommended_action: str
    source_stage: str = "RAW_BHUNAKSHA"


@dataclass(frozen=True)
class VillageQualityReport:
    """Complete deterministic geometry quality report for one village."""

    village_id: int | None
    village_code: str
    village_name_en: str
    algorithm_version: str
    evaluated_at_utc: datetime
    total_parcels_checked: int
    rejected_inputs_checked: int
    clean_parcel_count: int
    issue_count: int
    issues_by_category: dict[str, int]
    issues_by_severity: dict[str, int]
    issues: tuple[GeometryQualityIssue, ...]


def _extract_polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return []


def _analyze_ring_spikes_and_short_segments(
    coords: Sequence[tuple[float, ...]],
    min_seg_len_m: float,
    min_spike_deg: float,
) -> tuple[int, int, float | None]:
    """Inspect ring segments for duplicate/zero-length steps and razor-sharp interior spikes."""
    n = len(coords) - 1
    if n < 3:
        return 0, 0, None

    dup_or_tiny = 0
    spike_count = 0
    min_angle_seen: float | None = None
    cos_threshold = math.cos(math.radians(min_spike_deg))

    pts = [(float(c[0]), float(c[1])) for c in coords[:-1]]
    segs: list[tuple[float, float, float]] = []
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length < min_seg_len_m:
            dup_or_tiny += 1
        segs.append((dx, dy, length))

    for i in range(n):
        dx_prev, dy_prev, l_prev = segs[(i - 1) % n]
        dx_next, dy_next, l_next = segs[i]
        if l_prev < 1e-9 or l_next < 1e-9:
            continue
        # Reverse incoming vector so dot product measures interior turn angle between adjacent edges
        ux, uy = -dx_prev / l_prev, -dy_prev / l_prev
        vx, vy = dx_next / l_next, dy_next / l_next
        dot = max(-1.0, min(1.0, ux * vx + uy * vy))
        if dot > cos_threshold:
            spike_count += 1
        angle_deg = math.degrees(math.acos(dot))
        if min_angle_seen is None or angle_deg < min_angle_seen:
            min_angle_seen = angle_deg

    return dup_or_tiny, spike_count, min_angle_seen


def _check_coordinate_bounds(geom: BaseGeometry, cfg: GeometryQualityConfig) -> tuple[bool, tuple[float, float, float, float]]:
    minx, miny, maxx, maxy = geom.bounds
    in_zone = (
        cfg.utm_min_easting_m <= minx <= maxx <= cfg.utm_max_easting_m
        and cfg.utm_min_northing_m <= miny <= maxy <= cfg.utm_max_northing_m
    )
    return in_zone, (minx, miny, maxx, maxy)


def evaluate_parcel_geometries(
    parcels: Sequence[ParcelLike],
    *,
    rejected_records: Sequence[RejectedRawRecord] = (),
    village_id: int | None = None,
    village_code: str = "UNKNOWN",
    village_name_en: str = "UnknownVillage",
    config: GeometryQualityConfig | None = None,
) -> VillageQualityReport:
    """Evaluate all 13 geometry quality checks strictly without altering input geometries."""
    cfg = config or GeometryQualityConfig()
    issues: list[GeometryQualityIssue] = []

    # 1. Surface ingestion-stage rejections (e.g., SQLite self-intersections held out in Stage C)
    for rej in rejected_records:
        gat = str(rej.gat_ref or "UNKNOWN")
        detail = str(rej.reason_detail or "")
        if "Self-intersection" in detail or "self-intersection" in detail.lower():
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=None,
                    gat_no=gat,
                    issue_category="SELF_INTERSECTION",
                    severity="CRITICAL",
                    source_geom_version_id=None,
                    metric_value=None,
                    diagnostic_msg=detail,
                    recommended_action="MANUAL_VERTEX_UNCROSS",
                    source_stage="INGESTION_REJECTION",
                )
            )
        else:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=None,
                    gat_no=gat,
                    issue_category="INVALID_POLYGON",
                    severity="CRITICAL",
                    source_geom_version_id=None,
                    metric_value=None,
                    diagnostic_msg=detail,
                    recommended_action="MANUAL_QGIS_RING_FIX",
                    source_stage="INGESTION_REJECTION",
                )
            )

    # Precompute median centroid across finite valid geometries for outlier check
    centroids_xy: list[tuple[float, float]] = []
    for p in parcels:
        g = p.geom_utm
        if g is not None and not g.is_empty:
            in_z, _ = _check_coordinate_bounds(g, cfg)
            if in_z:
                c = g.centroid
                centroids_xy.append((float(c.x), float(c.y)))

    med_x = float(np.median([pt[0] for pt in centroids_xy])) if centroids_xy else None
    med_y = float(np.median([pt[1] for pt in centroids_xy])) if centroids_xy else None

    seen_gat_keys: dict[str, int] = {}
    geom_hash_groups: dict[str, list[ParcelLike]] = {}

    for p in parcels:
        gat = str(p.gat_no or "").strip()
        pid = p.parcel_id
        gvid = p.geom_version_id
        g = p.geom_utm

        # Check duplicate Gat ID inside village
        gat_norm = gat.lower()
        if gat_norm:
            seen_gat_keys[gat_norm] = seen_gat_keys.get(gat_norm, 0) + 1
            if seen_gat_keys[gat_norm] == 2:
                issues.append(
                    GeometryQualityIssue(
                        village_code=village_code,
                        parcel_id=pid,
                        gat_no=gat,
                        issue_category="DUPLICATE_GAT_ID",
                        severity="HIGH",
                        source_geom_version_id=gvid,
                        metric_value=2.0,
                        diagnostic_msg=f"Multiple parcels share gat_no={gat!r} within village {village_code}",
                        recommended_action="VERIFY_SPLIT_OR_7_12",
                    )
                )

        # Empty check
        if g is None or g.is_empty:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="EMPTY_GEOMETRY",
                    severity="CRITICAL",
                    source_geom_version_id=gvid,
                    metric_value=0.0,
                    diagnostic_msg="Geometry is None or empty",
                    recommended_action="RECHECK_SOURCE_RECORD",
                )
            )
            continue

        # Unexpected geometry type
        if g.geom_type not in ("Polygon", "MultiPolygon"):
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="UNEXPECTED_GEOM_TYPE",
                    severity="CRITICAL",
                    source_geom_version_id=gvid,
                    metric_value=None,
                    diagnostic_msg=f"Expected Polygon/MultiPolygon, found {g.geom_type}",
                    recommended_action="EXCLUDE_FROM_PLANAR_FACES",
                )
            )
            continue

        # OGC Validity & Self-Intersection check (non-destructive)
        if not g.is_valid:
            reason = explain_validity(g)
            is_self = "self-intersection" in reason.lower()
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="SELF_INTERSECTION" if is_self else "INVALID_POLYGON",
                    severity="CRITICAL",
                    source_geom_version_id=gvid,
                    metric_value=None,
                    diagnostic_msg=reason,
                    recommended_action="MANUAL_VERTEX_UNCROSS" if is_self else "MANUAL_QGIS_RING_FIX",
                )
            )

        # Coordinate outlier check
        in_zone, bnds = _check_coordinate_bounds(g, cfg)
        if not in_zone:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="COORDINATE_OUTLIER",
                    severity="CRITICAL",
                    source_geom_version_id=gvid,
                    metric_value=None,
                    diagnostic_msg=f"UTM bounds {bnds} outside plausible metric UTM corridor",
                    recommended_action="VERIFY_SOURCE_PROJECTION",
                )
            )
        elif med_x is not None and med_y is not None:
            c = g.centroid
            dist = math.hypot(float(c.x) - med_x, float(c.y) - med_y)
            if dist > cfg.max_village_outlier_dist_m:
                issues.append(
                    GeometryQualityIssue(
                        village_code=village_code,
                        parcel_id=pid,
                        gat_no=gat,
                        issue_category="COORDINATE_OUTLIER",
                        severity="CRITICAL",
                        source_geom_version_id=gvid,
                        metric_value=round(dist, 2),
                        diagnostic_msg=f"Parcel centroid displaced {dist:.1f} m from village median centroid",
                        recommended_action="VERIFY_SOURCE_PROJECTION",
                    )
                )

        # Zero-area & Extremely small polygon checks
        area_sqm = float(g.area)
        if area_sqm <= 0.0:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="ZERO_AREA_GEOMETRY",
                    severity="CRITICAL",
                    source_geom_version_id=gvid,
                    metric_value=area_sqm,
                    diagnostic_msg=f"Measured UTM area <= 0 ({area_sqm})",
                    recommended_action="REJECT_DEGENERATE_FEATURE",
                )
            )
        elif area_sqm < cfg.small_polygon_high_sqm:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="EXTREMELY_SMALL_POLYGON",
                    severity="HIGH",
                    source_geom_version_id=gvid,
                    metric_value=round(area_sqm, 4),
                    diagnostic_msg=f"Very small polygon area={area_sqm:.4f} sqm (< {cfg.small_polygon_high_sqm} sqm)",
                    recommended_action="INSPECT_COLLAPSED_OR_UTILITY_PARCEL",
                )
            )
        elif area_sqm < cfg.small_polygon_medium_sqm:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="EXTREMELY_SMALL_POLYGON",
                    severity="MEDIUM",
                    source_geom_version_id=gvid,
                    metric_value=round(area_sqm, 4),
                    diagnostic_msg=f"Small polygon area={area_sqm:.2f} sqm (< {cfg.small_polygon_medium_sqm} sqm)",
                    recommended_action="INSPECT_COLLAPSED_OR_UTILITY_PARCEL",
                )
            )

        # Recorded vs measured area discrepancy
        if p.recorded_area_ha is not None and p.recorded_area_ha > 0.0 and area_sqm > 0.0:
            rec_sqm = float(p.recorded_area_ha) * 10000.0
            diff_pct = abs((area_sqm - rec_sqm) / rec_sqm) * 100.0
            if diff_pct >= cfg.area_mismatch_critical_pct:
                issues.append(
                    GeometryQualityIssue(
                        village_code=village_code,
                        parcel_id=pid,
                        gat_no=gat,
                        issue_category="SUSPICIOUS_AREA_CHANGE",
                        severity="CRITICAL",
                        source_geom_version_id=gvid,
                        metric_value=round(diff_pct, 2),
                        diagnostic_msg=(
                            f"Measured {area_sqm:.2f} sqm vs 7/12 recorded {rec_sqm:.2f} sqm "
                            f"({diff_pct:.1f}% difference)"
                        ),
                        recommended_action="AUDIT_7_12_VS_MAP_GEOMETRY",
                    )
                )
            elif diff_pct >= cfg.area_mismatch_medium_pct:
                issues.append(
                    GeometryQualityIssue(
                        village_code=village_code,
                        parcel_id=pid,
                        gat_no=gat,
                        issue_category="SUSPICIOUS_AREA_CHANGE",
                        severity="MEDIUM",
                        source_geom_version_id=gvid,
                        metric_value=round(diff_pct, 2),
                        diagnostic_msg=(
                            f"Measured {area_sqm:.2f} sqm vs 7/12 recorded {rec_sqm:.2f} sqm "
                            f"({diff_pct:.1f}% difference)"
                        ),
                        recommended_action="AUDIT_7_12_VS_MAP_GEOMETRY",
                    )
                )

        # Multipart & internal holes & ring spike/short-edge inspection
        polys = _extract_polygons(g)
        if len(polys) > 1:
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="UNEXPECTED_MULTIPART",
                    severity="MEDIUM",
                    source_geom_version_id=gvid,
                    metric_value=float(len(polys)),
                    diagnostic_msg=f"MultiPolygon contains {len(polys)} separate polygon parts",
                    recommended_action="VERIFY_LEGITIMATE_SPLIT_PARCEL",
                )
            )

        total_holes = 0
        min_hole_area: float | None = None
        total_dup_tiny = 0
        total_spikes = 0
        min_angle_overall: float | None = None

        for poly in polys:
            d_cnt, s_cnt, a_deg = _analyze_ring_spikes_and_short_segments(
                list(poly.exterior.coords), cfg.min_segment_length_m, cfg.min_spike_angle_deg
            )
            total_dup_tiny += d_cnt
            total_spikes += s_cnt
            if a_deg is not None and (min_angle_overall is None or a_deg < min_angle_overall):
                min_angle_overall = a_deg

            for hole in poly.interiors:
                total_holes += 1
                h_area = float(Polygon(hole).area)
                if min_hole_area is None or h_area < min_hole_area:
                    min_hole_area = h_area
                hd, hs, ha = _analyze_ring_spikes_and_short_segments(
                    list(hole.coords), cfg.min_segment_length_m, cfg.min_spike_angle_deg
                )
                total_dup_tiny += hd
                total_spikes += hs
                if ha is not None and (min_angle_overall is None or ha < min_angle_overall):
                    min_angle_overall = ha

        if total_holes > 0:
            sev = "MEDIUM" if (min_hole_area is not None and min_hole_area < cfg.small_hole_area_sqm) else "LOW"
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="UNUSUAL_INTERNAL_HOLES",
                    severity=sev,
                    source_geom_version_id=gvid,
                    metric_value=round(min_hole_area or 0.0, 2),
                    diagnostic_msg=f"Polygon contains {total_holes} interior hole(s) (smallest={min_hole_area:.2f} sqm)",
                    recommended_action="CHECK_UNMAPPED_WELL_OR_ENCLAVE",
                )
            )

        if total_dup_tiny > 0 or total_spikes > 0:
            sev = "MEDIUM" if total_spikes > 0 else "LOW"
            issues.append(
                GeometryQualityIssue(
                    village_code=village_code,
                    parcel_id=pid,
                    gat_no=gat,
                    issue_category="INVALID_OR_SPIKE_RING",
                    severity=sev,
                    source_geom_version_id=gvid,
                    metric_value=round(min_angle_overall, 4) if min_angle_overall is not None else float(total_dup_tiny),
                    diagnostic_msg=(
                        f"Ring anomalies: short/duplicate segments={total_dup_tiny}, "
                        f"sharp spikes(<{cfg.min_spike_angle_deg}deg)={total_spikes}"
                    ),
                    recommended_action="REVIEW_DIGITIZATION_SPIKE",
                )
            )

        # Normalized canonical geometry hash for duplicate geometry detection (without modifying geometry)
        norm_geom = shapely.normalize(g)
        ghash = hashlib.sha256(norm_geom.wkb).hexdigest()
        geom_hash_groups.setdefault(ghash, []).append(p)

    for ghash, group in geom_hash_groups.items():
        if len(group) >= 2:
            gats_str = ", ".join(str(item.gat_no) for item in group)
            for item in group:
                issues.append(
                    GeometryQualityIssue(
                        village_code=village_code,
                        parcel_id=item.parcel_id,
                        gat_no=str(item.gat_no),
                        issue_category="DUPLICATE_GEOMETRY",
                        severity="HIGH",
                        source_geom_version_id=item.geom_version_id,
                        metric_value=float(len(group)),
                        diagnostic_msg=f"Normalized geometry duplicates parcel group [{gats_str}] (hash={ghash[:12]})",
                        recommended_action="DEDUPLICATE_CADASTRAL_CLAIM",
                    )
                )

    issues_by_cat: dict[str, int] = {}
    issues_by_sev: dict[str, int] = {}
    flagged_parcel_keys: set[tuple[int | None, str]] = set()
    for iss in issues:
        issues_by_cat[iss.issue_category] = issues_by_cat.get(iss.issue_category, 0) + 1
        issues_by_sev[iss.severity] = issues_by_sev.get(iss.severity, 0) + 1
        if iss.source_stage != "INGESTION_REJECTION":
            flagged_parcel_keys.add((iss.parcel_id, iss.gat_no))

    clean_count = max(0, len(parcels) - len(flagged_parcel_keys))
    return VillageQualityReport(
        village_id=village_id,
        village_code=village_code,
        village_name_en=village_name_en,
        algorithm_version=GEOMETRY_QUALITY_ALGORITHM_VERSION,
        evaluated_at_utc=datetime.now(timezone.utc),
        total_parcels_checked=len(parcels),
        rejected_inputs_checked=len(rejected_records),
        clean_parcel_count=clean_count,
        issue_count=len(issues),
        issues_by_category=issues_by_cat,
        issues_by_severity=issues_by_sev,
        issues=tuple(issues),
    )


def evaluate_village_geometry_quality(
    dataset: RawVillageDataset,
    config: GeometryQualityConfig | None = None,
) -> VillageQualityReport:
    """Run all 13 non-destructive quality checks over a loaded RawVillageDataset."""
    return evaluate_parcel_geometries(
        dataset.parcels,
        rejected_records=dataset.rejected_records,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        config=config,
    )
