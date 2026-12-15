"""Batch Orchestrator — ACIS V6 Phase 5.6 P0/P1 Investigation & Non-Destructive Remediation.

1. Audits all 117 Baramati villages against `CANDIDATE_ALIGNED` `version_no = 1` for dual-CRS
   `WGS84_REPROJECTION_DEGENERACY` or sub-5cm UTM boundary clearances.
2. Remediates affected parcels (plus shared-edge neighbors) via shared-vertex planar clearance
   nudges, persisting proposed corrections strictly as `CANDIDATE_ALIGNED` `version_no = 2`
   (`is_current = False`, `review_status = 'PENDING'`), leaving `RAW_BHUNAKSHA` and `version_no = 1`
   completely unmodified.
3. Writes `acis_v6/data/reports/phase5_6_remediation_summary.json` with exact before/after metrics
   and source/archive SHA-256 verification.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from sqlalchemy import text

from app.alignment.benchmark_loader import DEFAULT_ARCHIVE_DIR
from app.alignment.remediation import (
    REMEDIATION_VERSION,
    RemediationConfig,
    persist_remediated_candidate_versions,
    remediate_wgs84_degeneracies_for_village,
)
from app.alignment.validator import load_candidate_parcels_for_village
from app.core.config import ACIS_V6_ROOT, get_settings
from app.database.session import session_scope
from app.gis.raw_geometry import load_village_raw_parcels
from app.ingestion.base import compute_file_sha256

DEFAULT_PHASE5_6_JSON = ACIS_V6_ROOT / "data" / "reports" / "phase5_6_remediation_summary.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ACIS V6 Phase 5.6 Non-Destructive Remediation.")
    parser.add_argument("--persist", action="store_true", help="Persist version_no=2 candidate rows idempotently.")
    args = parser.parse_args()

    t0 = time.perf_counter()
    settings = get_settings()
    sqlite_path = settings.resolved_legacy_sqlite_path()
    mmkh_path = DEFAULT_ARCHIVE_DIR / "malegaon_khurd_benchmark.kmz"
    sqlite_sha_before = compute_file_sha256(sqlite_path)
    mmkh_sha_before = compute_file_sha256(mmkh_path)

    cfg = RemediationConfig()
    with session_scope() as s:
        villages = s.execute(
            text("SELECT village_id, village_code, village_name_en FROM villages ORDER BY village_id ASC")
        ).all()

    remediated_villages: list[dict] = []
    all_remediated_parcels: list[dict] = []
    total_degen_found = 0
    total_v2_inserted = 0

    for vid, vcode, vname in villages:
        with session_scope() as s:
            ds = load_village_raw_parcels(s, village_id=int(vid), expected_stage="RAW_BHUNAKSHA")
            v1_cands = load_candidate_parcels_for_village(s, int(vid), stage="CANDIDATE_ALIGNED", version_no=1)
            res = remediate_wgs84_degeneracies_for_village(ds, v1_cands, config=cfg)
            if not res.remediated_parcels and not res.unremediated_degenerate_pids:
                continue

            total_degen_found += len(res.remediated_parcels) + len(res.unremediated_degenerate_pids)
            p_sum = persist_remediated_candidate_versions(s, res, config=cfg) if args.persist else None
            if p_sum is not None:
                total_v2_inserted += p_sum.versions_inserted

            v_items = []
            for rc in res.remediated_parcels:
                item = {
                    "village_id": int(vid),
                    "village_code": str(vcode),
                    "village_name_en": str(vname),
                    "parcel_id": rc.parcel_id,
                    "gat_no": rc.gat_no,
                    "parent_raw_geom_version_id": rc.parent_raw_geom_version_id,
                    "parent_cand_v1_geom_version_id": rc.parent_cand_v1_geom_version_id,
                    "remediation_type": rc.remediation_type,
                    "before_utm_valid": rc.before_utm_valid,
                    "after_utm_valid": rc.after_utm_valid,
                    "before_wgs84_valid": rc.before_wgs84_valid,
                    "after_wgs84_valid": rc.after_wgs84_valid,
                    "before_utm_clearance_m": rc.before_utm_clearance_m,
                    "after_utm_clearance_m": round(rc.after_utm_clearance_m, 4),
                    "before_area_sqm": rc.before_area_sqm,
                    "after_area_sqm": rc.after_area_sqm,
                    "area_delta_vs_v1_pct": rc.area_delta_vs_v1_pct,
                    "max_vertex_shift_vs_v1_m": rc.max_vertex_shift_vs_v1_m,
                    "v1_source_hash": rc.v1_source_hash,
                    "v2_source_hash": rc.v2_source_hash,
                }
                v_items.append(item)
                all_remediated_parcels.append(item)

            remediated_villages.append(
                {
                    "village_id": int(vid),
                    "village_code": str(vcode),
                    "village_name_en": str(vname),
                    "remediated_count": len(res.remediated_parcels),
                    "unremediated_count": len(res.unremediated_degenerate_pids),
                    "result_hash": res.result_hash,
                    "persisted": asdict(p_sum) if p_sum is not None else None,
                    "parcels": v_items,
                }
            )
            print(
                f"Remediated {vname} ({vcode}): v2_proposals={len(res.remediated_parcels)}, "
                f"unresolved={len(res.unremediated_degenerate_pids)}"
            )

    sqlite_sha_after = compute_file_sha256(sqlite_path)
    mmkh_sha_after = compute_file_sha256(mmkh_path)

    with session_scope() as s:
        raw_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='RAW_BHUNAKSHA'")).scalar_one())
        v1_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=1")).scalar_one())
        v2_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=2")).scalar_one())
        app_cnt = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='HUMAN_APPROVED'")).scalar_one())
        v2_invalid = int(s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage='CANDIDATE_ALIGNED' AND version_no=2 AND (NOT ST_IsValid(geom_utm) OR NOT ST_IsValid(geom_wgs84))")).scalar_one())

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "remediation_version": REMEDIATION_VERSION,
        "persist_mode": bool(args.persist),
        "runtime_sec": round(time.perf_counter() - t0, 3),
        "villages_scanned": len(villages),
        "villages_remediated": len(remediated_villages),
        "total_remediated_parcels": len(all_remediated_parcels),
        "total_unremediated_degeneracies": sum(v["unremediated_count"] for v in remediated_villages),
        "versions_inserted_this_run": total_v2_inserted,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "mmkh_archive_unchanged": mmkh_sha_before == mmkh_sha_after,
        "db_counts_after": {
            "RAW_BHUNAKSHA": raw_cnt,
            "CANDIDATE_ALIGNED_v1": v1_cnt,
            "CANDIDATE_ALIGNED_v2": v2_cnt,
            "CANDIDATE_ALIGNED_v2_invalid_any_crs": v2_invalid,
            "HUMAN_APPROVED": app_cnt,
        },
        "villages": remediated_villages,
    }
    DEFAULT_PHASE5_6_JSON.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_PHASE5_6_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote Phase 5.6 summary JSON to {DEFAULT_PHASE5_6_JSON} ({len(all_remediated_parcels)} parcels in {summary['runtime_sec']}s)")


if __name__ == "__main__":
    main()
