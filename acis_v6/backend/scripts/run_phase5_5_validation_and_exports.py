"""Batch Orchestrator — ACIS V6 Phase 5.5 Per-Parcel Validation, Priority Review Queue & Comparison Exports.

Evaluates every `CANDIDATE_ALIGNED` parcel across Baramati against immutable `RAW_BHUNAKSHA`,
persists per-parcel `ValidationResult` + `PENDING` `HumanReview` triage rows, builds the master
taluka priority review queue CSV, exports PII-free 6-layer Raw-vs-Candidate comparison bundles
(`GPKG`, `GeoJSON`, `KML`, `KMZ`, `CSV`, `JSON`), and validates every exported bundle via read-back.

Usage:
    python -m scripts.run_phase5_5_validation_and_exports --workers 4 --persist --export --write-report-json
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from sqlalchemy import select, text

from app.alignment.benchmark_loader import DEFAULT_ARCHIVE_DIR
from app.alignment.comparison_exporter import (
    COMPARISON_EXPORTER_VERSION,
    DEFAULT_COMPARISON_OUTPUT_ROOT,
    export_village_comparison_bundle,
    load_village_seam_diagnostics,
    validate_comparison_export,
)
from app.alignment.validator import (
    PRIORITY_TIER_ORDER,
    VALIDATOR_ALGO_TAG,
    VALIDATOR_VERSION,
    ValidatorConfig,
    evaluate_village_per_parcel_validation,
    load_candidate_parcels_for_village,
    persist_village_per_parcel_validation_and_queue,
)
from app.alignment.vertex_solver import load_village_alignment_inputs
from app.core.config import ACIS_V6_ROOT, get_settings
from app.database.session import session_scope
from app.gis.raw_geometry import load_village_raw_parcels
from app.ingestion.base import compute_file_sha256
from app.models.governance import AlgorithmConfig

DEFAULT_SUMMARY_JSON = ACIS_V6_ROOT / "data" / "reports" / "phase5_5_validation_and_exports_summary.json"
DEFAULT_MASTER_QUEUE_CSV = ACIS_V6_ROOT / "data" / "reports" / "Priority_Review_Queue_Baramati_117.csv"


def _process_village_phase5_5(task: tuple[int, str, str, bool, bool]) -> dict:
    village_id, village_code, village_name_en, persist, do_export = task
    cfg = ValidatorConfig()

    with session_scope() as session:
        dataset = load_village_raw_parcels(session, village_id=village_id, expected_stage="RAW_BHUNAKSHA")
        candidates = load_candidate_parcels_for_village(session, village_id, stage="CANDIDATE_ALIGNED")
        ev, wms_p, gcps, c_geoms, _, _, _ = load_village_alignment_inputs(session, dataset)
        bundle = evaluate_village_per_parcel_validation(
            dataset,
            candidates,
            evidence_segments=ev,
            wms_polygons=wms_p,
            gcps=gcps,
            conflict_seam_geoms=c_geoms,
            config=cfg,
        )
        p_sum = persist_village_per_parcel_validation_and_queue(session, bundle, config=cfg) if persist else None
        seams = load_village_seam_diagnostics(session, village_id) if do_export else ()

    export_ok: bool | None = None
    export_checks = 0
    export_failed = 0
    export_dir_str: str | None = None
    export_errors: list[str] = []
    if do_export:
        manifest = export_village_comparison_bundle(
            dataset,
            candidates,
            bundle,
            evidence_segments=ev,
            wms_polygons=wms_p,
            seams=seams,
            output_root=DEFAULT_COMPARISON_OUTPUT_ROOT,
        )
        rep = validate_comparison_export(manifest)
        export_ok = rep.passed
        export_checks = rep.total_checks
        export_failed = rep.failed_checks
        export_dir_str = str(manifest.output_dir)
        export_errors = list(rep.errors)

    top_queue_rows = [
        {
            "village_id": r.village_id,
            "village_code": r.village_code,
            "village_name_en": r.village_name_en,
            "parcel_id": r.parcel_id,
            "gat_no": r.gat_no,
            "raw_geom_version_id": r.raw_geom_version_id,
            "cand_geom_version_id": r.cand_geom_version_id,
            "raw_area_sqm": r.raw_area_sqm,
            "cand_area_sqm": r.cand_area_sqm,
            "area_change_pct": r.area_change_pct,
            "perimeter_change_pct": r.perimeter_change_pct,
            "compactness_delta": r.compactness_delta,
            "centroid_shift_m": r.centroid_shift_m,
            "is_digitizer_shard": r.is_digitizer_shard,
            "is_legitimate_small_parcel": r.is_legitimate_small_parcel,
            "borders_conflict_seam": r.borders_conflict_seam,
            "cand_evidence_dist_m": r.cand_evidence_dist_m,
            "validation_status": r.validation_status,
            "positional_accuracy_claim": r.positional_accuracy_claim,
            "priority_tier": r.priority_tier,
            "priority_score": r.priority_score,
            "reason_codes": "|".join(r.reason_codes),
            "explanation": r.explanation,
        }
        for r in bundle.parcel_records
        if r.priority_tier != "NONE"
    ]

    area_abs = [abs(r.area_change_pct) for r in bundle.parcel_records]
    shifts = [r.centroid_shift_m for r in bundle.parcel_records]
    ev_dists = [r.cand_evidence_dist_m for r in bundle.parcel_records if r.cand_evidence_dist_m is not None]
    vis_errs = [r.visual_ref_error_m for r in bundle.parcel_records if r.visual_ref_error_m is not None]

    import numpy as np

    return {
        "village_id": village_id,
        "village_code": village_code,
        "village_name_en": village_name_en,
        "parcel_count": len(bundle.parcel_records),
        "runtime_sec": bundle.runtime_sec,
        "bundle_hash": bundle.bundle_hash,
        "status_counts": bundle.status_counts,
        "tier_counts": bundle.tier_counts,
        "reason_counts": bundle.reason_counts,
        "shard_count": bundle.shard_count,
        "legitimate_small_count": bundle.legitimate_small_count,
        "queued_review_count": bundle.queued_review_count,
        "median_abs_area_change_pct": round(float(np.median(area_abs)) if area_abs else 0.0, 4),
        "max_abs_area_change_pct": round(float(np.max(area_abs)) if area_abs else 0.0, 4),
        "median_centroid_shift_m": round(float(np.median(shifts)) if shifts else 0.0, 3),
        "max_centroid_shift_m": round(float(np.max(shifts)) if shifts else 0.0, 3),
        "median_cand_ev_dist_m": round(float(np.median(ev_dists)) if ev_dists else 0.0, 3) if ev_dists else None,
        "visual_ref_parcel_count": len(vis_errs),
        "visual_ref_median_err_m": round(float(np.median(vis_errs)), 3) if vis_errs else None,
        "persisted": asdict(p_sum) if p_sum is not None else None,
        "export_ok": export_ok,
        "export_checks": export_checks,
        "export_failed": export_failed,
        "export_dir": export_dir_str,
        "export_errors": export_errors,
        "flagged_items": top_queue_rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ACIS V6 Phase 5.5 Per-Parcel Validation & Exports")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--persist", action="store_true")
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--villages", nargs="*")
    parser.add_argument("--write-report-json", action="store_true")
    parser.add_argument("--output-json", default=str(DEFAULT_SUMMARY_JSON))
    parser.add_argument("--master-queue-csv", default=str(DEFAULT_MASTER_QUEUE_CSV))
    args = parser.parse_args()

    t0 = time.perf_counter()
    sqlite_path = get_settings().resolved_legacy_sqlite_path()
    sqlite_sha_before = compute_file_sha256(sqlite_path)
    mmkh_sha_before = compute_file_sha256(DEFAULT_ARCHIVE_DIR / "malegaon_khurd_benchmark.kmz")

    with session_scope() as s:
        if args.persist:
            cfg = ValidatorConfig()
            existing_cfg = s.execute(
                select(AlgorithmConfig).where(
                    AlgorithmConfig.version_tag == VALIDATOR_ALGO_TAG,
                    AlgorithmConfig.model_version == VALIDATOR_VERSION,
                )
            ).scalar_one_or_none()
            if existing_cfg is None:
                s.add(AlgorithmConfig(version_tag=VALIDATOR_ALGO_TAG, model_version=VALIDATOR_VERSION, params_json=asdict(cfg)))
                s.flush()
        v_rows = s.execute(text("SELECT village_id, village_code, village_name_en FROM villages ORDER BY village_code ASC")).all()

    if args.villages:
        wanted = {v.strip().lower() for v in args.villages}
        tasks = [(int(r[0]), str(r[1]), str(r[2]), bool(args.persist), bool(args.export)) for r in v_rows if str(r[2]).lower() in wanted]
    else:
        tasks = [(int(r[0]), str(r[1]), str(r[2]), bool(args.persist), bool(args.export)) for r in v_rows]

    print(f"Starting Phase 5.5 on {len(tasks)} villages (workers={args.workers}, persist={args.persist}, export={args.export})...")
    results: list[dict] = []
    if args.workers <= 1 or len(tasks) <= 2:
        for t in tasks:
            res = _process_village_phase5_5(t)
            results.append(res)
            print(
                f"  [{len(results):3d}/{len(tasks)}] {res['village_name_en']:22s} ({res['parcel_count']:4d} gats) | "
                f"statuses={res['status_counts']} queued={res['queued_review_count']} export_ok={res['export_ok']}"
            )
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(_process_village_phase5_5, t): t for t in tasks}
            for fut in as_completed(futs):
                res = fut.result()
                results.append(res)
                if len(results) <= 4 or len(results) % 15 == 0 or len(results) == len(tasks):
                    print(
                        f"  [{len(results):3d}/{len(tasks)}] {res['village_name_en']:22s} ({res['parcel_count']:4d} gats) | "
                        f"queued={res['queued_review_count']} export_ok={res['export_ok']}"
                    )

    results.sort(key=lambda r: r["village_code"])
    total_rt = round(time.perf_counter() - t0, 3)

    # Aggregate global status, tier, reason counts & build deterministic master Priority Queue CSV
    global_statuses: dict[str, int] = {}
    global_tiers: dict[str, int] = {}
    global_reasons: dict[str, int] = {}
    all_flagged: list[dict] = []
    for r in results:
        for k, v in r["status_counts"].items():
            global_statuses[k] = global_statuses.get(k, 0) + v
        for k, v in r["tier_counts"].items():
            global_tiers[k] = global_tiers.get(k, 0) + v
        for k, v in r["reason_counts"].items():
            global_reasons[k] = global_reasons.get(k, 0) + v
        all_flagged.extend(r.pop("flagged_items"))

    all_flagged.sort(
        key=lambda x: (
            PRIORITY_TIER_ORDER.get(x["priority_tier"], 9),
            -float(x["priority_score"]),
            x["village_code"],
            x["gat_no"],
            int(x["parcel_id"]),
        )
    )

    if args.write_report_json:
        q_csv = Path(args.master_queue_csv)
        q_csv.parent.mkdir(parents=True, exist_ok=True)
        q_cols = [
            "priority_rank", "priority_tier", "priority_score", "village_id", "village_code", "village_name_en",
            "parcel_id", "gat_no", "raw_geom_version_id", "cand_geom_version_id",
            "raw_area_sqm", "cand_area_sqm", "area_change_pct", "perimeter_change_pct", "compactness_delta",
            "centroid_shift_m", "is_digitizer_shard", "is_legitimate_small_parcel", "borders_conflict_seam",
            "cand_evidence_dist_m", "validation_status", "positional_accuracy_claim", "reason_codes", "explanation",
        ]
        with q_csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=q_cols)
            writer.writeheader()
            for rank_i, row in enumerate(all_flagged, start=1):
                writer.writerow({"priority_rank": rank_i, **row})
        print(f"Wrote master priority review queue CSV ({len(all_flagged)} flagged Gats) to {q_csv}")

    sqlite_sha_after = compute_file_sha256(sqlite_path)
    mmkh_sha_after = compute_file_sha256(DEFAULT_ARCHIVE_DIR / "malegaon_khurd_benchmark.kmz")

    with session_scope() as s:
        raw_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one())
        cand_cnt = int(s.execute(text("SELECT COUNT(DISTINCT parcel_id) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED'")).scalar_one())
        app_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one())
        val_total = int(s.execute(text("SELECT COUNT(*) FROM validation_results")).scalar_one())
        val_parcel = int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE parcel_id IS NOT NULL")).scalar_one())
        hr_total = int(s.execute(text("SELECT COUNT(*) FROM human_reviews")).scalar_one())
        hr_pending = int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision='PENDING'")).scalar_one())
        hr_approved = int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision='APPROVED'")).scalar_one())
        ver_cnt = int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE validation_status='VERIFIED'")).scalar_one())
        srv_err_cnt = int(s.execute(text("SELECT COUNT(*) FROM validation_results WHERE mean_error_m IS NOT NULL OR indep_check_count > 0")).scalar_one())
        alembic_rev = str(s.execute(text("SELECT version_num FROM alembic_version")).scalar_one())

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "validator_version": VALIDATOR_VERSION,
        "exporter_version": COMPARISON_EXPORTER_VERSION,
        "alembic_version": alembic_rev,
        "persist_mode": bool(args.persist),
        "export_mode": bool(args.export),
        "total_villages_processed": len(results),
        "total_runtime_sec": total_rt,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "mmkh_archive_unchanged": mmkh_sha_before == mmkh_sha_after,
        "db_counts_after": {
            "RAW_BHUNAKSHA": raw_cnt,
            "CANDIDATE_ALIGNED_distinct_parcels": cand_cnt,
            "HUMAN_APPROVED": app_cnt,
            "validation_results_total": val_total,
            "validation_results_per_parcel": val_parcel,
            "human_reviews_total": hr_total,
            "human_reviews_pending": hr_pending,
            "human_reviews_approved": hr_approved,
            "verified_status_rows": ver_cnt,
            "survey_error_populated_rows": srv_err_cnt,
        },
        "totals": {
            "total_parcels": sum(r["parcel_count"] for r in results),
            "digitizer_shards_preserved": sum(r["shard_count"] for r in results),
            "legitimate_small_parcels_preserved": sum(r["legitimate_small_count"] for r in results),
            "total_flagged_any_tier": len(all_flagged),
            "queued_for_human_review_P0_P2": sum(r["queued_review_count"] for r in results),
            "exports_succeeded": sum(1 for r in results if r["export_ok"] is True),
            "exports_failed": sum(1 for r in results if r["export_ok"] is False),
            "total_export_readback_checks": sum(r["export_checks"] for r in results),
            "total_export_readback_failures": sum(r["export_failed"] for r in results),
        },
        "global_status_counts": global_statuses,
        "global_tier_counts": global_tiers,
        "global_reason_counts": dict(sorted(global_reasons.items(), key=lambda x: -x[1])),
        "top_25_priority_queue_sample": all_flagged[:25],
        "villages": results,
    }

    if args.write_report_json:
        out_p = Path(args.output_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Wrote Phase 5.5 summary JSON to {out_p}")

    print(
        f"Phase 5.5 complete in {total_rt:.2f}s | parcels={summary['totals']['total_parcels']} | "
        f"statuses={global_statuses} | tiers={global_tiers} | exports_ok={summary['totals']['exports_succeeded']}/{len(results)}"
    )


if __name__ == "__main__":
    main()
