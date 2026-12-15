"""Batch Orchestrator — ACIS V6 Phase 5.4 Constrained Shared-Vertex Alignment Engine (Candidate Stage).

Executes the Phase 5.4 solver cleanly across all 117 Baramati villages using isolated
worker sessions, persists immutable `CANDIDATE_ALIGNED` versions (`source_authority = 'AI_ALIGNED'`),
stores honest holdout `ValidationResult` records, and writes the comprehensive taluka summary JSON.

Usage:
    python -m scripts.run_phase5_4_candidate_alignment --workers 4 --persist --write-report-json
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from sqlalchemy import text

from dataclasses import asdict
from app.alignment.benchmark_loader import DEFAULT_ARCHIVE_DIR
from app.alignment.candidate_validation import CANDIDATE_VALIDATION_VERSION
from app.alignment.vertex_solver import (
    ALGO_VERSION_TAG,
    VERTEX_SOLVER_VERSION,
    SolverConfig,
    load_village_alignment_inputs,
    persist_candidate_village_alignment,
    solve_shared_vertex_alignment,
)
from app.models.governance import AlgorithmConfig
from app.core.config import ACIS_V6_ROOT, REPO_ROOT, get_settings
from app.database.session import session_scope
from app.gis.raw_geometry import load_village_raw_parcels
from app.ingestion.base import compute_file_sha256

DEFAULT_SUMMARY_JSON = ACIS_V6_ROOT / "data" / "reports" / "phase5_4_candidate_alignment_summary.json"


def _process_single_village(task: tuple[int, str, str, bool]) -> dict:
    village_id, village_code, village_name_en, persist = task
    cfg = SolverConfig()
    with session_scope() as session:
        dataset = load_village_raw_parcels(session, village_id=village_id, expected_stage="RAW_BHUNAKSHA")
        ev, wms_p, gcps, c_geoms, q_cnt, p_cnt, img_res = load_village_alignment_inputs(session, dataset)
        res = solve_shared_vertex_alignment(
            dataset,
            evidence_segments=ev,
            wms_polygons=wms_p,
            gcps=gcps,
            conflict_seam_geoms=c_geoms,
            quarantined_conflict_seam_count=q_cnt,
            pending_seam_count=p_cnt,
            imagery_residual_uncertainty_m=img_res,
            config=cfg,
        )
        p_sum = persist_candidate_village_alignment(session, res, config=cfg) if persist else None

    vr = res.validation_report
    cs = vr.corridor_stats
    return {
        "village_id": village_id,
        "village_code": village_code,
        "village_name_en": village_name_en,
        "parcel_count": vr.parcel_count,
        "runtime_sec": res.runtime_sec,
        "macro_model_selected": res.macro_model_selected,
        "coarse_shift_m": list(res.coarse_shift_m),
        "coarse_snr": res.coarse_snr,
        "was_frozen_unresolved": res.was_frozen_unresolved,
        "barrier_bisections_triggered": res.barrier_bisections_triggered,
        "straightened_vertices_count": res.straightened_vertices_count,
        "fit_gcp_count": res.fit_gcp_count,
        "validate_gcp_count": res.validate_gcp_count,
        "audit_gcp_count": res.audit_gcp_count,
        "before_invalid_count": vr.before_invalid_count,
        "after_invalid_count": vr.after_invalid_count,
        "foldover_count": vr.foldover_count,
        "empty_count": vr.empty_count,
        "max_shared_vertex_mismatch_m": vr.max_shared_vertex_mismatch_m,
        "before_shared_edge_pairs": vr.before_shared_edge_pairs,
        "after_shared_edge_pairs": vr.after_shared_edge_pairs,
        "preserved_shared_edge_pairs": vr.preserved_shared_edge_pairs,
        "lost_adjacency_pairs": vr.lost_adjacency_pairs,
        "adjacency_preservation_pct": vr.adjacency_preservation_pct,
        "before_overlap_count": vr.before_overlap_count,
        "after_overlap_count": vr.after_overlap_count,
        "newly_induced_overlap_count": vr.newly_induced_overlap_count,
        "before_overlap_area_sqm": vr.before_overlap_area_sqm,
        "after_overlap_area_sqm": vr.after_overlap_area_sqm,
        "before_gap_count": vr.before_gap_count,
        "after_gap_count": vr.after_gap_count,
        "newly_induced_gap_count": vr.newly_induced_gap_count,
        "before_degenerate_count": vr.before_degenerate_count,
        "after_degenerate_count": vr.after_degenerate_count,
        "before_sliver_count": vr.before_sliver_count,
        "after_sliver_count": vr.after_sliver_count,
        "newly_created_slivers": vr.newly_created_slivers,
        "newly_created_degenerates": vr.newly_created_degenerates,
        "village_area_change_pct": vr.village_area_change_pct,
        "median_parcel_abs_area_change_pct": vr.median_parcel_abs_area_change_pct,
        "max_parcel_abs_area_change_pct": vr.max_parcel_abs_area_change_pct,
        "parcels_exceeding_5pct_area_count": vr.parcels_exceeding_5pct_area_count,
        "median_parcel_abs_perim_change_pct": vr.median_parcel_abs_perim_change_pct,
        "max_parcel_abs_perim_change_pct": vr.max_parcel_abs_perim_change_pct,
        "vertex_disp_median_m": vr.vertex_disp_median_m,
        "vertex_disp_p95_m": vr.vertex_disp_p95_m,
        "vertex_disp_max_m": vr.vertex_disp_max_m,
        "parcel_centroid_disp_median_m": vr.parcel_centroid_disp_median_m,
        "parcel_centroid_disp_max_m": vr.parcel_centroid_disp_max_m,
        "displacement_outlier_count": vr.displacement_outlier_count,
        "perimeter_disp_median_m": vr.perimeter_disp_median_m,
        "perimeter_disp_max_m": vr.perimeter_disp_max_m,
        "quarantined_conflict_seam_count": vr.quarantined_conflict_seam_count,
        "quarantined_seam_max_drift_m": vr.quarantined_seam_max_drift_m,
        "pending_seam_count": vr.pending_seam_count,
        "artificial_seam_merge_count": vr.artificial_seam_merge_count,
        "before_median_evidence_dist_m": vr.before_median_evidence_dist_m,
        "after_median_evidence_dist_m": vr.after_median_evidence_dist_m,
        "before_evidence_within_4m_pct": vr.before_evidence_within_4m_pct,
        "after_evidence_within_4m_pct": vr.after_evidence_within_4m_pct,
        "wms_lines_evaluated": cs.wms_lines_evaluated,
        "wms_lines_retained": cs.wms_lines_retained,
        "wms_wide_void_rejected": cs.wms_wide_void_rejected,
        "wms_low_cal_quarantined": cs.wms_low_cal_quarantined,
        "wms_uncertain_excluded": cs.wms_uncertain_excluded,
        "optical_review_only_excluded": cs.optical_review_only_excluded,
        "optical_retained": cs.optical_retained,
        "evidence_conf": vr.evidence_conf,
        "positional_conf": vr.positional_conf,
        "survey_audit_count": vr.survey_audit_count,
        "survey_audit_median_error_m": vr.survey_audit_median_error_m,
        "survey_audit_p95_error_m": vr.survey_audit_p95_error_m,
        "visual_audit_count": vr.visual_audit_count,
        "visual_audit_median_error_m": vr.visual_audit_median_error_m,
        "visual_audit_p95_error_m": vr.visual_audit_p95_error_m,
        "visual_audit_max_error_m": vr.visual_audit_max_error_m,
        "positional_accuracy_claim": vr.positional_accuracy_claim,
        "validation_status": vr.validation_status,
        "status_reasons": list(vr.status_reasons),
        "run_hash": res.run_hash,
        "persisted": (
            {
                "candidate_version_no": p_sum.candidate_version_no,
                "candidates_inserted": p_sum.candidates_inserted,
                "candidates_reused": p_sum.candidates_reused,
                "reused_existing_run": p_sum.reused_existing_run,
                "val_id": p_sum.val_id,
            }
            if p_sum is not None
            else None
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ACIS V6 Phase 5.4 Candidate Alignment across Baramati")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker processes")
    parser.add_argument("--persist", action="store_true", help="Persist CANDIDATE_ALIGNED & validation rows")
    parser.add_argument("--villages", nargs="*", help="Optional subset of village_name_en to run")
    parser.add_argument("--write-report-json", action="store_true", help="Write summary JSON artifact")
    parser.add_argument("--output-json", default=str(DEFAULT_SUMMARY_JSON), help="Summary JSON path")
    args = parser.parse_args()

    t0 = time.perf_counter()
    sqlite_path = get_settings().resolved_legacy_sqlite_path()
    sqlite_sha_before = compute_file_sha256(sqlite_path)
    mmkh_archive = DEFAULT_ARCHIVE_DIR / "malegaon_khurd_benchmark.kmz"
    mmkh_sha_before = compute_file_sha256(mmkh_archive)

    with session_scope() as s:
        if args.persist:
            from sqlalchemy import select
            cfg = SolverConfig()
            existing_cfg = s.execute(
                select(AlgorithmConfig).where(
                    AlgorithmConfig.version_tag == ALGO_VERSION_TAG,
                    AlgorithmConfig.model_version == cfg.solver_version,
                )
            ).scalar_one_or_none()
            if existing_cfg is None:
                s.add(AlgorithmConfig(version_tag=ALGO_VERSION_TAG, model_version=cfg.solver_version, params_json=asdict(cfg)))
                s.flush()
        v_rows = s.execute(
            text("SELECT village_id, village_code, village_name_en FROM villages ORDER BY village_code ASC")
        ).all()

    if args.villages:
        wanted = {v.strip().lower() for v in args.villages}
        tasks = [(int(r[0]), str(r[1]), str(r[2]), bool(args.persist)) for r in v_rows if str(r[2]).lower() in wanted]
    else:
        tasks = [(int(r[0]), str(r[1]), str(r[2]), bool(args.persist)) for r in v_rows]

    print(f"Starting Phase 5.4 on {len(tasks)} villages (workers={args.workers}, persist={args.persist})...")
    results: list[dict] = []
    if args.workers <= 1 or len(tasks) <= 2:
        for t in tasks:
            res = _process_single_village(t)
            results.append(res)
            print(
                f"  [{len(results):3d}/{len(tasks)}] {res['village_name_en']:22s} "
                f"({res['parcel_count']:4d} gats, {res['runtime_sec']:5.2f}s) | "
                f"status={res['validation_status']} med_disp={res['vertex_disp_median_m']:.2f}m "
                f"new_ov={res['newly_induced_overlap_count']} exc5%={res['parcels_exceeding_5pct_area_count']}"
            )
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(_process_single_village, t): t for t in tasks}
            for fut in as_completed(futs):
                res = fut.result()
                results.append(res)
                if len(results) <= 5 or len(results) % 15 == 0 or len(results) == len(tasks):
                    print(
                        f"  [{len(results):3d}/{len(tasks)}] {res['village_name_en']:22s} "
                        f"({res['parcel_count']:4d} gats, {res['runtime_sec']:5.2f}s) | "
                        f"status={res['validation_status']} med_disp={res['vertex_disp_median_m']:.2f}m "
                        f"new_ov={res['newly_induced_overlap_count']} exc5%={res['parcels_exceeding_5pct_area_count']}"
                    )

    results.sort(key=lambda r: r["village_code"])
    total_runtime = round(time.perf_counter() - t0, 3)

    sqlite_sha_after = compute_file_sha256(sqlite_path)
    mmkh_sha_after = compute_file_sha256(mmkh_archive)

    with session_scope() as s:
        raw_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one())
        cand_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED'")).scalar_one())
        app_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one())
        val_rows_cnt = int(s.execute(text("SELECT COUNT(*) FROM validation_results")).scalar_one())
        survey_val_rows = int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE indep_check_count > 0")).scalar_one())
        verified_status_cnt = int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE validation_status='VERIFIED'")).scalar_one())
        alembic_rev = str(s.execute(text("SELECT version_num FROM alembic_version")).scalar_one())
        planar_runs_cnt = int(s.execute(text("SELECT COUNT(*) FROM planar_graph_runs")).scalar_one())

    status_counts: dict[str, int] = {}
    claim_counts: dict[str, int] = {}
    for r in results:
        status_counts[r["validation_status"]] = status_counts.get(r["validation_status"], 0) + 1
        claim_counts[r["positional_accuracy_claim"]] = claim_counts.get(r["positional_accuracy_claim"], 0) + 1

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "solver_version": VERTEX_SOLVER_VERSION,
        "validation_version": CANDIDATE_VALIDATION_VERSION,
        "alembic_version": alembic_rev,
        "persist_mode": bool(args.persist),
        "total_villages_processed": len(results),
        "total_runtime_sec": total_runtime,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "mmkh_archive_unchanged": mmkh_sha_before == mmkh_sha_after,
        "db_counts_after": {
            "RAW_BHUNAKSHA": raw_cnt,
            "CANDIDATE_ALIGNED": cand_cnt,
            "HUMAN_APPROVED": app_cnt,
            "validation_results": val_rows_cnt,
            "survey_indep_val_rows": survey_val_rows,
            "verified_status_rows": verified_status_cnt,
            "planar_graph_runs": planar_runs_cnt,
        },
        "validation_status_counts": status_counts,
        "positional_accuracy_claim_counts": claim_counts,
        "totals": {
            "total_parcels": sum(r["parcel_count"] for r in results),
            "after_invalid_count": sum(r["after_invalid_count"] for r in results),
            "foldover_count": sum(r["foldover_count"] for r in results),
            "newly_induced_overlap_count": sum(r["newly_induced_overlap_count"] for r in results),
            "newly_induced_gap_count": sum(r["newly_induced_gap_count"] for r in results),
            "lost_adjacency_pairs": sum(r["lost_adjacency_pairs"] for r in results),
            "newly_created_slivers": sum(r["newly_created_slivers"] for r in results),
            "newly_created_degenerates": sum(r["newly_created_degenerates"] for r in results),
            "parcels_exceeding_5pct_area_count": sum(r["parcels_exceeding_5pct_area_count"] for r in results),
            "wms_wide_void_rejected": sum(r["wms_wide_void_rejected"] for r in results),
            "wms_low_cal_quarantined": sum(r["wms_low_cal_quarantined"] for r in results),
            "wms_uncertain_excluded": sum(r["wms_uncertain_excluded"] for r in results),
            "optical_review_only_excluded": sum(r["optical_review_only_excluded"] for r in results),
            "artificial_seam_merge_count": sum(r["artificial_seam_merge_count"] for r in results),
            "barrier_bisections_triggered": sum(r["barrier_bisections_triggered"] for r in results),
            "straightened_vertices_count": sum(r["straightened_vertices_count"] for r in results),
        },
        "villages": results,
    }

    if args.write_report_json:
        out_p = Path(args.output_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Wrote summary JSON to {out_p}")

    print(
        f"Phase 5.4 done in {total_runtime:.2f}s | villages={len(results)} | "
        f"statuses={status_counts} | new_ov={summary['totals']['newly_induced_overlap_count']} | "
        f"foldovers={summary['totals']['foldover_count']} | sqlite_ok={summary['sqlite_unchanged']}"
    )


if __name__ == "__main__":
    main()
