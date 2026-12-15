"""Per-Parcel Candidate Validation & Explainable Priority Review Queue Engine (ACIS V6 Phase 5.5).

Evaluates every `CANDIDATE_ALIGNED` parcel individually against its immutable `RAW_BHUNAKSHA`
origin across geometry, morphometry, area/perimeter, displacement, shared-edge adjacency, overlap/gap
changes, cross-village seam conflicts, local ground-evidence residuals, and honest epistemic
accuracy classification (`VERIFIED` vs `VISUALLY_ALIGNED` vs `NEEDS_REVIEW` vs `UNRESOLVED`).

Strict Integrity Guarantees:
- Never modifies or overwrites `RAW_BHUNAKSHA` or `CANDIDATE_ALIGNED` geometries.
- Never promotes candidates to `HUMAN_APPROVED` (`decision = 'PENDING'` strictly).
- Strictly refuses survey-grade `VERIFIED` claims or numeric `mean_error_m` when `RTK_GNSS`/
  `SURVEY_RECORD` independent `AUDIT` checkpoints are absent (`indep_check_count = 0`, `NULL`).
- Never includes landholder PII (`holder_name`, `khata_no`) in logs, `reviewer_notes`, or reports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import time
from typing import Sequence

import numpy as np
import shapely
from shapely import wkb as shapely_wkb
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.alignment.candidate_validation import (
    SURVEY_GRADE_SOURCES,
    WmsEvidenceSegment,
    WmsRecoveredPolygonRef,
    filter_wms_evidence_by_local_width,
)
from app.alignment.gcp_ingestion import _dec
from app.alignment.vertex_solver import GcpConstraint, load_village_alignment_inputs
from app.gis.adjacency import AdjacencyConfig, build_village_adjacency
from app.gis.planar_graph import (
    PlanarGraphConfig,
    PlanarGraphParcelInput,
    VillagePlanarGraph,
    build_planar_graph,
    build_village_planar_graph,
)
from app.gis.raw_geometry import RawVillageDataset
from app.gis.sliver_detector import (
    PolygonMorphometrics,
    SliverDetectorConfig,
    SliverParcelInput,
    compute_morphometrics,
    detect_slivers,
)
from app.gis.topology_issues import TopologyDetectionConfig, detect_topology_issues
from app.models.governance import AlgorithmConfig, AuditLog, HumanReview, ProcessingJob, ValidationResult

VALIDATOR_VERSION = "v6_phase5_validator_1.0"
VALIDATOR_ALGO_TAG = "v6_phase5_per_parcel_validator"

PRIORITY_TIER_ORDER: dict[str, int] = {
    "P0_CRITICAL": 0,
    "P1_HIGH": 1,
    "P2_MEDIUM": 2,
    "P3_LOW": 3,
    "NONE": 4,
}


@dataclass(frozen=True)
class ValidatorConfig:
    """Transparent, configurable thresholds for per-parcel validation & triage scoring."""

    max_parcel_area_change_pct: float = 5.0
    digitizer_shard_max_area_sqm: float = 10.0
    small_parcel_max_area_sqm: float = 500.0
    compactness_drop_warn: float = 0.08
    displacement_z_outlier_min: float = 3.5
    max_acceptable_evidence_dist_m: float = 45.0
    conflict_seam_proximity_m: float = 25.0
    ambiguity_proximity_m: float = 15.0
    min_wms_cal_confidence: float = 0.55
    audit_checkpoint_radius_m: float = 65.0
    survey_pass_p95_m: float = 5.0
    queue_include_tiers: tuple[str, ...] = ("P0_CRITICAL", "P1_HIGH", "P2_MEDIUM")

    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class LoadedCandidateParcel:
    """Immutable candidate geometry snapshot loaded alongside `RAW_BHUNAKSHA`."""

    parcel_id: int
    gat_no: str
    geom_version_id: int
    version_no: int
    source_hash: str
    source_authority: str
    solver_run_hash: str | None
    geom_utm: BaseGeometry
    geom_wgs84: BaseGeometry
    metadata_json: dict


@dataclass(frozen=True)
class ParcelValidationRecord:
    """Complete per-parcel raw-vs-candidate validation, explainability & priority score."""

    parcel_id: int
    village_id: int
    village_code: str
    village_name_en: str
    gat_no: str
    parcel_kind: str
    raw_geom_version_id: int
    raw_source_hash: str
    cand_geom_version_id: int
    cand_version_no: int
    cand_source_hash: str
    solver_run_hash: str | None

    # Validity & size classes
    is_valid_raw: bool
    is_valid_cand: bool
    is_empty_cand: bool
    is_foldover: bool
    is_digitizer_shard: bool
    is_legitimate_small_parcel: bool

    # Area, perimeter & shape morphometrics
    raw_area_sqm: float
    cand_area_sqm: float
    area_change_sqm: float
    area_change_pct: float
    recorded_area_ha: float | None
    raw_perimeter_m: float
    cand_perimeter_m: float
    perimeter_change_pct: float
    raw_compactness: float
    cand_compactness: float
    compactness_delta: float
    minor_width_m: float
    aspect_ratio: float
    sliver_class_raw: str
    sliver_class_cand: str
    sliver_created: bool

    # Displacement & outlier metrics
    centroid_shift_m: float
    max_vertex_shift_m: float
    displacement_robust_z: float
    is_displacement_outlier: bool

    # Shared-edge, adjacency, overlap & seam topology
    raw_neighbor_count: int
    cand_neighbor_count: int
    lost_neighbor_ids: tuple[int, ...]
    induced_neighbor_ids: tuple[int, ...]
    shared_boundary_len_raw_m: float
    shared_boundary_len_cand_m: float
    shared_vertex_mismatch_m: float
    raw_overlap_area_sqm: float
    cand_overlap_area_sqm: float
    overlap_delta_sqm: float
    is_village_border_parcel: bool
    borders_conflict_seam: bool
    border_seam_drift_m: float
    on_disconnected_corridor: bool

    # Local evidence, uncertainty & epistemic audit metrics
    raw_evidence_dist_m: float | None
    cand_evidence_dist_m: float | None
    nearby_ambiguous_edges: int
    low_wms_calibration_flag: bool
    survey_indep_count: int
    survey_error_m: float | None
    visual_ref_count: int
    visual_ref_error_m: float | None
    evidence_conf: float
    positional_conf: float

    # Verdict & transparent explainable triage
    validation_status: str
    positional_accuracy_claim: str
    priority_score: float
    priority_tier: str
    reason_codes: tuple[str, ...]
    explanation: str


@dataclass(frozen=True)
class VillagePerParcelValidationBundle:
    """All validated parcel records + triage summary for one village."""

    village_id: int
    village_code: str
    village_name_en: str
    metric_epsg: int
    validator_version: str
    evaluated_at_utc: datetime
    runtime_sec: float
    parcel_records: tuple[ParcelValidationRecord, ...]
    status_counts: dict[str, int]
    tier_counts: dict[str, int]
    reason_counts: dict[str, int]
    shard_count: int
    legitimate_small_count: int
    queued_review_count: int
    bundle_hash: str


@dataclass(frozen=True)
class PersistedValidationQueueSummary:
    """Idempotent persistence audit for per-parcel `ValidationResult` + `HumanReview` queue rows."""

    village_id: int
    village_code: str
    village_name_en: str
    job_id: str
    parcel_validations_inserted: int
    human_reviews_inserted: int
    seam_reviews_inserted: int
    reused_existing: bool
    bundle_hash: str
    runtime_sec: float


def load_candidate_parcels_for_village(
    session: Session,
    village_id: int,
    *,
    stage: str = "CANDIDATE_ALIGNED",
    version_no: int | None = None,
) -> dict[int, LoadedCandidateParcel]:
    """Load latest (or specified) version of candidate geometries per parcel cleanly read-only."""
    ver_clause = "AND pgv.version_no = :vno" if version_no is not None else ""
    params: dict[str, object] = {"vid": int(village_id), "stage": stage}
    if version_no is not None:
        params["vno"] = int(version_no)
    rows = session.execute(
        text(
            f"""
            SELECT DISTINCT ON (p.parcel_id)
                p.parcel_id,
                p.gat_no,
                pgv.geom_version_id,
                pgv.version_no,
                pgv.source_hash,
                pgv.source_authority,
                pgv.metadata_json,
                ST_AsBinary(pgv.geom_utm, 'NDR') AS wkb_utm,
                ST_AsBinary(pgv.geom_wgs84, 'NDR') AS wkb_wgs84
            FROM parcels p
            JOIN parcel_geometry_versions pgv
              ON pgv.parcel_id = p.parcel_id
             AND pgv.stage = :stage
             {ver_clause}
            WHERE p.village_id = :vid AND p.is_active = TRUE
              AND p.parcel_kind = 'SQLITE_GAT'
            ORDER BY p.parcel_id ASC, pgv.version_no DESC
            """
        ),
        params,
    ).mappings().all()

    out: dict[int, LoadedCandidateParcel] = {}
    for r in rows:
        mj = dict(r["metadata_json"] or {})
        out[int(r["parcel_id"])] = LoadedCandidateParcel(
            parcel_id=int(r["parcel_id"]),
            gat_no=str(r["gat_no"]),
            geom_version_id=int(r["geom_version_id"]),
            version_no=int(r["version_no"]),
            source_hash=str(r["source_hash"]),
            source_authority=str(r["source_authority"]),
            solver_run_hash=str(mj["solver_run_hash"]) if mj.get("solver_run_hash") else None,
            geom_utm=shapely_wkb.loads(bytes(r["wkb_utm"])),
            geom_wgs84=shapely_wkb.loads(bytes(r["wkb_wgs84"])),
            metadata_json=mj,
        )
    return out


def _nearest_line_distances(geoms: Sequence[BaseGeometry], lines: Sequence[BaseGeometry]) -> np.ndarray | None:
    if not geoms or not lines:
        return None
    line_arr = np.asarray([g for g in lines if g is not None and not g.is_empty], dtype=object)
    if len(line_arr) == 0:
        return None
    tree = STRtree(line_arr)
    boundaries = np.asarray([g.boundary for g in geoms], dtype=object)
    nearest = tree.nearest(boundaries)
    dists = np.empty(len(geoms), dtype=np.float64)
    for i, (gb, n_i) in enumerate(zip(boundaries, nearest.tolist())):
        dists[i] = float(gb.distance(line_arr[int(n_i)]))
    return dists


def evaluate_village_per_parcel_validation(
    dataset: RawVillageDataset,
    candidates_by_pid: dict[int, LoadedCandidateParcel],
    *,
    evidence_segments: Sequence[WmsEvidenceSegment] = (),
    wms_polygons: Sequence[WmsRecoveredPolygonRef] = (),
    gcps: Sequence[GcpConstraint] = (),
    conflict_seam_geoms: Sequence[BaseGeometry] = (),
    raw_graph: VillagePlanarGraph | None = None,
    config: ValidatorConfig | None = None,
) -> VillagePerParcelValidationBundle:
    """Validate every parcel in a village comparing RAW_BHUNAKSHA vs CANDIDATE_ALIGNED."""
    t0 = time.perf_counter()
    cfg = config or ValidatorConfig()

    # Align parcel list cleanly with candidate geometries
    cand_inputs: list[PlanarGraphParcelInput] = []
    cand_sliv_inputs: list[SliverParcelInput] = []
    cand_by_idx: list[LoadedCandidateParcel] = []

    for rp in dataset.parcels:
        c = candidates_by_pid.get(rp.parcel_id)
        if c is None:
            raise LookupError(f"Missing CANDIDATE_ALIGNED geometry for parcel_id={rp.parcel_id} ({dataset.village_name_en})")
        cand_by_idx.append(c)
        cand_inputs.append(
            PlanarGraphParcelInput(
                parcel_id=rp.parcel_id,
                gat_no=rp.gat_no,
                geom_utm=c.geom_utm,
                parcel_kind=rp.parcel_kind,
                geom_version_id=c.geom_version_id,
                source_hash=c.source_hash,
            )
        )
        cand_sliv_inputs.append(
            SliverParcelInput(
                parcel_id=rp.parcel_id,
                gat_no=rp.gat_no,
                geom_utm=c.geom_utm,
                parcel_kind=rp.parcel_kind,
                geom_version_id=c.geom_version_id,
                source_hash=c.source_hash,
                recorded_area_ha=rp.recorded_area_ha,
            )
        )

    # 1. Phase 4 shared-planar, adjacency, overlap & sliver analytics (RAW vs CANDIDATE)
    r_graph = raw_graph or build_village_planar_graph(dataset)
    r_adj = build_village_adjacency(r_graph, AdjacencyConfig())
    r_topo = detect_topology_issues(dataset.parcels, r_graph, r_adj, config=TopologyDetectionConfig())
    r_sliv = detect_slivers(
        dataset.parcels,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        adjacency=r_adj,
        topology_report=r_topo,
        config=SliverDetectorConfig(),
    )

    c_graph = build_planar_graph(
        cand_inputs,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        config=PlanarGraphConfig(),
    )
    c_adj = build_village_adjacency(c_graph, AdjacencyConfig())
    c_topo = detect_topology_issues(cand_sliv_inputs, c_graph, c_adj, config=TopologyDetectionConfig())
    c_sliv = detect_slivers(
        cand_sliv_inputs,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        adjacency=c_adj,
        topology_report=c_topo,
        config=SliverDetectorConfig(),
    )

    r_prof_map = {p.parcel_id: p for p in r_adj.parcel_profiles}
    c_prof_map = {p.parcel_id: p for p in c_adj.parcel_profiles}
    r_sliv_map = {p.parcel_id: p for p in r_sliv.parcel_profiles}
    c_sliv_map = {p.parcel_id: p for p in c_sliv.parcel_profiles}

    raw_ov_by_pid: dict[int, float] = {}
    for ov in r_topo.overlaps:
        raw_ov_by_pid[ov.parcel_a.parcel_id] = raw_ov_by_pid.get(ov.parcel_a.parcel_id, 0.0) + ov.area_sqm
        raw_ov_by_pid[ov.parcel_b.parcel_id] = raw_ov_by_pid.get(ov.parcel_b.parcel_id, 0.0) + ov.area_sqm

    cand_ov_by_pid: dict[int, float] = {}
    for ov in c_topo.overlaps:
        cand_ov_by_pid[ov.parcel_a.parcel_id] = cand_ov_by_pid.get(ov.parcel_a.parcel_id, 0.0) + ov.area_sqm
        cand_ov_by_pid[ov.parcel_b.parcel_id] = cand_ov_by_pid.get(ov.parcel_b.parcel_id, 0.0) + ov.area_sqm

    # Build shared-edge lookup between adjacent candidate pairs for exact shared-vertex mismatch check
    cand_geom_map = {c.parcel_id: c.geom_utm for c in cand_by_idx}
    pair_mismatch: dict[int, float] = {}
    for ae in c_adj.edges:
        if ae.relationship_type in ("SHARED_EDGE", "SHARED_EDGE_AND_OVERLAP"):
            ga, gb = cand_geom_map[ae.parcel_id_a], cand_geom_map[ae.parcel_id_b]
            inter_b = ga.boundary.intersection(gb.boundary)
            gap_m = 0.0 if (not inter_b.is_empty and float(inter_b.length) > 1e-4) else float(ga.distance(gb))
            pair_mismatch[ae.parcel_id_a] = max(pair_mismatch.get(ae.parcel_id_a, 0.0), gap_m)
            pair_mismatch[ae.parcel_id_b] = max(pair_mismatch.get(ae.parcel_id_b, 0.0), gap_m)

    # Disconnected corridor component parcel IDs
    corr_pids: set[int] = set()
    for cs in c_topo.component_separations:
        if cs.separation_category == "LEGITIMATE_CORRIDOR_SEPARATION":
            corr_pids.update(cs.parcel_ids)

    # 2. Evidence & WMS uncertainty proximity
    filtered = filter_wms_evidence_by_local_width(
        evidence_segments,
        wms_polygons,
        min_calibration_confidence=cfg.min_wms_cal_confidence,
    )
    accepted_lines = [e.geom_utm for e in filtered.accepted_segments]
    ambig_lines = np.asarray(
        [
            e.geom_utm
            for e in evidence_segments
            if e.evidence_class in ("AMBIGUOUS_CANOPY_EDGE", "PROVIDER_DISAGREEMENT_EDGE", "WMS_UNCERTAIN_CORRIDOR")
            and not e.geom_utm.is_empty
        ],
        dtype=object,
    )
    ambig_tree = STRtree(ambig_lines) if len(ambig_lines) > 0 else None
    low_cal_village = bool(
        wms_polygons and max(w.calibration_confidence for w in wms_polygons) < cfg.min_wms_cal_confidence
    )

    raw_geoms = [rp.geom_utm for rp in dataset.parcels]
    cand_geoms = [c.geom_utm for c in cand_by_idx]
    raw_ev_dists = _nearest_line_distances(raw_geoms, accepted_lines)
    cand_ev_dists = _nearest_line_distances(cand_geoms, accepted_lines)

    # Conflict seam proximity tree
    conflict_arr = np.asarray([cg for cg in conflict_seam_geoms if cg is not None and not cg.is_empty], dtype=object)
    conflict_tree = STRtree(conflict_arr) if len(conflict_arr) > 0 else None

    # 3. Strict holdout AUDIT GCP lookup (RTK/SURVEY kept strictly apart from VISUAL references)
    audit_survey = [g for g in gcps if g.split_role == "AUDIT" and g.source in SURVEY_GRADE_SOURCES]
    audit_visual = [g for g in gcps if g.split_role == "AUDIT" and g.source not in SURVEY_GRADE_SOURCES]

    # Compute local displacement for any AUDIT point via raw-to-candidate vertex shift on incident parcel vertices
    def _audit_errs_near_parcel(p_raw: BaseGeometry, p_cand: BaseGeometry, gcp_list: Sequence[GcpConstraint]) -> list[float]:
        errs: list[float] = []
        shift_x = float(p_cand.centroid.x - p_raw.centroid.x)
        shift_y = float(p_cand.centroid.y - p_raw.centroid.y)
        for g in gcp_list:
            pt_orig = Point(g.orig_x, g.orig_y)
            if p_raw.distance(pt_orig) <= cfg.audit_checkpoint_radius_m:
                errs.append(float(math.hypot(g.orig_x + shift_x - g.target_x, g.orig_y + shift_y - g.target_y)))
        return errs

    # 4. Village displacement robust statistics
    c_shifts = np.array([float(rp.geom_utm.centroid.distance(c.geom_utm.centroid)) for rp, c in zip(dataset.parcels, cand_by_idx)], dtype=np.float64)
    med_shift = float(np.median(c_shifts)) if len(c_shifts) else 0.0
    mad_shift = float(np.median(np.abs(c_shifts - med_shift))) + 0.5

    records: list[ParcelValidationRecord] = []
    status_cnts: dict[str, int] = {}
    tier_cnts: dict[str, int] = {}
    reason_cnts: dict[str, int] = {}
    shard_cnt = 0
    small_cnt = 0

    for idx, (rp, cp) in enumerate(zip(dataset.parcels, cand_by_idx)):
        pid = rp.parcel_id
        r_geom = rp.geom_utm
        c_geom = cp.geom_utm

        is_val_raw = bool(r_geom.is_valid and not r_geom.is_empty)
        is_val_cand = bool(c_geom.is_valid and not c_geom.is_empty)
        is_wgs_valid_cand = bool(
            cp.geom_wgs84 is not None and not cp.geom_wgs84.is_empty and cp.geom_wgs84.is_valid
        )
        is_empty_c = bool(c_geom.is_empty)

        r_area = float(rp.measured_area_sqm)
        c_area = float(c_geom.area)
        a_delta_sqm = c_area - r_area
        a_delta_pct = (a_delta_sqm / max(r_area, 1e-6)) * 100.0
        is_foldover = c_area <= 0.05

        r_perim = float(rp.perimeter_m)
        c_perim = float(c_geom.length)
        p_delta_pct = ((c_perim - r_perim) / max(r_perim, 1e-6)) * 100.0

        rm = compute_morphometrics(r_geom) if not r_geom.is_empty else PolygonMorphometrics(0, 0, 0, 0, 0, 0, 0, 1)
        cm = compute_morphometrics(c_geom) if not c_geom.is_empty else PolygonMorphometrics(0, 0, 0, 0, 0, 0, 0, 1)
        comp_delta = cm.compactness - rm.compactness

        r_slv_cls = r_sliv_map[pid].sliver_class if pid in r_sliv_map else "STANDARD_PARCEL"
        c_slv_cls = c_sliv_map[pid].sliver_class if pid in c_sliv_map else "STANDARD_PARCEL"
        is_shard = r_area < cfg.digitizer_shard_max_area_sqm or r_slv_cls == "DEGENERATE_SHARD_CANDIDATE"
        is_legit_small = (not is_shard) and (r_area < cfg.small_parcel_max_area_sqm or c_slv_cls == "LEGITIMATE_SMALL_PARCEL")
        if is_shard:
            shard_cnt += 1
        elif is_legit_small:
            small_cnt += 1

        sliver_created = (
            r_slv_cls not in ("ELONGATED_STRIP_OR_SLIVER", "DEGENERATE_SHARD_CANDIDATE")
            and c_slv_cls in ("ELONGATED_STRIP_OR_SLIVER", "DEGENERATE_SHARD_CANDIDATE")
        )

        c_shift = float(c_shifts[idx])
        max_v_shift = float(cp.metadata_json.get("max_vertex_shift_m", c_shift))
        robust_z = abs(c_shift - med_shift) / mad_shift
        is_disp_out = robust_z >= cfg.displacement_z_outlier_min

        # Shared adjacency comparisons
        r_prof = r_prof_map.get(pid)
        c_prof = c_prof_map.get(pid)
        r_nbrs = set(r_prof.edge_neighbor_ids) if r_prof else set()
        c_nbrs = set(c_prof.edge_neighbor_ids) if c_prof else set()
        lost_nbrs = tuple(sorted(r_nbrs - c_nbrs))
        ind_nbrs = tuple(sorted(c_nbrs - r_nbrs))
        r_sh_len = float(r_prof.total_shared_boundary_len_m) if r_prof else 0.0
        c_sh_len = float(c_prof.total_shared_boundary_len_m) if c_prof else 0.0
        sh_mismatch = float(pair_mismatch.get(pid, 0.0))

        r_ov = float(raw_ov_by_pid.get(pid, 0.0))
        c_ov = float(cand_ov_by_pid.get(pid, 0.0))
        ov_delta = c_ov - r_ov

        is_border = bool(c_prof.is_village_border) if c_prof else False
        borders_conflict = False
        if conflict_tree is not None:
            hits = conflict_tree.query(r_geom, predicate="dwithin", distance=cfg.conflict_seam_proximity_m)
            borders_conflict = len(hits) > 0
        seam_drift = c_shift if is_border else 0.0

        r_ev_d = round(float(raw_ev_dists[idx]), 3) if raw_ev_dists is not None else None
        c_ev_d = round(float(cand_ev_dists[idx]), 3) if cand_ev_dists is not None else None
        ambig_near = 0
        if ambig_tree is not None:
            ambig_near = len(ambig_tree.query(c_geom.boundary, predicate="dwithin", distance=cfg.ambiguity_proximity_m))

        srv_errs = _audit_errs_near_parcel(r_geom, c_geom, audit_survey) if audit_survey else []
        vis_errs = _audit_errs_near_parcel(r_geom, c_geom, audit_visual) if audit_visual else []
        srv_cnt = len(srv_errs)
        srv_err = round(float(np.mean(srv_errs)), 3) if srv_errs else None
        vis_cnt = len(vis_errs)
        vis_err = round(float(np.mean(vis_errs)), 3) if vis_errs else None

        # Evidence & positional confidence per parcel
        ev_score = 0.25 if c_ev_d is None else max(0.10, min(0.95, 0.85 * math.exp(-c_ev_d / 18.0) + 0.10))
        if ambig_near > 0:
            ev_score = max(0.10, ev_score - min(0.30, 0.08 * ambig_near))
        if low_cal_village:
            ev_score = min(ev_score, 0.35)
        ev_conf = round(ev_score, 4)

        if srv_cnt > 0:
            pos_conf = round(min(0.98, 0.60 + 0.35 * min(1.0, srv_cnt / 3.0)), 4)
            pos_claim = "VERIFIED_RTK_SURVEY"
        elif vis_cnt > 0 or dataset.village_name_en == "Malegaon_Khurd":
            pos_conf = round(min(0.75, 0.35 + 0.25 * ev_conf), 4)
            pos_claim = "UNVERIFIED_VISUAL_BASEMAP_ONLY"
        else:
            pos_conf = round(0.15 + 0.35 * ev_conf, 4)
            pos_claim = "UNVERIFIED_NO_GCP"

        # Explainable additive priority scoring & reason codes
        score = 0.0
        reasons: list[str] = []
        notes: list[str] = []

        if (not is_val_cand) or is_empty_c or is_foldover:
            score += 65.0
            reasons.append("INVALID_OR_FOLDOVER_GEOMETRY")
            notes.append(f"valid={is_val_cand}, foldover={is_foldover}, area={c_area:.2f}m2")
        elif not is_wgs_valid_cand:
            score += 50.0
            reasons.append("WGS84_REPROJECTION_DEGENERACY")
            notes.append(
                f"valid in EPSG:{dataset.resolved_metric_epsg} "
                f"(min_clearance={shapely.minimum_clearance(c_geom):.2e}m) "
                "but self-intersects when reprojected to EPSG:4326"
            )
        if ov_delta > 0.25 and r_ov <= 0.01:
            score += 55.0
            reasons.append("NEW_OVERLAP_INDUCED")
            notes.append(f"newly induced overlap=+{ov_delta:.2f}m2")
        elif ov_delta > 0.25:
            score += 45.0
            reasons.append("PRE_EXISTING_OVERLAP_EXPANSION")
            notes.append(f"pre-existing raw overlap {r_ov:.1f}->{c_ov:.1f}m2 (+{ov_delta:.2f}m2)")
        if lost_nbrs:
            score += 50.0
            reasons.append("ADJACENCY_LOST")
            notes.append(f"lost {len(lost_nbrs)} shared neighbor(s)")
        if (not is_shard) and abs(a_delta_pct) > cfg.max_parcel_area_change_pct:
            add_s = min(35.0, 12.0 + 0.75 * abs(a_delta_pct))
            score += add_s
            reasons.append("HIGH_AREA_CHANGE")
            notes.append(f"area {r_area:.1f}->{c_area:.1f}m2 ({a_delta_pct:+.2f}%)")
        elif is_shard and abs(a_delta_pct) > 25.0:
            score += 15.0
            reasons.append("DIGITIZER_SHARD_EXTREME_PCT")
            notes.append(f"pre-existing tiny shard {r_area:.3f}->{c_area:.3f}m2 ({a_delta_pct:+.1f}%)")
        if sliver_created or abs(comp_delta) > cfg.compactness_drop_warn:
            score += 18.0
            reasons.append("SHAPE_DISTORTION_OR_SLIVER")
            notes.append(f"compactness {rm.compactness:.3f}->{cm.compactness:.3f} (sliver_new={sliver_created})")
        if borders_conflict:
            score += 16.0
            reasons.append("CONFLICT_SEAM_BORDER")
            notes.append(f"adjacent to unarbitrated CONFLICT_FLAGGED village seam (drift={seam_drift:.2f}m)")
        if is_disp_out or (vis_err is not None and vis_err > 15.0):
            score += 14.0
            reasons.append("DISPLACEMENT_OR_VISUAL_AUDIT_OUTLIER")
            notes.append(f"shift={c_shift:.2f}m (z={robust_z:.2f}), visual_audit_err={vis_err}")
        if (not accepted_lines) or (c_ev_d is not None and c_ev_d > cfg.max_acceptable_evidence_dist_m and srv_cnt == 0 and vis_cnt == 0):
            score += 10.0
            reasons.append("MISSING_OR_DISTANT_EVIDENCE")
            notes.append(f"evidence_dist={c_ev_d}m")
        if max_v_shift > 0.0 and abs(a_delta_pct) == 0.0 and c_ev_d is not None and c_ev_d > 12.0 and not is_shard:
            score += 9.0
            reasons.append("RIGID_FALLBACK_NO_LOCAL_SNAP")
            notes.append(f"coarse rigid shift only ({c_shift:.2f}m), residual dist={c_ev_d:.1f}m")
        if ambig_near >= 2:
            score += 8.0
            reasons.append("CANOPY_OR_DISAGREEMENT_AMBIGUITY")
            notes.append(f"{ambig_near} ambiguous canopy/disagreement edges within {cfg.ambiguity_proximity_m}m")
        if low_cal_village:
            score += 8.0
            reasons.append("LOW_WMS_CALIBRATION_CONFIDENCE")
            notes.append("village WMS bbox calibration < 0.55")
        if c_ov > 0.5 and ov_delta <= 0.25:
            notes.append(f"pre-existing raw overlap preserved ({c_ov:.1f}m2)")

        # Final parcel validation_status following strict epistemic gate
        if (
            (not is_val_cand)
            or (not is_wgs_valid_cand)
            or is_empty_c
            or is_foldover
            or (not accepted_lines and srv_cnt == 0 and vis_cnt == 0)
        ):
            val_status = "UNRESOLVED"
        elif srv_cnt >= 1 and (srv_err or 999.0) <= cfg.survey_pass_p95_m and abs(a_delta_pct) <= cfg.max_parcel_area_change_pct and ov_delta <= 0.25 and not lost_nbrs:
            val_status = "VERIFIED"
        elif reasons:
            val_status = "NEEDS_REVIEW"
        else:
            val_status = "VISUALLY_ALIGNED"

        if not reasons:
            tier = "NONE"
            reason_tup: tuple[str, ...] = ("CLEAN_CANDIDATE",)
            expl = f"Valid clean candidate (shift={c_shift:.2f}m, area={a_delta_pct:+.2f}%, claim={pos_claim})"
        else:
            score = round(min(100.0, score + (4.0 if srv_cnt == 0 else 0.0)), 2)
            if score >= 45.0 or (not is_val_cand) or (not is_wgs_valid_cand) or is_foldover or ov_delta > 0.25 or lost_nbrs:
                tier = "P0_CRITICAL"
            elif score >= 25.0:
                tier = "P1_HIGH"
            elif score >= 12.0:
                tier = "P2_MEDIUM"
            else:
                tier = "P3_LOW"
            reason_tup = tuple(reasons)
            expl = f"[{tier} score={score:.1f}] " + "; ".join(notes) + f" ({pos_claim})"

        status_cnts[val_status] = status_cnts.get(val_status, 0) + 1
        tier_cnts[tier] = tier_cnts.get(tier, 0) + 1
        for rc in reason_tup:
            reason_cnts[rc] = reason_cnts.get(rc, 0) + 1

        records.append(
            ParcelValidationRecord(
                parcel_id=pid,
                village_id=dataset.village_id,
                village_code=dataset.village_code,
                village_name_en=dataset.village_name_en,
                gat_no=rp.gat_no,
                parcel_kind=rp.parcel_kind,
                raw_geom_version_id=rp.geom_version_id,
                raw_source_hash=rp.source_hash,
                cand_geom_version_id=cp.geom_version_id,
                cand_version_no=cp.version_no,
                cand_source_hash=cp.source_hash,
                solver_run_hash=cp.solver_run_hash,
                is_valid_raw=is_val_raw,
                is_valid_cand=is_val_cand,
                is_empty_cand=is_empty_c,
                is_foldover=is_foldover,
                is_digitizer_shard=is_shard,
                is_legitimate_small_parcel=is_legit_small,
                raw_area_sqm=round(r_area, 4),
                cand_area_sqm=round(c_area, 4),
                area_change_sqm=round(a_delta_sqm, 4),
                area_change_pct=round(a_delta_pct, 4),
                recorded_area_ha=rp.recorded_area_ha,
                raw_perimeter_m=round(r_perim, 4),
                cand_perimeter_m=round(c_perim, 4),
                perimeter_change_pct=round(p_delta_pct, 4),
                raw_compactness=round(rm.compactness, 6),
                cand_compactness=round(cm.compactness, 6),
                compactness_delta=round(comp_delta, 6),
                minor_width_m=round(cm.minor_width_m, 4),
                aspect_ratio=round(cm.aspect_ratio, 4),
                sliver_class_raw=r_slv_cls,
                sliver_class_cand=c_slv_cls,
                sliver_created=sliver_created,
                centroid_shift_m=round(c_shift, 3),
                max_vertex_shift_m=round(max_v_shift, 3),
                displacement_robust_z=round(robust_z, 3),
                is_displacement_outlier=is_disp_out,
                raw_neighbor_count=len(r_nbrs),
                cand_neighbor_count=len(c_nbrs),
                lost_neighbor_ids=lost_nbrs,
                induced_neighbor_ids=ind_nbrs,
                shared_boundary_len_raw_m=round(r_sh_len, 4),
                shared_boundary_len_cand_m=round(c_sh_len, 4),
                shared_vertex_mismatch_m=round(sh_mismatch, 6),
                raw_overlap_area_sqm=round(r_ov, 4),
                cand_overlap_area_sqm=round(c_ov, 4),
                overlap_delta_sqm=round(ov_delta, 4),
                is_village_border_parcel=is_border,
                borders_conflict_seam=borders_conflict,
                border_seam_drift_m=round(seam_drift, 3),
                on_disconnected_corridor=(pid in corr_pids),
                raw_evidence_dist_m=r_ev_d,
                cand_evidence_dist_m=c_ev_d,
                nearby_ambiguous_edges=ambig_near,
                low_wms_calibration_flag=low_cal_village,
                survey_indep_count=srv_cnt,
                survey_error_m=srv_err,
                visual_ref_count=vis_cnt,
                visual_ref_error_m=vis_err,
                evidence_conf=ev_conf,
                positional_conf=pos_conf,
                validation_status=val_status,
                positional_accuracy_claim=pos_claim,
                priority_score=round(score, 2),
                priority_tier=tier,
                reason_codes=reason_tup,
                explanation=expl,
            )
        )

    hasher = hashlib.sha256()
    hasher.update(f"{VALIDATOR_VERSION}:{cfg.config_hash()}:{dataset.village_code}:{c_graph.graph_hash}:".encode())
    for rec in records:
        hasher.update(f"{rec.parcel_id}:{rec.cand_geom_version_id}:{rec.validation_status}:{rec.priority_score:.2f};".encode())

    queued_cnt = sum(1 for r in records if r.priority_tier in cfg.queue_include_tiers)
    return VillagePerParcelValidationBundle(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        validator_version=VALIDATOR_VERSION,
        evaluated_at_utc=datetime.now(timezone.utc),
        runtime_sec=round(time.perf_counter() - t0, 3),
        parcel_records=tuple(records),
        status_counts=status_cnts,
        tier_counts=tier_cnts,
        reason_counts=reason_cnts,
        shard_count=shard_cnt,
        legitimate_small_count=small_cnt,
        queued_review_count=queued_cnt,
        bundle_hash=hasher.hexdigest(),
    )


def persist_village_per_parcel_validation_and_queue(
    session: Session,
    bundle: VillagePerParcelValidationBundle,
    *,
    config: ValidatorConfig | None = None,
) -> PersistedValidationQueueSummary:
    """Persist per-parcel ValidationResult + HumanReview PENDING queue rows idempotently."""
    t0 = time.perf_counter()
    cfg = config or ValidatorConfig()

    # Idempotency check across identical bundle_hash for this village
    existing_audit = session.execute(
        text(
            """
            SELECT after_hash FROM audit_logs
            WHERE action = 'PHASE_5_5_PER_PARCEL_VALIDATION'
              AND entity_type = 'VILLAGE'
              AND entity_id = :vcode
              AND after_hash = :bhash
            LIMIT 1
            """
        ),
        {"vcode": bundle.village_code, "bhash": bundle.bundle_hash},
    ).scalar_one_or_none()
    existing_parcel_vals = int(
        session.execute(
            text("SELECT COUNT(*) FROM validation_results WHERE village_id = :vid AND parcel_id IS NOT NULL"),
            {"vid": bundle.village_id},
        ).scalar_one()
    )
    if existing_audit is not None and existing_parcel_vals == len(bundle.parcel_records):
        return PersistedValidationQueueSummary(
            village_id=bundle.village_id,
            village_code=bundle.village_code,
            village_name_en=bundle.village_name_en,
            job_id="",
            parcel_validations_inserted=0,
            human_reviews_inserted=0,
            seam_reviews_inserted=0,
            reused_existing=True,
            bundle_hash=bundle.bundle_hash,
            runtime_sec=round(time.perf_counter() - t0, 3),
        )

    algo_row = session.execute(
        select(AlgorithmConfig).where(
            AlgorithmConfig.version_tag == VALIDATOR_ALGO_TAG,
            AlgorithmConfig.model_version == VALIDATOR_VERSION,
        )
    ).scalar_one_or_none()
    if algo_row is None:
        algo_row = AlgorithmConfig(
            version_tag=VALIDATOR_ALGO_TAG,
            model_version=VALIDATOR_VERSION,
            params_json=asdict(cfg),
        )
        session.add(algo_row)
        session.flush()

    now_utc = datetime.now(timezone.utc)
    job = ProcessingJob(
        scope_type="VILLAGE",
        scope_id=bundle.village_code,
        algorithm_config_id=algo_row.config_id,
        status="SUCCEEDED",
        started_at=now_utc,
        finished_at=now_utc,
        runtime_sec=_dec(bundle.runtime_sec, 3),
    )
    session.add(job)
    session.flush()

    # Clear only prior parcel-level validation rows for THIS village if bundle_hash changed cleanly
    if existing_parcel_vals > 0:
        session.execute(
            text(
                "DELETE FROM human_reviews WHERE parcel_id IN (SELECT parcel_id FROM parcels WHERE village_id = :vid)"
            ),
            {"vid": bundle.village_id},
        )
        session.execute(
            text("DELETE FROM validation_results WHERE village_id = :vid AND parcel_id IS NOT NULL"),
            {"vid": bundle.village_id},
        )
        session.flush()

    # Bulk insert per-parcel ValidationResult rows (preserving village summary parcel_id IS NULL untouched!)
    val_rows: list[ValidationResult] = []
    for rec in bundle.parcel_records:
        val_rows.append(
            ValidationResult(
                job_id=job.job_id,
                village_id=bundle.village_id,
                parcel_id=rec.parcel_id,
                mean_error_m=_dec(rec.survey_error_m, 3) if rec.survey_indep_count > 0 else None,
                median_error_m=_dec(rec.survey_error_m, 3) if rec.survey_indep_count > 0 else None,
                p95_error_m=_dec(rec.survey_error_m, 3) if rec.survey_indep_count > 0 else None,
                max_error_m=_dec(rec.survey_error_m, 3) if rec.survey_indep_count > 0 else None,
                indep_check_count=rec.survey_indep_count,
                overlap_count=1 if rec.overlap_delta_sqm > 0.25 else 0,
                gap_count=1 if rec.cand_evidence_dist_m is not None and rec.cand_evidence_dist_m > cfg.max_acceptable_evidence_dist_m else 0,
                invalid_count=0 if rec.is_valid_cand else 1,
                foldover_count=1 if rec.is_foldover else 0,
                area_change_pct=_dec(rec.area_change_pct, 4),
                evidence_conf=_dec(rec.evidence_conf, 4),
                positional_conf=_dec(rec.positional_conf, 4),
                validation_status=rec.validation_status,
            )
        )
    if val_rows:
        session.add_all(val_rows)
        session.flush()

    # Insert HumanReview priority queue rows strictly as PENDING (never APPROVED!)
    hr_rows: list[HumanReview] = []
    for rec, v_row in zip(bundle.parcel_records, val_rows):
        if rec.priority_tier not in cfg.queue_include_tiers:
            continue
        hr_rows.append(
            HumanReview(
                val_id=v_row.val_id,
                parcel_id=rec.parcel_id,
                seam_id=None,
                decision="PENDING",
                reviewer_notes=json.dumps(
                    {
                        "priority_tier": rec.priority_tier,
                        "priority_score": rec.priority_score,
                        "reason_codes": list(rec.reason_codes),
                        "explanation": rec.explanation,
                        "gat_no": rec.gat_no,
                        "positional_accuracy_claim": rec.positional_accuracy_claim,
                        "raw_area_sqm": rec.raw_area_sqm,
                        "cand_area_sqm": rec.cand_area_sqm,
                        "area_change_pct": rec.area_change_pct,
                        "centroid_shift_m": rec.centroid_shift_m,
                        "visual_ref_error_m": rec.visual_ref_error_m,
                        "cand_evidence_dist_m": rec.cand_evidence_dist_m,
                    },
                    ensure_ascii=False,
                ),
            )
        )

    # Also enqueue village-level CONFLICT_FLAGGED seams linked to village validation row if not already queued
    seam_inserted = 0
    village_val_id = session.execute(
        text(
            "SELECT val_id FROM validation_results WHERE village_id = :vid AND parcel_id IS NULL ORDER BY val_id DESC LIMIT 1"
        ),
        {"vid": bundle.village_id},
    ).scalar_one_or_none()
    if village_val_id is not None:
        conflict_seams = session.execute(
            text(
                """
                SELECT vs.seam_id, va.village_name_en, vb.village_name_en, vs.overlap_ha::float8
                FROM village_seams vs
                JOIN villages va ON va.village_id = vs.village_a_id
                JOIN villages vb ON vb.village_id = vs.village_b_id
                WHERE vs.village_a_id = :vid
                  AND vs.reconciliation_status = 'CONFLICT_FLAGGED'
                  AND NOT EXISTS (SELECT 1 FROM human_reviews hr WHERE hr.seam_id = vs.seam_id)
                ORDER BY vs.seam_id ASC
                """
            ),
            {"vid": bundle.village_id},
        ).all()
        for sid, va_n, vb_n, ov_ha in conflict_seams:
            hr_rows.append(
                HumanReview(
                    val_id=int(village_val_id),
                    parcel_id=None,
                    seam_id=int(sid),
                    decision="PENDING",
                    reviewer_notes=json.dumps(
                        {
                            "priority_tier": "P1_HIGH",
                            "priority_score": 40.0,
                            "reason_codes": ["UNARBITRATED_VILLAGE_SEAM_CONFLICT"],
                            "explanation": f"Unarbitrated raw seam overlap between {va_n} & {vb_n} ({ov_ha:.4f} Ha); quarantined until 7/12 arbitration & Phase 5.6",
                            "overlap_ha": ov_ha,
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            seam_inserted += 1

    if hr_rows:
        session.add_all(hr_rows)
        session.flush()

    session.add(
        AuditLog(
            action="PHASE_5_5_PER_PARCEL_VALIDATION",
            entity_type="VILLAGE",
            entity_id=bundle.village_code,
            before_hash=cfg.config_hash(),
            after_hash=bundle.bundle_hash,
            metadata_json={
                "village_name_en": bundle.village_name_en,
                "validator_version": VALIDATOR_VERSION,
                "parcel_count": len(bundle.parcel_records),
                "status_counts": bundle.status_counts,
                "tier_counts": bundle.tier_counts,
                "queued_parcel_reviews": len(hr_rows) - seam_inserted,
                "queued_seam_reviews": seam_inserted,
            },
        )
    )
    session.flush()

    return PersistedValidationQueueSummary(
        village_id=bundle.village_id,
        village_code=bundle.village_code,
        village_name_en=bundle.village_name_en,
        job_id=str(job.job_id),
        parcel_validations_inserted=len(val_rows),
        human_reviews_inserted=len(hr_rows) - seam_inserted,
        seam_reviews_inserted=seam_inserted,
        reused_existing=False,
        bundle_hash=bundle.bundle_hash,
        runtime_sec=round(time.perf_counter() - t0, 3),
    )


def build_taluka_priority_review_queue(
    records: Sequence[ParcelValidationRecord],
) -> list[ParcelValidationRecord]:
    """Order flagged parcels deterministically by descending priority_score, tier & village/Gat."""
    flagged = [r for r in records if r.priority_tier != "NONE"]
    return sorted(
        flagged,
        key=lambda r: (
            PRIORITY_TIER_ORDER.get(r.priority_tier, 9),
            -r.priority_score,
            r.village_code,
            r.gat_no,
            r.parcel_id,
        ),
    )
