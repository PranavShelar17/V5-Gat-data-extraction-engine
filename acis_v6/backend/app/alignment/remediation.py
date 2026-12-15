"""Controlled P0/P1 Investigation & Non-Destructive Candidate Remediation Engine (ACIS V6 Phase 5.6).

Addresses `WGS84_REPROJECTION_DEGENERACY` and `P0_CRITICAL`/`P1_HIGH` triage diagnostics while
enforcing strict immutability and governance protections:
- Never modifies or overwrites `RAW_BHUNAKSHA` (`version_no = 1`).
- Never silently modifies existing `CANDIDATE_ALIGNED` (`version_no = 1`) geometries.
- Stores any proposed geometry correction strictly as a new `CANDIDATE_ALIGNED` `version_no = 2`
  row (`is_current = False`, `review_status = 'PENDING'`, `source_authority = 'AI_ALIGNED'`) with
  complete parent lineage and before/after metrics in `metadata_json`.
- Never promotes geometry to `HUMAN_APPROVED`, never deletes small parcels or digitizer shards,
  and never claims survey-grade accuracy without independent RTK/GNSS control points.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import time
from typing import Sequence

from geoalchemy2.elements import WKTElement
import numpy as np
from pyproj import Transformer
import shapely
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.alignment.gcp_ingestion import _dec
from app.alignment.validator import LoadedCandidateParcel
from app.alignment.vertex_solver import _to_multipolygon
from app.gis.planar_graph import (
    PlanarGraphConfig,
    PlanarGraphParcelInput,
    VillagePlanarGraph,
    build_planar_graph,
)
from app.gis.precision import canonical_coord_key
from app.gis.raw_geometry import RawVillageDataset
from app.models.geometry_topology import ParcelGeometryVersion
from app.models.governance import AlgorithmConfig, AuditLog, ProcessingJob

REMEDIATION_VERSION = "v6_phase5_6_remediation_1.0"
REMEDIATION_ALGO_TAG = "v6_phase5_6_remediation"


@dataclass(frozen=True)
class RemediationConfig:
    """Explicit parameters for non-destructive dual-CRS clearance remediation."""

    min_utm_clearance_m: float = 0.05
    nudge_steps_m: tuple[float, ...] = (0.05, 0.10, 0.20, 0.35, 0.50)
    max_area_delta_vs_v1_pct: float = 1.0


@dataclass(frozen=True)
class RemediatedParcelCandidate:
    """One proposed `version_no = 2` candidate geometry with full before/after lineage."""

    parcel_id: int
    gat_no: str
    parent_raw_geom_version_id: int
    parent_cand_v1_geom_version_id: int
    raw_source_hash: str
    v1_source_hash: str
    v2_source_hash: str
    remediation_type: str
    before_utm_valid: bool
    after_utm_valid: bool
    before_wgs84_valid: bool
    after_wgs84_valid: bool
    before_utm_clearance_m: float
    after_utm_clearance_m: float
    before_area_sqm: float
    after_area_sqm: float
    area_delta_vs_v1_pct: float
    max_vertex_shift_vs_v1_m: float
    geom_utm: MultiPolygon
    geom_wgs84: MultiPolygon


@dataclass(frozen=True)
class VillageRemediationResult:
    """Complete remediation outcome for one village (read-only until persisted)."""

    village_id: int
    village_code: str
    village_name_en: str
    metric_epsg: int
    remediation_version: str
    evaluated_at_utc: datetime
    runtime_sec: float
    remediated_parcels: tuple[RemediatedParcelCandidate, ...]
    unremediated_degenerate_pids: tuple[int, ...]
    result_hash: str


@dataclass(frozen=True)
class PersistedRemediationSummary:
    """Database persistence summary for proposed `version_no = 2` candidate rows."""

    village_id: int
    village_code: str
    village_name_en: str
    job_id: str
    versions_inserted: int
    reused_existing: bool
    result_hash: str
    runtime_sec: float


def _find_pinched_vertex_and_segment(poly: Polygon, min_clr_m: float) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]] | None:
    """Locate the vertex (x, y) and opposing segment ((ax, ay), (bx, by)) causing < min_clr_m."""
    coords = list(poly.exterior.coords)[:-1]
    n = len(coords)
    if n < 3:
        return None
    best_d = min_clr_m
    best_pair = None
    for i in range(n):
        pt = Point(coords[i])
        for j in range(n):
            j2 = (j + 1) % n
            if i in (j, j2):
                continue
            seg = LineString([coords[j], coords[j2]])
            d = float(pt.distance(seg))
            if d < best_d:
                best_d = d
                best_pair = (coords[i], coords[j], coords[j2])
    return best_pair


def _reproject_polygon_wgs84(geom_utm: BaseGeometry, transformer: Transformer) -> MultiPolygon:
    """Reproject UTM geometry cleanly to WGS84 MultiPolygon."""
    wgs = shapely.transform(
        geom_utm,
        lambda xy: np.column_stack(transformer.transform(xy[:, 0], xy[:, 1])),
    )
    return _to_multipolygon(wgs)


def remediate_wgs84_degeneracies_for_village(
    dataset: RawVillageDataset,
    v1_candidates: dict[int, LoadedCandidateParcel],
    *,
    config: RemediationConfig | None = None,
) -> VillageRemediationResult:
    """Remediate `WGS84_REPROJECTION_DEGENERACY` via shared-vertex planar clearance nudges.

    Moves ONLY shared planar vertices around sub-5cm boundary pinches so adjacent parcels
    remain edge-locked with 0.0m shared-boundary gap and become valid in both UTM and WGS84.
    """
    t0 = time.perf_counter()
    cfg = config or RemediationConfig()
    epsg = int(dataset.resolved_metric_epsg)
    to_wgs = Transformer.from_crs(epsg, 4326, always_xy=True)
    raw_by_pid = {rp.parcel_id: rp for rp in dataset.parcels}

    # Identify parcels needing dual-CRS clearance remediation
    degen_pids: list[int] = []
    for rp in dataset.parcels:
        cp = v1_candidates.get(rp.parcel_id)
        if cp is None:
            continue
        utm_clr = float(shapely.minimum_clearance(cp.geom_utm)) if not cp.geom_utm.is_empty else 0.0
        wgs_ok = bool(cp.geom_wgs84 is not None and not cp.geom_wgs84.is_empty and cp.geom_wgs84.is_valid)
        if (not cp.geom_utm.is_valid) or (not wgs_ok) or (utm_clr < cfg.min_utm_clearance_m):
            degen_pids.append(rp.parcel_id)

    if not degen_pids:
        empty_hash = hashlib.sha256(f"{REMEDIATION_VERSION}:{dataset.village_code}:NONE".encode()).hexdigest()
        return VillageRemediationResult(
            village_id=dataset.village_id,
            village_code=dataset.village_code,
            village_name_en=dataset.village_name_en,
            metric_epsg=epsg,
            remediation_version=REMEDIATION_VERSION,
            evaluated_at_utc=datetime.now(timezone.utc),
            runtime_sec=round(time.perf_counter() - t0, 3),
            remediated_parcels=(),
            unremediated_degenerate_pids=(),
            result_hash=empty_hash,
        )

    # Build shared planar graph on v1 candidate geometries so shared vertices move together
    cand_inputs = [
        PlanarGraphParcelInput(
            parcel_id=rp.parcel_id,
            gat_no=rp.gat_no,
            geom_utm=v1_candidates[rp.parcel_id].geom_utm,
            parcel_kind=rp.parcel_kind,
            geom_version_id=v1_candidates[rp.parcel_id].geom_version_id,
            source_hash=v1_candidates[rp.parcel_id].source_hash,
        )
        for rp in dataset.parcels
        if rp.parcel_id in v1_candidates
    ]
    c_graph: VillagePlanarGraph = build_planar_graph(
        cand_inputs,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=epsg,
        config=PlanarGraphConfig(),
    )

    prec = c_graph.coord_hash_precision
    # Build mutable polygon rings keyed by canonical vertex coordinate key
    poly_rings: dict[int, list[tuple[list[tuple[float, float]], list[list[tuple[float, float]]]]]] = {}
    key_to_pids: dict[tuple[float, float], set[int]] = {}
    for rp in dataset.parcels:
        cp = v1_candidates.get(rp.parcel_id)
        if cp is None:
            continue
        mp = _to_multipolygon(cp.geom_utm)
        parts = []
        for p in mp.geoms:
            ext = list(p.exterior.coords)[:-1]
            holes = [list(h.coords)[:-1] for h in p.interiors]
            parts.append((ext, holes))
            for x, y in ext:
                key_to_pids.setdefault(canonical_coord_key(x, y, prec), set()).add(rp.parcel_id)
            for h in holes:
                for x, y in h:
                    key_to_pids.setdefault(canonical_coord_key(x, y, prec), set()).add(rp.parcel_id)
        poly_rings[rp.parcel_id] = parts

    coord_overrides: dict[tuple[float, float], tuple[float, float]] = {}

    def _apply_overrides(pid: int, extra: dict[tuple[float, float], tuple[float, float]] | None = None) -> MultiPolygon:
        parts_out: list[Polygon] = []
        for ext, holes in poly_rings[pid]:
            ext_n = [extra.get(canonical_coord_key(x, y, prec), coord_overrides.get(canonical_coord_key(x, y, prec), (x, y))) if extra else coord_overrides.get(canonical_coord_key(x, y, prec), (x, y)) for x, y in ext]
            holes_n = [
                [extra.get(canonical_coord_key(x, y, prec), coord_overrides.get(canonical_coord_key(x, y, prec), (x, y))) if extra else coord_overrides.get(canonical_coord_key(x, y, prec), (x, y)) for x, y in h]
                for h in holes
            ]
            parts_out.append(Polygon(ext_n, holes_n))
        return MultiPolygon(parts_out)

    modified_pids: set[int] = set()
    unresolved_pids: list[int] = []

    for pid in degen_pids:
        cur_mp = _apply_overrides(pid)
        cur_wgs = _reproject_polygon_wgs84(cur_mp, to_wgs)
        cur_clr = float(shapely.minimum_clearance(cur_mp))
        if cur_mp.is_valid and cur_wgs.is_valid and cur_clr >= cfg.min_utm_clearance_m:
            continue

        pinch = None
        for part in cur_mp.geoms:
            pinch = _find_pinched_vertex_and_segment(part, cfg.min_utm_clearance_m)
            if pinch is not None:
                break
        if pinch is None:
            unresolved_pids.append(pid)
            continue

        vx_pt, seg_a, seg_b = pinch
        vkey = canonical_coord_key(vx_pt[0], vx_pt[1], prec)
        dx, dy = seg_b[0] - seg_a[0], seg_b[1] - seg_a[1]
        seg_len = math.hypot(dx, dy)
        if seg_len <= 1e-9:
            unresolved_pids.append(pid)
            continue
        nx, ny = -dy / seg_len, dx / seg_len
        ux, uy = dx / seg_len, dy / seg_len
        # Candidate orthogonal + oblique directions away from the grazing edge
        dirs = [(nx, ny), (-nx, -ny), ((nx + ux) / math.sqrt(2.0), (ny + uy) / math.sqrt(2.0)), ((-nx - ux) / math.sqrt(2.0), (-ny - uy) / math.sqrt(2.0))]

        incident_pids = sorted(key_to_pids.get(vkey, {pid}))
        solved = False
        for step_m in cfg.nudge_steps_m:
            for dir_x, dir_y in dirs:
                trial_xy = (vx_pt[0] + step_m * dir_x, vx_pt[1] + step_m * dir_y)
                extra = {vkey: trial_xy}
                all_ok = True
                for inc_pid in incident_pids:
                    t_mp = _apply_overrides(inc_pid, extra)
                    if (not t_mp.is_valid) or t_mp.is_empty:
                        all_ok = False
                        break
                    if float(shapely.minimum_clearance(t_mp)) < cfg.min_utm_clearance_m:
                        all_ok = False
                        break
                    v1_area = float(v1_candidates[inc_pid].geom_utm.area)
                    if abs((float(t_mp.area) - v1_area) / max(v1_area, 1e-6)) * 100.0 > cfg.max_area_delta_vs_v1_pct:
                        all_ok = False
                        break
                    t_wgs = _reproject_polygon_wgs84(t_mp, to_wgs)
                    if (not t_wgs.is_valid) or t_wgs.is_empty:
                        all_ok = False
                        break
                if all_ok:
                    coord_overrides[vkey] = trial_xy
                    modified_pids.update(incident_pids)
                    solved = True
                    break
            if solved:
                break
        if not solved:
            unresolved_pids.append(pid)

    remediated: list[RemediatedParcelCandidate] = []
    for pid in sorted(modified_pids):
        rp = raw_by_pid[pid]
        cp = v1_candidates[pid]
        v2_utm = _apply_overrides(pid)
        v2_wgs = _reproject_polygon_wgs84(v2_utm, to_wgs)
        v1_area = float(cp.geom_utm.area)
        v2_area = float(v2_utm.area)
        area_pct = ((v2_area - v1_area) / max(v1_area, 1e-6)) * 100.0
        max_shift = max(
            (math.hypot(new_xy[0] - old_xy[0], new_xy[1] - old_xy[1]) for k, new_xy in coord_overrides.items() if pid in key_to_pids.get(k, set()) for old_xy in [k]),
            default=0.0,
        )
        # Recompute actual coordinate shift from overrides touching this parcel
        shifts = []
        for ext, holes in poly_rings[pid]:
            for x, y in ext:
                ck = canonical_coord_key(x, y, prec)
                if ck in coord_overrides:
                    nx_y = coord_overrides[ck]
                    shifts.append(math.hypot(nx_y[0] - x, nx_y[1] - y))
        max_shift = max(shifts) if shifts else 0.0
        v2_hash = hashlib.sha256(v2_wgs.wkb).hexdigest()
        remediated.append(
            RemediatedParcelCandidate(
                parcel_id=pid,
                gat_no=rp.gat_no,
                parent_raw_geom_version_id=rp.geom_version_id,
                parent_cand_v1_geom_version_id=cp.geom_version_id,
                raw_source_hash=rp.source_hash,
                v1_source_hash=cp.source_hash,
                v2_source_hash=v2_hash,
                remediation_type="WGS84_CLEARANCE_NUDGE",
                before_utm_valid=bool(cp.geom_utm.is_valid),
                after_utm_valid=bool(v2_utm.is_valid),
                before_wgs84_valid=bool(cp.geom_wgs84.is_valid),
                after_wgs84_valid=bool(v2_wgs.is_valid),
                before_utm_clearance_m=float(shapely.minimum_clearance(cp.geom_utm)),
                after_utm_clearance_m=float(shapely.minimum_clearance(v2_utm)),
                before_area_sqm=round(v1_area, 4),
                after_area_sqm=round(v2_area, 4),
                area_delta_vs_v1_pct=round(area_pct, 4),
                max_vertex_shift_vs_v1_m=round(max_shift, 4),
                geom_utm=v2_utm,
                geom_wgs84=v2_wgs,
            )
        )

    h = hashlib.sha256()
    h.update(f"{REMEDIATION_VERSION}:{dataset.village_code}:".encode())
    for rc in remediated:
        h.update(f"{rc.parcel_id}:{rc.v1_source_hash}:{rc.v2_source_hash};".encode())

    return VillageRemediationResult(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=epsg,
        remediation_version=REMEDIATION_VERSION,
        evaluated_at_utc=datetime.now(timezone.utc),
        runtime_sec=round(time.perf_counter() - t0, 3),
        remediated_parcels=tuple(remediated),
        unremediated_degenerate_pids=tuple(unresolved_pids),
        result_hash=h.hexdigest(),
    )


def persist_remediated_candidate_versions(
    session: Session,
    result: VillageRemediationResult,
    *,
    config: RemediationConfig | None = None,
) -> PersistedRemediationSummary:
    """Persist proposed `CANDIDATE_ALIGNED` `version_no = 2` rows idempotently (`PENDING` review).

    Never mutates `RAW_BHUNAKSHA` (`version_no = 1`) or existing `CANDIDATE_ALIGNED` (`version_no = 1`).
    """
    t0 = time.perf_counter()
    cfg = config or RemediationConfig()
    if not result.remediated_parcels:
        return PersistedRemediationSummary(
            village_id=result.village_id,
            village_code=result.village_code,
            village_name_en=result.village_name_en,
            job_id="",
            versions_inserted=0,
            reused_existing=True,
            result_hash=result.result_hash,
            runtime_sec=round(time.perf_counter() - t0, 3),
        )

    existing_audit = session.execute(
        text(
            """
            SELECT after_hash FROM audit_logs
            WHERE action = 'PHASE_5_6_CANDIDATE_REMEDIATION'
              AND entity_type = 'VILLAGE'
              AND entity_id = :vcode
              AND after_hash = :rhash
            LIMIT 1
            """
        ),
        {"vcode": result.village_code, "rhash": result.result_hash},
    ).scalar_one_or_none()
    pids = [r.parcel_id for r in result.remediated_parcels]
    existing_v2 = int(
        session.execute(
            text(
                "SELECT COUNT(*) FROM parcel_geometry_versions "
                "WHERE parcel_id = ANY(:pids) AND stage = 'CANDIDATE_ALIGNED' AND version_no = 2"
            ),
            {"pids": pids},
        ).scalar_one()
    )
    if existing_audit is not None and existing_v2 == len(pids):
        return PersistedRemediationSummary(
            village_id=result.village_id,
            village_code=result.village_code,
            village_name_en=result.village_name_en,
            job_id="",
            versions_inserted=0,
            reused_existing=True,
            result_hash=result.result_hash,
            runtime_sec=round(time.perf_counter() - t0, 3),
        )

    algo_row = session.execute(
        select(AlgorithmConfig).where(
            AlgorithmConfig.version_tag == REMEDIATION_ALGO_TAG,
            AlgorithmConfig.model_version == REMEDIATION_VERSION,
        )
    ).scalar_one_or_none()
    if algo_row is None:
        algo_row = AlgorithmConfig(
            version_tag=REMEDIATION_ALGO_TAG,
            model_version=REMEDIATION_VERSION,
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

    # Clear ONLY prior version_no = 2 rows for these remediated parcels if result_hash changed
    if existing_v2 > 0:
        session.execute(
            text(
                "DELETE FROM parcel_geometry_versions "
                "WHERE parcel_id = ANY(:pids) AND stage = 'CANDIDATE_ALIGNED' AND version_no = 2"
            ),
            {"pids": pids},
        )
        session.flush()

    inserted = 0
    for rec in result.remediated_parcels:
        pgv = ParcelGeometryVersion(
            parcel_id=rec.parcel_id,
            job_id=job.job_id,
            batch_id=None,
            stage="CANDIDATE_ALIGNED",
            version_no=2,
            is_current=False,
            geom_wgs84=WKTElement(rec.geom_wgs84.wkt, srid=4326),
            geom_utm=WKTElement(rec.geom_utm.wkt, srid=result.metric_epsg),
            source_dataset=f"ACIS_V6_PHASE5_6_{result.village_code}",
            source_feature_id=rec.gat_no,
            source_crs_original=f"EPSG:{result.metric_epsg}",
            target_utm_epsg=result.metric_epsg,
            algorithm_version=REMEDIATION_VERSION,
            model_version=REMEDIATION_ALGO_TAG,
            area_sqm=_dec(rec.after_area_sqm, 4),
            area_change_pct=_dec(rec.area_delta_vs_v1_pct, 4),
            is_valid_geom=bool(rec.after_utm_valid and rec.after_wgs84_valid),
            validity_reason=None,
            source_authority="AI_ALIGNED",
            source_hash=rec.v2_source_hash,
            validation_status="NEEDS_REVIEW",
            review_status="PENDING",
            metadata_json={
                "remediation_type": rec.remediation_type,
                "parent_raw_geom_version_id": rec.parent_raw_geom_version_id,
                "parent_cand_v1_geom_version_id": rec.parent_cand_v1_geom_version_id,
                "raw_source_hash": rec.raw_source_hash,
                "v1_source_hash": rec.v1_source_hash,
                "before_utm_valid": rec.before_utm_valid,
                "after_utm_valid": rec.after_utm_valid,
                "before_wgs84_valid": rec.before_wgs84_valid,
                "after_wgs84_valid": rec.after_wgs84_valid,
                "before_utm_clearance_m": rec.before_utm_clearance_m,
                "after_utm_clearance_m": rec.after_utm_clearance_m,
                "before_area_sqm": rec.before_area_sqm,
                "after_area_sqm": rec.after_area_sqm,
                "area_delta_vs_v1_pct": rec.area_delta_vs_v1_pct,
                "max_vertex_shift_vs_v1_m": rec.max_vertex_shift_vs_v1_m,
            },
        )
        session.add(pgv)
        inserted += 1
    session.flush()

    session.add(
        AuditLog(
            action="PHASE_5_6_CANDIDATE_REMEDIATION",
            entity_type="VILLAGE",
            entity_id=result.village_code,
            before_hash=cfg.min_utm_clearance_m.__str__(),
            after_hash=result.result_hash,
            metadata_json={
                "village_name_en": result.village_name_en,
                "remediation_version": REMEDIATION_VERSION,
                "versions_inserted": inserted,
                "remediated_parcel_ids": pids,
                "unremediated_pids": list(result.unremediated_degenerate_pids),
            },
        )
    )
    session.flush()

    return PersistedRemediationSummary(
        village_id=result.village_id,
        village_code=result.village_code,
        village_name_en=result.village_name_en,
        job_id=str(job.job_id),
        versions_inserted=inserted,
        reused_existing=False,
        result_hash=result.result_hash,
        runtime_sec=round(time.perf_counter() - t0, 3),
    )
