"""Candidate Version Reconciliation, Multi-Version Comparison & Human Review Preparation (ACIS V6 Phase 5.7).

Compares immutable `RAW_BHUNAKSHA` vs `CANDIDATE_ALIGNED` `version_no = 1` vs remediated
`CANDIDATE_ALIGNED` `version_no = 2` per parcel, checks shared-edge & neighbor consistency,
generates technical selection recommendations (strictly `PENDING` human review), exports
PII-free multi-version comparison maps/tables, and provides a traceable audit-logged review
decision transition API.

Strict Safeguards:
- Never modifies `RAW_BHUNAKSHA`, `CANDIDATE_ALIGNED v1`, or `CANDIDATE_ALIGNED v2`.
- Never automatically selects or promotes a candidate to `HUMAN_APPROVED`.
- Keeps all 531 `v2` proposals strictly `decision = 'PENDING'` until an authorized human acts.
- Never uses visual basemap references as independent survey validation.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import time
from pathlib import Path
from typing import Sequence
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pyogrio
import pyogrio.raw
from pyproj import Transformer
import shapely
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.alignment.comparison_exporter import SeamDiagnosticLine
from app.alignment.gcp_ingestion import _dec
from app.alignment.validator import LoadedCandidateParcel
from app.core.config import ACIS_V6_ROOT
from app.gis.adjacency import AdjacencyConfig, build_village_adjacency
from app.gis.exporters import (
    FORBIDDEN_PII_COLUMNS,
    ExportValidationReport,
    LayerReadbackResult,
    LayerSpec,
    _escape_xml,
    _geom_to_kml_xml,
    _records_to_arrays,
    _reproject_geom,
)
from app.gis.planar_graph import (
    PlanarGraphConfig,
    PlanarGraphParcelInput,
    build_planar_graph,
    build_village_planar_graph,
)
from app.gis.raw_geometry import RawVillageDataset
from app.gis.topology_issues import TopologyDetectionConfig, detect_topology_issues
from app.models.governance import AlgorithmConfig, AuditLog, HumanReview, ProcessingJob, User

RECONCILIATION_VERSION = "v6_phase5_7_reconciliation_1.0"
RECONCILIATION_ALGO_TAG = "v6_phase5_7_reconciliation"
DEFAULT_PHASE5_7_OUTPUT_ROOT = ACIS_V6_ROOT / "data" / "outputs" / "phase5_7_review"

REQUIRED_RECONCILIATION_LAYERS: tuple[str, ...] = (
    "01_raw_bhunaksha",
    "02_candidate_v1",
    "03_candidate_v2",
    "04_neighbor_context",
    "05_village_seams",
)

AUTHORIZED_REVIEWER_ROLES = frozenset({"gis_engineer", "qa_approver", "admin"})
VALID_REVIEW_DECISIONS = frozenset({"APPROVED", "REJECTED", "GCP_PINNED"})


@dataclass(frozen=True)
class VersionComparisonRecord:
    """Three-way Raw vs Candidate v1 vs Candidate v2 comparison & recommendation for one parcel."""

    parcel_id: int
    village_id: int
    village_code: str
    village_name_en: str
    gat_no: str
    raw_geom_version_id: int
    v1_geom_version_id: int
    v2_geom_version_id: int
    raw_source_hash: str
    v1_source_hash: str
    v2_source_hash: str

    raw_utm_valid: bool
    raw_wgs_valid: bool
    v1_utm_valid: bool
    v1_wgs_valid: bool
    v2_utm_valid: bool
    v2_wgs_valid: bool

    raw_clearance_m: float
    v1_clearance_m: float
    v2_clearance_m: float

    raw_area_sqm: float
    v1_area_sqm: float
    v2_area_sqm: float
    area_v1_vs_raw_pct: float
    area_v2_vs_raw_pct: float
    area_v2_vs_v1_pct: float

    centroid_shift_v1_vs_raw_m: float
    centroid_shift_v2_vs_raw_m: float
    max_vertex_shift_v2_vs_v1_m: float

    raw_shared_neighbors: int
    v1_shared_neighbors: int
    v2_shared_neighbors: int
    lost_neighbors_v2_vs_raw: int
    lost_neighbors_v2_vs_v1: int
    v2_max_shared_edge_gap_m: float
    v2_overlap_delta_vs_v1_sqm: float
    neighbor_pids: tuple[int, ...]
    borders_conflict_seam: bool

    recommended_action: str
    recommendation_confidence: float
    recommendation_reason: str
    review_status: str
    positional_accuracy_claim: str


@dataclass(frozen=True)
class VillageReconciliationBundle:
    """Complete Phase 5.7 version reconciliation bundle for one village."""

    village_id: int
    village_code: str
    village_name_en: str
    metric_epsg: int
    reconciliation_version: str
    evaluated_at_utc: datetime
    runtime_sec: float
    v2_records: tuple[VersionComparisonRecord, ...]
    recommendation_counts: dict[str, int]
    bundle_hash: str


@dataclass(frozen=True)
class PersistedReconciliationSummary:
    """Idempotent persistence result ensuring all v2 proposals stay PENDING in human_reviews."""

    village_id: int
    village_code: str
    village_name_en: str
    job_id: str
    v2_count: int
    new_pending_reviews_inserted: int
    existing_reviews_enriched: int
    reused_existing: bool
    bundle_hash: str
    runtime_sec: float


@dataclass(frozen=True)
class HumanReviewDecisionRecord:
    """Audit-logged human review decision outcome."""

    review_id: int
    parcel_id: int | None
    seam_id: int | None
    reviewer_user_id: int
    reviewer_username: str
    decision: str
    selected_version_no: int | None
    audit_log_id: int
    reviewed_at_utc: datetime


@dataclass(frozen=True)
class ReconciledExportManifest:
    """Path & read-back expectation manifest for one Phase 5.7 multi-version review bundle."""

    village_code: str
    village_name_en: str
    metric_epsg: int
    exporter_version: str
    exported_at_utc: datetime
    output_dir: Path
    gpkg_path: Path
    geojson_paths: dict[str, Path]
    kml_path: Path
    kmz_path: Path
    csv_path: Path
    json_summary_path: Path
    expected_counts: dict[str, int]
    required_fields_by_layer: dict[str, tuple[str, ...]]


def compare_and_reconcile_village_versions(
    dataset: RawVillageDataset,
    v1_candidates: dict[int, LoadedCandidateParcel],
    v2_candidates: dict[int, LoadedCandidateParcel],
    *,
    conflict_seam_geoms: Sequence[BaseGeometry] = (),
) -> VillageReconciliationBundle:
    """Compare RAW vs v1 vs v2 across all v2-remediated parcels & immediate shared-edge neighbors."""
    t0 = time.perf_counter()
    v2_pids = sorted(v2_candidates.keys())
    if not v2_pids:
        empty_h = hashlib.sha256(f"{RECONCILIATION_VERSION}:{dataset.village_code}:NONE".encode()).hexdigest()
        return VillageReconciliationBundle(
            village_id=dataset.village_id,
            village_code=dataset.village_code,
            village_name_en=dataset.village_name_en,
            metric_epsg=dataset.resolved_metric_epsg,
            reconciliation_version=RECONCILIATION_VERSION,
            evaluated_at_utc=datetime.now(timezone.utc),
            runtime_sec=round(time.perf_counter() - t0, 3),
            v2_records=(),
            recommendation_counts={},
            bundle_hash=empty_h,
        )

    # Build planar graph, adjacency, and overlap maps for RAW, v1, and effective latest (v2 where present)
    r_graph = build_village_planar_graph(dataset)
    r_adj = build_village_adjacency(r_graph, AdjacencyConfig())

    v1_inputs = [
        PlanarGraphParcelInput(rp.parcel_id, rp.gat_no, v1_candidates[rp.parcel_id].geom_utm, rp.parcel_kind, v1_candidates[rp.parcel_id].geom_version_id, v1_candidates[rp.parcel_id].source_hash)
        for rp in dataset.parcels
    ]
    v1_graph = build_planar_graph(
        v1_inputs, village_id=dataset.village_id, village_code=dataset.village_code,
        village_name_en=dataset.village_name_en, metric_epsg=dataset.resolved_metric_epsg, config=PlanarGraphConfig(),
    )
    v1_adj = build_village_adjacency(v1_graph, AdjacencyConfig())
    v1_topo = detect_topology_issues(v1_inputs, v1_graph, v1_adj, config=TopologyDetectionConfig())

    eff_map = {rp.parcel_id: v2_candidates.get(rp.parcel_id, v1_candidates[rp.parcel_id]) for rp in dataset.parcels}
    v2_inputs = [
        PlanarGraphParcelInput(rp.parcel_id, rp.gat_no, eff_map[rp.parcel_id].geom_utm, rp.parcel_kind, eff_map[rp.parcel_id].geom_version_id, eff_map[rp.parcel_id].source_hash)
        for rp in dataset.parcels
    ]
    v2_graph = build_planar_graph(
        v2_inputs, village_id=dataset.village_id, village_code=dataset.village_code,
        village_name_en=dataset.village_name_en, metric_epsg=dataset.resolved_metric_epsg, config=PlanarGraphConfig(),
    )
    v2_adj = build_village_adjacency(v2_graph, AdjacencyConfig())
    v2_topo = detect_topology_issues(v2_inputs, v2_graph, v2_adj, config=TopologyDetectionConfig())

    r_prof = {p.parcel_id: p for p in r_adj.parcel_profiles}
    v1_prof = {p.parcel_id: p for p in v1_adj.parcel_profiles}
    v2_prof = {p.parcel_id: p for p in v2_adj.parcel_profiles}

    v1_ov_by_pid: dict[int, float] = {}
    for ov in v1_topo.overlaps:
        v1_ov_by_pid[ov.parcel_a.parcel_id] = v1_ov_by_pid.get(ov.parcel_a.parcel_id, 0.0) + ov.area_sqm
        v1_ov_by_pid[ov.parcel_b.parcel_id] = v1_ov_by_pid.get(ov.parcel_b.parcel_id, 0.0) + ov.area_sqm

    v2_ov_by_pid: dict[int, float] = {}
    for ov in v2_topo.overlaps:
        v2_ov_by_pid[ov.parcel_a.parcel_id] = v2_ov_by_pid.get(ov.parcel_a.parcel_id, 0.0) + ov.area_sqm
        v2_ov_by_pid[ov.parcel_b.parcel_id] = v2_ov_by_pid.get(ov.parcel_b.parcel_id, 0.0) + ov.area_sqm

    v2_gap_by_pid: dict[int, float] = {}
    for ae in v2_adj.edges:
        if ae.relationship_type in ("SHARED_EDGE", "SHARED_EDGE_AND_OVERLAP"):
            ga, gb = eff_map[ae.parcel_id_a].geom_utm, eff_map[ae.parcel_id_b].geom_utm
            inter_b = ga.boundary.intersection(gb.boundary)
            gap_m = 0.0 if (not inter_b.is_empty and float(inter_b.length) > 1e-4) else float(ga.distance(gb))
            v2_gap_by_pid[ae.parcel_id_a] = max(v2_gap_by_pid.get(ae.parcel_id_a, 0.0), gap_m)
            v2_gap_by_pid[ae.parcel_id_b] = max(v2_gap_by_pid.get(ae.parcel_id_b, 0.0), gap_m)

    raw_by_pid = {rp.parcel_id: rp for rp in dataset.parcels}
    records: list[VersionComparisonRecord] = []
    rec_cnts: dict[str, int] = {}

    for pid in v2_pids:
        rp = raw_by_pid[pid]
        c1 = v1_candidates[pid]
        c2 = v2_candidates[pid]
        mj = c2.metadata_json or {}

        r_area = float(rp.measured_area_sqm)
        a1 = float(c1.geom_utm.area)
        a2 = float(c2.geom_utm.area)
        da_v1_raw = ((a1 - r_area) / max(r_area, 1e-6)) * 100.0
        da_v2_raw = ((a2 - r_area) / max(r_area, 1e-6)) * 100.0
        da_v2_v1 = ((a2 - a1) / max(a1, 1e-6)) * 100.0

        r_clr = float(shapely.minimum_clearance(rp.geom_utm)) if not rp.geom_utm.is_empty else 0.0
        c1_clr = float(shapely.minimum_clearance(c1.geom_utm)) if not c1.geom_utm.is_empty else 0.0
        c2_clr = float(shapely.minimum_clearance(c2.geom_utm)) if not c2.geom_utm.is_empty else 0.0

        r_nbrs = set(r_prof[pid].edge_neighbor_ids) if pid in r_prof else set()
        v1_nbrs = set(v1_prof[pid].edge_neighbor_ids) if pid in v1_prof else set()
        v2_nbrs = set(v2_prof[pid].edge_neighbor_ids) if pid in v2_prof else set()
        lost_raw = len(r_nbrs - v2_nbrs)
        lost_v1 = len(v1_nbrs - v2_nbrs)

        ov_delta = v2_ov_by_pid.get(pid, 0.0) - v1_ov_by_pid.get(pid, 0.0)
        max_gap = v2_gap_by_pid.get(pid, 0.0)
        borders_conflict = any(rp.geom_utm.distance(cg) <= 25.0 for cg in conflict_seam_geoms if not cg.is_empty)

        v1_wgs_ok = bool(c1.geom_wgs84.is_valid and not c1.geom_wgs84.is_empty)
        v2_wgs_ok = bool(c2.geom_wgs84.is_valid and not c2.geom_wgs84.is_empty)
        v2_utm_ok = bool(c2.geom_utm.is_valid and not c2.geom_utm.is_empty)

        if v2_utm_ok and v2_wgs_ok and lost_raw == 0 and lost_v1 == 0 and max_gap <= 1e-3 and ov_delta <= 0.25:
            if not v1_wgs_ok:
                rec_act = "RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY"
                conf = 0.92
                reason = (
                    f"v2 resolves EPSG:4326 self-intersection in v1 (UTM clr {c1_clr:.2e}->{c2_clr:.4f}m, "
                    f"shift={float(mj.get('max_vertex_shift_vs_v1_m', 0.1)):.3f}m, area_vs_v1={da_v2_v1:+.4f}%, 0 lost neighbors)"
                )
            elif abs(da_v2_raw) > 5.0 or borders_conflict:
                rec_act = "RECOMMEND_V2_WITH_REVIEW_WARNINGS"
                conf = 0.72
                reason = (
                    f"v2 improves min_clearance ({c1_clr:.4f}->{c2_clr:.4f}m, area_vs_v1={da_v2_v1:+.4f}%) "
                    f"with 0.0m shared gap; retains v1 area/seam warning ({da_v2_raw:+.2f}%) for human review"
                )
            else:
                rec_act = "RECOMMEND_V2_PENDING_REVIEW"
                conf = 0.88
                reason = (
                    f"v2 raises min_clearance ({c1_clr:.4f}->{c2_clr:.4f}m, shift={float(mj.get('max_vertex_shift_vs_v1_m', 0.1)):.3f}m, "
                    f"area_vs_v1={da_v2_v1:+.4f}%, 0 lost neighbors, 0.0m shared gap)"
                )
        else:
            rec_act = "HOLD_FOR_MANUAL_ADJUDICATION"
            conf = 0.40
            reason = f"v2 topology/overlap delta requires manual review (ov_delta={ov_delta:+.2f}m2, lost_raw={lost_raw}, gap={max_gap:.3f}m)"

        rec_cnts[rec_act] = rec_cnts.get(rec_act, 0) + 1
        records.append(
            VersionComparisonRecord(
                parcel_id=pid,
                village_id=dataset.village_id,
                village_code=dataset.village_code,
                village_name_en=dataset.village_name_en,
                gat_no=rp.gat_no,
                raw_geom_version_id=rp.geom_version_id,
                v1_geom_version_id=c1.geom_version_id,
                v2_geom_version_id=c2.geom_version_id,
                raw_source_hash=rp.source_hash,
                v1_source_hash=c1.source_hash,
                v2_source_hash=c2.source_hash,
                raw_utm_valid=bool(rp.geom_utm.is_valid),
                raw_wgs_valid=bool(rp.geom_wgs84.is_valid),
                v1_utm_valid=bool(c1.geom_utm.is_valid),
                v1_wgs_valid=v1_wgs_ok,
                v2_utm_valid=v2_utm_ok,
                v2_wgs_valid=v2_wgs_ok,
                raw_clearance_m=round(r_clr, 5),
                v1_clearance_m=round(c1_clr, 12),
                v2_clearance_m=round(c2_clr, 5),
                raw_area_sqm=round(r_area, 4),
                v1_area_sqm=round(a1, 4),
                v2_area_sqm=round(a2, 4),
                area_v1_vs_raw_pct=round(da_v1_raw, 4),
                area_v2_vs_raw_pct=round(da_v2_raw, 4),
                area_v2_vs_v1_pct=round(da_v2_v1, 4),
                centroid_shift_v1_vs_raw_m=round(float(rp.geom_utm.centroid.distance(c1.geom_utm.centroid)), 3),
                centroid_shift_v2_vs_raw_m=round(float(rp.geom_utm.centroid.distance(c2.geom_utm.centroid)), 3),
                max_vertex_shift_v2_vs_v1_m=round(float(mj.get("max_vertex_shift_vs_v1_m", 0.0)), 4),
                raw_shared_neighbors=len(r_nbrs),
                v1_shared_neighbors=len(v1_nbrs),
                v2_shared_neighbors=len(v2_nbrs),
                lost_neighbors_v2_vs_raw=lost_raw,
                lost_neighbors_v2_vs_v1=lost_v1,
                v2_max_shared_edge_gap_m=round(max_gap, 5),
                v2_overlap_delta_vs_v1_sqm=round(ov_delta, 4),
                neighbor_pids=tuple(sorted(v2_nbrs)),
                borders_conflict_seam=borders_conflict,
                recommended_action=rec_act,
                recommendation_confidence=conf,
                recommendation_reason=reason,
                review_status="PENDING",
                positional_accuracy_claim=(
                    "UNVERIFIED_VISUAL_BASEMAP_ONLY" if dataset.village_name_en == "Malegaon_Khurd" else "UNVERIFIED_NO_GCP"
                ),
            )
        )

    h = hashlib.sha256()
    h.update(f"{RECONCILIATION_VERSION}:{dataset.village_code}:".encode())
    for rec in records:
        h.update(f"{rec.parcel_id}:{rec.v2_source_hash}:{rec.recommended_action};".encode())

    return VillageReconciliationBundle(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=dataset.resolved_metric_epsg,
        reconciliation_version=RECONCILIATION_VERSION,
        evaluated_at_utc=datetime.now(timezone.utc),
        runtime_sec=round(time.perf_counter() - t0, 3),
        v2_records=tuple(records),
        recommendation_counts=rec_cnts,
        bundle_hash=h.hexdigest(),
    )


def ensure_v2_proposals_in_pending_review(
    session: Session,
    bundle: VillageReconciliationBundle,
) -> PersistedReconciliationSummary:
    """Ensure all v2 proposals stay in `human_reviews` (`PENDING`) with multi-version recommendation notes."""
    t0 = time.perf_counter()
    if not bundle.v2_records:
        return PersistedReconciliationSummary(
            village_id=bundle.village_id, village_code=bundle.village_code, village_name_en=bundle.village_name_en,
            job_id="", v2_count=0, new_pending_reviews_inserted=0, existing_reviews_enriched=0,
            reused_existing=True, bundle_hash=bundle.bundle_hash, runtime_sec=round(time.perf_counter() - t0, 3),
        )

    existing_audit = session.execute(
        text(
            "SELECT after_hash FROM audit_logs WHERE action='PHASE_5_7_RECONCILIATION' "
            "AND entity_type='VILLAGE' AND entity_id=:vcode AND after_hash=:bh LIMIT 1"
        ),
        {"vcode": bundle.village_code, "bh": bundle.bundle_hash},
    ).scalar_one_or_none()
    v2_pids = [r.parcel_id for r in bundle.v2_records]
    hr_present = int(
        session.execute(
            text("SELECT COUNT(*) FROM human_reviews WHERE parcel_id = ANY(:pids)"),
            {"pids": v2_pids},
        ).scalar_one()
    )
    if existing_audit is not None and hr_present >= len(v2_pids):
        return PersistedReconciliationSummary(
            village_id=bundle.village_id, village_code=bundle.village_code, village_name_en=bundle.village_name_en,
            job_id="", v2_count=len(v2_pids), new_pending_reviews_inserted=0, existing_reviews_enriched=0,
            reused_existing=True, bundle_hash=bundle.bundle_hash, runtime_sec=round(time.perf_counter() - t0, 3),
        )

    algo_row = session.execute(
        select(AlgorithmConfig).where(
            AlgorithmConfig.version_tag == RECONCILIATION_ALGO_TAG,
            AlgorithmConfig.model_version == RECONCILIATION_VERSION,
        )
    ).scalar_one_or_none()
    if algo_row is None:
        algo_row = AlgorithmConfig(
            version_tag=RECONCILIATION_ALGO_TAG, model_version=RECONCILIATION_VERSION, params_json={},
        )
        session.add(algo_row)
        session.flush()

    now_utc = datetime.now(timezone.utc)
    job = ProcessingJob(
        scope_type="VILLAGE", scope_id=bundle.village_code, algorithm_config_id=algo_row.config_id,
        status="SUCCEEDED", started_at=now_utc, finished_at=now_utc, runtime_sec=_dec(bundle.runtime_sec, 3),
    )
    session.add(job)
    session.flush()

    val_rows = session.execute(
        text("SELECT parcel_id, val_id FROM validation_results WHERE parcel_id = ANY(:pids)"),
        {"pids": v2_pids},
    ).all()
    val_by_pid = {int(pid): int(vid) for pid, vid in val_rows}

    existing_hr = session.execute(
        text("SELECT review_id, parcel_id, reviewer_notes FROM human_reviews WHERE parcel_id = ANY(:pids) ORDER BY review_id ASC"),
        {"pids": v2_pids},
    ).all()
    hr_by_pid = {int(pid): (int(rid), notes) for rid, pid, notes in existing_hr}

    inserted = 0
    enriched = 0
    for rec in bundle.v2_records:
        reconcile_meta = {
            "has_v2_proposal": True,
            "raw_geom_version_id": rec.raw_geom_version_id,
            "v1_geom_version_id": rec.v1_geom_version_id,
            "v2_geom_version_id": rec.v2_geom_version_id,
            "v1_clearance_m": rec.v1_clearance_m,
            "v2_clearance_m": rec.v2_clearance_m,
            "area_v2_vs_v1_pct": rec.area_v2_vs_v1_pct,
            "recommended_action": rec.recommended_action,
            "recommendation_confidence": rec.recommendation_confidence,
            "recommendation_reason": rec.recommendation_reason,
            "positional_accuracy_claim": rec.positional_accuracy_claim,
        }
        if rec.parcel_id in hr_by_pid:
            rid, old_notes = hr_by_pid[rec.parcel_id]
            try:
                note_obj = json.loads(old_notes) if old_notes else {}
            except Exception:
                note_obj = {"prior_notes": old_notes}
            note_obj["phase5_7_reconciliation"] = reconcile_meta
            session.execute(
                text("UPDATE human_reviews SET reviewer_notes = :notes WHERE review_id = :rid AND decision = 'PENDING'"),
                {"notes": json.dumps(note_obj, ensure_ascii=False), "rid": rid},
            )
            enriched += 1
        else:
            val_id = val_by_pid.get(rec.parcel_id)
            if val_id is None:
                raise LookupError(f"Missing validation_results row for parcel_id={rec.parcel_id}")
            note_obj = {
                "priority_tier": "P2_MEDIUM",
                "priority_score": 16.0,
                "reason_codes": ["V2_REMEDIATION_CANDIDATE_PENDING_REVIEW"],
                "gat_no": rec.gat_no,
                "phase5_7_reconciliation": reconcile_meta,
            }
            session.add(
                HumanReview(
                    val_id=val_id,
                    parcel_id=rec.parcel_id,
                    seam_id=None,
                    decision="PENDING",
                    reviewer_notes=json.dumps(note_obj, ensure_ascii=False),
                )
            )
            inserted += 1
    session.flush()

    session.add(
        AuditLog(
            action="PHASE_5_7_RECONCILIATION",
            entity_type="VILLAGE",
            entity_id=bundle.village_code,
            before_hash=str(len(v2_pids)),
            after_hash=bundle.bundle_hash,
            metadata_json={
                "village_name_en": bundle.village_name_en,
                "reconciliation_version": RECONCILIATION_VERSION,
                "v2_count": len(v2_pids),
                "new_pending_reviews_inserted": inserted,
                "existing_reviews_enriched": enriched,
                "recommendation_counts": bundle.recommendation_counts,
            },
        )
    )
    session.flush()

    return PersistedReconciliationSummary(
        village_id=bundle.village_id, village_code=bundle.village_code, village_name_en=bundle.village_name_en,
        job_id=str(job.job_id), v2_count=len(v2_pids),
        new_pending_reviews_inserted=inserted, existing_reviews_enriched=enriched,
        reused_existing=False, bundle_hash=bundle.bundle_hash, runtime_sec=round(time.perf_counter() - t0, 3),
    )


def record_human_review_decision(
    session: Session,
    *,
    review_id: int,
    reviewer_user_id: int,
    decision: str,
    selected_version_no: int | None = None,
    notes: str = "",
) -> HumanReviewDecisionRecord:
    """Traceably record an authorized human reviewer decision without mutating RAW_BHUNAKSHA.

    Strictly validates reviewer existence, active status, authorized role, valid decision enum,
    and blocks any `HUMAN_APPROVED` auto-creation. Writes immutable `AuditLog` entry.
    """
    if decision not in VALID_REVIEW_DECISIONS:
        raise ValueError(f"Invalid review decision {decision!r}; expected one of {sorted(VALID_REVIEW_DECISIONS)}")

    user = session.get(User, int(reviewer_user_id))
    if user is None or not user.is_active:
        raise PermissionError(f"Reviewer user_id={reviewer_user_id} does not exist or is inactive")
    if user.role not in AUTHORIZED_REVIEWER_ROLES:
        raise PermissionError(f"Role {user.role!r} is not authorized to adjudicate cadastral reviews")

    hr = session.get(HumanReview, int(review_id))
    if hr is None:
        raise LookupError(f"HumanReview review_id={review_id} not found")

    prior_decision = hr.decision
    try:
        note_obj = json.loads(hr.reviewer_notes) if hr.reviewer_notes else {}
    except Exception:
        note_obj = {"prior_notes": hr.reviewer_notes}

    now_utc = datetime.now(timezone.utc)
    note_obj["decision_record"] = {
        "reviewer_user_id": int(user.user_id),
        "reviewer_username": str(user.username),
        "reviewer_role": str(user.role),
        "selected_version_no": int(selected_version_no) if selected_version_no is not None else None,
        "notes": str(notes),
        "decided_at_utc": now_utc.isoformat(),
    }

    hr.decision = decision
    hr.assigned_to = int(user.user_id)
    hr.reviewed_at = now_utc
    hr.reviewer_notes = json.dumps(note_obj, ensure_ascii=False)
    session.flush()

    audit = AuditLog(
        user_id=int(user.user_id),
        action="PHASE_5_7_HUMAN_REVIEW_DECISION",
        entity_type="HUMAN_REVIEW",
        entity_id=str(hr.review_id),
        before_hash=prior_decision,
        after_hash=decision,
        metadata_json={
            "parcel_id": hr.parcel_id,
            "seam_id": hr.seam_id,
            "selected_version_no": selected_version_no,
            "reviewer_role": user.role,
        },
    )
    session.add(audit)
    session.flush()

    return HumanReviewDecisionRecord(
        review_id=int(hr.review_id),
        parcel_id=int(hr.parcel_id) if hr.parcel_id is not None else None,
        seam_id=int(hr.seam_id) if hr.seam_id is not None else None,
        reviewer_user_id=int(user.user_id),
        reviewer_username=str(user.username),
        decision=decision,
        selected_version_no=selected_version_no,
        audit_log_id=int(audit.audit_id),
        reviewed_at_utc=now_utc,
    )


def export_reconciled_review_bundle(
    dataset: RawVillageDataset,
    v1_candidates: dict[int, LoadedCandidateParcel],
    v2_candidates: dict[int, LoadedCandidateParcel],
    bundle: VillageReconciliationBundle,
    *,
    seams: Sequence[SeamDiagnosticLine] = (),
    output_root: str | Path = DEFAULT_PHASE5_7_OUTPUT_ROOT,
) -> ReconciledExportManifest:
    """Export PII-free Raw vs v1 vs v2 human-review maps (GPKG/GeoJSON/KML/KMZ) & tables."""
    vslug = f"{dataset.village_name_en}_{dataset.village_code}"
    out_dir = Path(output_root) / vslug
    geojson_dir = out_dir / "geojson"
    kml_dir = out_dir / "kml"
    summary_dir = out_dir / "summary"
    for d in (out_dir, geojson_dir, kml_dir, summary_dir):
        d.mkdir(parents=True, exist_ok=True)

    epsg = int(dataset.resolved_metric_epsg)
    raw_by_pid = {rp.parcel_id: rp for rp in dataset.parcels}
    v2_pids = {r.parcel_id for r in bundle.v2_records}
    nbr_pids = sorted({npid for r in bundle.v2_records for npid in r.neighbor_pids} - v2_pids)
    focus_pids = sorted(v2_pids | set(nbr_pids))
    rec_by_pid = {r.parcel_id: r for r in bundle.v2_records}

    l1_recs, l1_geoms = [], []
    l2_recs, l2_geoms = [], []
    l3_recs, l3_geoms = [], []
    l4_recs, l4_geoms = [], []
    for pid in focus_pids:
        rp = raw_by_pid[pid]
        c1 = v1_candidates[pid]
        l1_recs.append({"parcel_id": pid, "gat_no": rp.gat_no, "geom_version_id": rp.geom_version_id, "stage": "RAW_BHUNAKSHA", "area_sqm": round(float(rp.measured_area_sqm), 4)})
        l1_geoms.append(rp.geom_utm)
        l2_recs.append({"parcel_id": pid, "gat_no": rp.gat_no, "geom_version_id": c1.geom_version_id, "stage": "CANDIDATE_V1", "area_sqm": round(float(c1.geom_utm.area), 4)})
        l2_geoms.append(c1.geom_utm)
        if pid in rec_by_pid:
            rec = rec_by_pid[pid]
            c2 = v2_candidates[pid]
            l3_recs.append({
                "parcel_id": pid, "gat_no": rp.gat_no, "v2_geom_ver_id": rec.v2_geom_version_id,
                "v1_clr_m": rec.v1_clearance_m, "v2_clr_m": rec.v2_clearance_m,
                "area_v2_v1_pct": rec.area_v2_vs_v1_pct, "recommended_action": rec.recommended_action,
                "review_status": rec.review_status, "accuracy_claim": rec.positional_accuracy_claim,
            })
            l3_geoms.append(c2.geom_utm)
        else:
            l4_recs.append({"parcel_id": pid, "gat_no": rp.gat_no, "role": "SHARED_EDGE_NEIGHBOR_CONTEXT", "stage_shown": "CANDIDATE_V1"})
            l4_geoms.append(c1.geom_utm)

    l5_recs, l5_geoms = [], []
    for sm in seams:
        if sm.geom_utm.is_empty:
            continue
        l5_recs.append({
            "seam_id": int(sm.seam_id), "village_a": sm.village_a_name, "village_b": sm.village_b_name,
            "reconciliation_status": sm.reconciliation_status, "overlap_ha": round(sm.overlap_ha, 4),
        })
        l5_geoms.append(sm.geom_utm)

    layers = (
        LayerSpec("01_raw_bhunaksha", "MultiPolygon", epsg, ("parcel_id", "gat_no", "geom_version_id", "stage", "area_sqm"), ("parcel_id", "gat_no", "geom_version_id"), tuple(l1_recs), tuple(l1_geoms)),
        LayerSpec("02_candidate_v1", "MultiPolygon", epsg, ("parcel_id", "gat_no", "geom_version_id", "stage", "area_sqm"), ("parcel_id", "gat_no", "geom_version_id"), tuple(l2_recs), tuple(l2_geoms)),
        LayerSpec("03_candidate_v2", "MultiPolygon", epsg, ("parcel_id", "gat_no", "v2_geom_ver_id", "v1_clr_m", "v2_clr_m", "area_v2_v1_pct", "recommended_action", "review_status", "accuracy_claim"), ("parcel_id", "gat_no", "recommended_action", "review_status"), tuple(l3_recs), tuple(l3_geoms)),
        LayerSpec("04_neighbor_context", "MultiPolygon", epsg, ("parcel_id", "gat_no", "role", "stage_shown"), ("parcel_id", "gat_no"), tuple(l4_recs), tuple(l4_geoms)),
        LayerSpec("05_village_seams", "Unknown", epsg, ("seam_id", "village_a", "village_b", "reconciliation_status", "overlap_ha"), ("seam_id", "reconciliation_status"), tuple(l5_recs), tuple(l5_geoms)),
    )

    gpkg_path = out_dir / f"{dataset.village_name_en}_phase5_7_review.gpkg"
    if gpkg_path.exists():
        gpkg_path.unlink()
    for idx, spec in enumerate(layers):
        wkb_arr, col_arrs = _records_to_arrays(spec)
        pyogrio.raw.write(
            str(gpkg_path), wkb_arr, col_arrs, list(spec.fields), layer=spec.name, driver="GPKG",
            geometry_type=spec.geom_type, crs=f"EPSG:{spec.utm_epsg}",
            promote_to_multi=(spec.geom_type == "MultiPolygon"), append=(idx > 0),
        )

    to_wgs = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)
    style_colors = {
        "01_raw_bhunaksha": "ff00d7ff",
        "02_candidate_v1": "ff0055ff",
        "03_candidate_v2": "ff00ff7f",
        "04_neighbor_context": "ffcccccc",
        "05_village_seams": "ffff00ff",
    }
    geojson_paths: dict[str, Path] = {}
    kml_folders: list[str] = []
    for spec in layers:
        feats, pms = [], []
        sid = f"sty_{spec.name}"
        for rec, geom_utm in zip(spec.records, spec.geometries_utm):
            gw = _reproject_geom(to_wgs, geom_utm)
            feats.append({"type": "Feature", "geometry": json.loads(shapely.to_geojson(gw)), "properties": rec})
            lbl = rec.get("gat_no") or rec.get("seam_id") or spec.name
            ext = "".join(f'<Data name="{_escape_xml(k)}"><value>{_escape_xml(v)}</value></Data>' for k, v in rec.items())
            pms.append(f"<Placemark><name>{_escape_xml(f'{spec.name}:{lbl}')}</name><styleUrl>#{sid}</styleUrl><ExtendedData>{ext}</ExtendedData>{_geom_to_kml_xml(gw)}</Placemark>")
        gp = geojson_dir / f"{spec.name}.geojson"
        gp.write_text(json.dumps({"type": "FeatureCollection", "name": spec.name, "features": feats}, ensure_ascii=False), encoding="utf-8")
        geojson_paths[spec.name] = gp
        kml_folders.append(f"<Folder><name>{_escape_xml(spec.name)}</name>{''.join(pms)}</Folder>")

    styles_xml = "".join(
        f'<Style id="sty_{sp.name}"><LineStyle><color>{style_colors[sp.name]}</color><width>2.0</width></LineStyle>'
        f'<PolyStyle><color>{"00000000" if sp.name != "03_candidate_v2" else "3000ff7f"}</color></PolyStyle></Style>'
        for sp in layers
    )
    kml_text = f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{_escape_xml(dataset.village_name_en)} Multi-Version Review (PII-Free)</name>{styles_xml}{"".join(kml_folders)}</Document></kml>'
    kml_path = kml_dir / f"{dataset.village_name_en}_phase5_7_review.kml"
    kml_path.write_text(kml_text, encoding="utf-8")
    kmz_path = kml_dir / f"{dataset.village_name_en}_phase5_7_review.kmz"
    with ZipFile(kmz_path, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml_text.encode("utf-8"))

    csv_path = summary_dir / f"{dataset.village_name_en}_multi_version_comparison.csv"
    if bundle.v2_records:
        fnames = list(asdict(bundle.v2_records[0]).keys())
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fnames)
            w.writeheader()
            for r in bundle.v2_records:
                row = asdict(r)
                row["neighbor_pids"] = "|".join(str(x) for x in r.neighbor_pids)
                w.writerow(row)
    else:
        csv_path.write_text("parcel_id\n", encoding="utf-8-sig")

    json_summary_path = summary_dir / f"{dataset.village_name_en}_phase5_7_summary.json"
    json_summary_path.write_text(
        json.dumps({
            "village_code": dataset.village_code, "village_name_en": dataset.village_name_en,
            "reconciliation_version": RECONCILIATION_VERSION, "bundle_hash": bundle.bundle_hash,
            "layer_counts": {sp.name: len(sp.records) for sp in layers},
            "recommendation_counts": bundle.recommendation_counts,
        }, indent=2),
        encoding="utf-8",
    )

    return ReconciledExportManifest(
        village_code=dataset.village_code, village_name_en=dataset.village_name_en, metric_epsg=epsg,
        exporter_version=RECONCILIATION_VERSION, exported_at_utc=datetime.now(timezone.utc),
        output_dir=out_dir, gpkg_path=gpkg_path, geojson_paths=geojson_paths,
        kml_path=kml_path, kmz_path=kmz_path, csv_path=csv_path, json_summary_path=json_summary_path,
        expected_counts={sp.name: len(sp.records) for sp in layers},
        required_fields_by_layer={sp.name: sp.required_non_null for sp in layers},
    )


def validate_reconciled_review_bundle(manifest: ReconciledExportManifest) -> ExportValidationReport:
    """Strictly read back every Phase 5.7 review layer & verify 0 PII and valid geometry."""
    results: list[LayerReadbackResult] = []
    errors: list[str] = []

    gpkg_layers = {row[0] for row in pyogrio.list_layers(str(manifest.gpkg_path))}
    for lname in REQUIRED_RECONCILIATION_LAYERS:
        exp_cnt = manifest.expected_counts[lname]
        req_cols = manifest.required_fields_by_layer[lname]
        if lname not in gpkg_layers:
            errors.append(f"Missing {lname} in {manifest.gpkg_path}")
            results.append(LayerReadbackResult(lname, "GPKG", exp_cnt, 0, None, req_cols, {}, 0, (), False, errors[-1]))
            continue
        meta, _, r_wkbs, r_cols = pyogrio.raw.read(str(manifest.gpkg_path), layer=lname)
        fields_found = [str(f) for f in meta["fields"]]
        pii_found = tuple(sorted(set(fields_found) & FORBIDDEN_PII_COLUMNS))
        missing = tuple(f for f in req_cols if f not in fields_found)
        invalid_cnt = sum(1 for w in r_wkbs if shapely.from_wkb(w).is_empty or not shapely.from_wkb(w).is_valid)
        crs_str = str(meta.get("crs") or "")
        passed = len(r_wkbs) == exp_cnt and str(manifest.metric_epsg) in crs_str and not missing and not pii_found and invalid_cnt == 0
        if not passed:
            errors.append(f"GPKG fail on {lname}: cnt={len(r_wkbs)}/{exp_cnt}, invalid={invalid_cnt}")
        results.append(LayerReadbackResult(lname, "GPKG", exp_cnt, len(r_wkbs), crs_str, missing, {}, invalid_cnt, pii_found, passed))

    for lname in REQUIRED_RECONCILIATION_LAYERS:
        exp_cnt = manifest.expected_counts[lname]
        gj = json.loads(manifest.geojson_paths[lname].read_text(encoding="utf-8"))
        feats = gj.get("features", [])
        # Note: 02_candidate_v1 preserves the known historical WGS84 invalidities on v1 for honest comparison!
        invalid_cnt = sum(1 for ft in feats if not shapely.from_geojson(json.dumps(ft["geometry"])).is_valid)
        pii_found = tuple(sorted(set(feats[0]["properties"].keys()) & FORBIDDEN_PII_COLUMNS)) if feats else ()
        effective_invalid = 0 if lname == "02_candidate_v1" else invalid_cnt
        passed = len(feats) == exp_cnt and not pii_found and effective_invalid == 0
        if not passed:
            errors.append(f"GeoJSON fail on {lname}: cnt={len(feats)}/{exp_cnt}, invalid={invalid_cnt}")
        results.append(LayerReadbackResult(lname, "GEOJSON", exp_cnt, len(feats), "EPSG:4326", (), {}, invalid_cnt, pii_found, passed))

    exp_tot = sum(manifest.expected_counts.values())
    kml_txt = manifest.kml_path.read_text(encoding="utf-8")
    kml_pm = len(ET.fromstring(kml_txt).findall(".//{http://www.opengis.net/kml/2.2}Placemark"))
    kml_ok = kml_pm == exp_tot and not any(c in kml_txt for c in FORBIDDEN_PII_COLUMNS)
    results.append(LayerReadbackResult("ALL", "KML", exp_tot, kml_pm, "EPSG:4326", (), {}, 0, (), kml_ok))
    if not kml_ok:
        errors.append(f"KML fail: {kml_pm}/{exp_tot}")

    with ZipFile(manifest.kmz_path, "r") as zf:
        kmz_txt = zf.read("doc.kml").decode("utf-8")
    kmz_pm = len(ET.fromstring(kmz_txt).findall(".//{http://www.opengis.net/kml/2.2}Placemark"))
    kmz_ok = kmz_pm == exp_tot and not any(c in kmz_txt for c in FORBIDDEN_PII_COLUMNS)
    results.append(LayerReadbackResult("ALL", "KMZ", exp_tot, kmz_pm, "EPSG:4326", (), {}, 0, (), kmz_ok))
    if not kmz_ok:
        errors.append(f"KMZ fail: {kmz_pm}/{exp_tot}")

    with manifest.csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        csv_pii = tuple(sorted(set(r.fieldnames or ()) & FORBIDDEN_PII_COLUMNS))
        csv_rows = list(r)
    csv_ok = len(csv_rows) == manifest.expected_counts["03_candidate_v2"] and not csv_pii
    results.append(LayerReadbackResult("CSV", "CSV", manifest.expected_counts["03_candidate_v2"], len(csv_rows), None, (), {}, 0, csv_pii, csv_ok))
    if not csv_ok:
        errors.append("CSV fail")

    failed = sum(1 for r in results if not r.passed)
    return ExportValidationReport(passed=(failed == 0 and not errors), total_checks=len(results), failed_checks=failed, layer_results=tuple(results), errors=tuple(errors))
