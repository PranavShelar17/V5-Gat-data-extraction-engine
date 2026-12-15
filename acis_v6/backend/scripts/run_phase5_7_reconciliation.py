"""Batch Orchestrator — ACIS V6 Phase 5.7 Multi-Version Reconciliation & Human Review Prep.

Runs across all villages containing `CANDIDATE_ALIGNED` `version_no = 2` proposals (`101`
villages, `531` proposals), evaluates 3-way RAW vs v1 vs v2 metrics & neighbor consistency,
ensures all 531 proposals remain `PENDING` inside `human_reviews`, exports 5-layer multi-version
review bundles (`GPKG`, `GeoJSON`, `KML`, `KMZ`, `CSV`, `JSON`) with read-back verification,
and writes `Multi_Version_Comparison_531_V2.csv` + `phase5_7_reconciliation_summary.json`.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from sqlalchemy import text

from app.alignment.benchmark_loader import DEFAULT_ARCHIVE_DIR
from app.alignment.comparison_exporter import load_village_seam_diagnostics
from app.alignment.reconciliation import (
    DEFAULT_PHASE5_7_OUTPUT_ROOT,
    RECONCILIATION_VERSION,
    compare_and_reconcile_village_versions,
    ensure_v2_proposals_in_pending_review,
    export_reconciled_review_bundle,
    validate_reconciled_review_bundle,
)
from app.alignment.validator import load_candidate_parcels_for_village
from app.alignment.vertex_solver import load_village_alignment_inputs
from app.core.config import ACIS_V6_ROOT, get_settings
from app.database.session import session_scope
from app.gis.raw_geometry import load_village_raw_parcels
from app.ingestion.base import compute_file_sha256

DEFAULT_PHASE5_7_JSON = ACIS_V6_ROOT / "data" / "reports" / "phase5_7_reconciliation_summary.json"
DEFAULT_V2_MASTER_CSV = ACIS_V6_ROOT / "data" / "reports" / "Multi_Version_Comparison_531_V2.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ACIS V6 Phase 5.7 Multi-Version Reconciliation.")
    parser.add_argument("--persist", action="store_true", help="Ensure all 531 v2 proposals are PENDING in human_reviews.")
    parser.add_argument("--export", action="store_true", help="Export 5-layer multi-version review bundles.")
    args = parser.parse_args()

    t0 = time.perf_counter()
    settings = get_settings()
    sqlite_path = settings.resolved_legacy_sqlite_path()
    mmkh_path = DEFAULT_ARCHIVE_DIR / "malegaon_khurd_benchmark.kmz"
    sqlite_sha_before = compute_file_sha256(sqlite_path)
    mmkh_sha_before = compute_file_sha256(mmkh_path)

    with session_scope() as s:
        v_rows = s.execute(
            text(
                """
                SELECT DISTINCT v.village_id, v.village_code, v.village_name_en
                FROM parcel_geometry_versions pgv
                JOIN parcels p ON p.parcel_id = pgv.parcel_id
                JOIN villages v ON v.village_id = p.village_id
                WHERE pgv.stage = 'CANDIDATE_ALIGNED' AND pgv.version_no = 2
                ORDER BY v.village_id ASC
                """
            )
        ).all()

    village_results: list[dict] = []
    all_v2_records = []
    rec_counts_global: dict[str, int] = {}
    exports_ok = 0
    exports_failed = 0
    total_readback_checks = 0
    total_readback_failures = 0

    for vid, vcode, vname in v_rows:
        with session_scope() as s:
            ds = load_village_raw_parcels(s, village_id=int(vid), expected_stage="RAW_BHUNAKSHA")
            v1_cands = load_candidate_parcels_for_village(s, int(vid), stage="CANDIDATE_ALIGNED", version_no=1)
            v2_cands = load_candidate_parcels_for_village(s, int(vid), stage="CANDIDATE_ALIGNED", version_no=2)
            _, _, _, c_geoms, _, _, _ = load_village_alignment_inputs(s, ds)
            bundle = compare_and_reconcile_village_versions(
                ds, v1_cands, v2_cands, conflict_seam_geoms=c_geoms,
            )
            p_sum = ensure_v2_proposals_in_pending_review(s, bundle) if args.persist else None
            seams = load_village_seam_diagnostics(s, int(vid)) if args.export else ()

        all_v2_records.extend(bundle.v2_records)
        for k, cnt in bundle.recommendation_counts.items():
            rec_counts_global[k] = rec_counts_global.get(k, 0) + cnt

        exp_ok = None
        exp_checks = 0
        exp_fail = 0
        if args.export:
            manifest = export_reconciled_review_bundle(
                ds, v1_cands, v2_cands, bundle, seams=seams, output_root=DEFAULT_PHASE5_7_OUTPUT_ROOT,
            )
            rep = validate_reconciled_review_bundle(manifest)
            exp_ok = rep.passed
            exp_checks = rep.total_checks
            exp_fail = rep.failed_checks
            total_readback_checks += exp_checks
            total_readback_failures += exp_fail
            if exp_ok:
                exports_ok += 1
            else:
                exports_failed += 1

        village_results.append(
            {
                "village_id": int(vid),
                "village_code": str(vcode),
                "village_name_en": str(vname),
                "v2_count": len(bundle.v2_records),
                "recommendation_counts": bundle.recommendation_counts,
                "bundle_hash": bundle.bundle_hash,
                "persisted": asdict(p_sum) if p_sum is not None else None,
                "export_ok": exp_ok,
                "export_checks": exp_checks,
                "export_failed": exp_fail,
            }
        )

    # Write master 531-row Multi_Version_Comparison_531_V2.csv (zero PII)
    if all_v2_records:
        DEFAULT_V2_MASTER_CSV.parent.mkdir(parents=True, exist_ok=True)
        fnames = list(asdict(all_v2_records[0]).keys())
        with DEFAULT_V2_MASTER_CSV.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fnames)
            w.writeheader()
            for r in all_v2_records:
                row = asdict(r)
                row["neighbor_pids"] = "|".join(str(x) for x in r.neighbor_pids)
                w.writerow(row)

    sqlite_sha_after = compute_file_sha256(sqlite_path)
    mmkh_sha_after = compute_file_sha256(mmkh_path)

    with session_scope() as s:
        raw_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one())
        v1_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=1")).scalar_one())
        v2_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=2")).scalar_one())
        app_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one())
        hr_pending = int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision='PENDING'")).scalar_one())
        hr_non_pending = int(s.execute(text("SELECT COUNT(*) FROM human_reviews WHERE decision <> 'PENDING'")).scalar_one())
        v2_in_hr = int(
            s.execute(
                text(
                    "SELECT COUNT(DISTINCT pgv.parcel_id) FROM parcel_geometry_versions pgv "
                    "JOIN human_reviews hr ON hr.parcel_id = pgv.parcel_id "
                    "WHERE pgv.stage='CANDIDATE_ALIGNED' AND pgv.version_no=2 AND hr.decision='PENDING'"
                )
            ).scalar_one()
        )

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "reconciliation_version": RECONCILIATION_VERSION,
        "runtime_sec": round(time.perf_counter() - t0, 3),
        "villages_with_v2": len(village_results),
        "total_v2_proposals_reconciled": len(all_v2_records),
        "global_recommendation_counts": rec_counts_global,
        "exports_succeeded": exports_ok,
        "exports_failed": exports_failed,
        "total_export_readback_checks": total_readback_checks,
        "total_export_readback_failures": total_readback_failures,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "mmkh_archive_unchanged": mmkh_sha_before == mmkh_sha_after,
        "db_counts_after": {
            "RAW_BHUNAKSHA": raw_cnt,
            "CANDIDATE_ALIGNED_v1": v1_cnt,
            "CANDIDATE_ALIGNED_v2": v2_cnt,
            "HUMAN_APPROVED": app_cnt,
            "human_reviews_pending": hr_pending,
            "human_reviews_non_pending": hr_non_pending,
            "v2_proposals_pending_in_human_reviews": v2_in_hr,
        },
        "villages": village_results,
    }
    DEFAULT_PHASE5_7_JSON.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_PHASE5_7_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"Phase 5.7 complete in {summary['runtime_sec']}s | v2_reconciled={len(all_v2_records)} | "
        f"v2_in_pending_hr={v2_in_hr}/{v2_cnt} | exports_ok={exports_ok}/{len(village_results)}"
    )


if __name__ == "__main__":
    main()
