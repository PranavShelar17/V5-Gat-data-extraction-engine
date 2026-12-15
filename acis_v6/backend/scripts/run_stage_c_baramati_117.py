"""Stage C Controlled Migration Script: All 117 Baramati Villages.

Processes each village strictly in its own independent database transaction (`117`
transaction scopes), preserves original read-only SQLite data (`?mode=ro`), rejects
invalid geometries non-destructively into `ingestion_rejections`, distinguishes
newly imported vs already existing vs conflicting records via SHA-256 geometry hashes,
and protects 7/12 owner PII from all logs and JSON manifests.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import time

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT / "SoilPilot_Pune_District_Data") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "SoilPilot_Pune_District_Data"))

from baramati_village_mapping import BARAMATI_VILLAGE_NAMES
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import session_scope
from app.ingestion.base import compute_file_sha256
from app.ingestion.pipeline import ingest_feature_batch
from app.ingestion.sqlite_reader import inspect_sqlite_source, iter_sqlite_features


def _fetch_baramati_villages(sqlite_path: Path) -> list[tuple[str, str, str]]:
    """Return sorted list of (village_code, village_name_mr, giscode) for Baramati (taluka_code='13')."""
    uri = f"file:{sqlite_path.resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT v.village_code, v.village_name, v.giscode
            FROM villages v
            JOIN talukas t ON v.taluka_id = t.taluka_id
            WHERE TRIM(t.taluka_code) = '13'
            ORDER BY v.village_code
            """
        ).fetchall()
    finally:
        conn.close()
    return [(str(r[0]), str(r[1]), str(r[2])) for r in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description="ACIS V6 Stage C: Baramati 117-village ingestion")
    parser.add_argument(
        "--only-villages",
        type=str,
        default="",
        help="Optional comma-separated village_code filter (for idempotent retry verification)",
    )
    parser.add_argument(
        "--manifest-name",
        type=str,
        default="stage_c_baramati_117_manifest.json",
        help="Output manifest filename inside acis_v6/data/reports/",
    )
    args = parser.parse_args()

    settings = get_settings()
    logger = configure_logging("WARNING", extra_secrets=(settings.postgres_password.get_secret_value(),))
    sqlite_path = settings.resolved_legacy_sqlite_path()

    sha_before = compute_file_sha256(sqlite_path)
    meta = inspect_sqlite_source(sqlite_path)
    all_villages = _fetch_baramati_villages(sqlite_path)

    if args.only_villages.strip():
        wanted = {v.strip() for v in args.only_villages.split(",") if v.strip()}
        target_villages = [v for v in all_villages if v[0] in wanted]
    else:
        target_villages = all_villages
        if len(target_villages) != 117:
            print(f"ABORT Stage C: Expected 117 Baramati villages, found {len(target_villages)}")
            return 2

    # Pre-verify every village has both Marathi and English names
    for vcode, mr_name, _ in target_villages:
        if not mr_name.strip() or vcode not in BARAMATI_VILLAGE_NAMES:
            print(f"ABORT Stage C: Missing name mapping for village_code={vcode}")
            return 3

    t_start = time.perf_counter()
    manifest_entries: list[dict] = []
    totals = {
        "villages_attempted": len(target_villages),
        "villages_imported": 0,
        "villages_partial": 0,
        "villages_failed": 0,
        "source_parcels": 0,
        "accepted_parcels": 0,
        "newly_imported_parcels": 0,
        "already_existing_parcels": 0,
        "rejected_parcels": 0,
        "hash_conflicts": 0,
        "owners_imported": 0,
    }

    for idx, (vcode, mr_name, giscode) in enumerate(target_villages, start=1):
        en_name = BARAMATI_VILLAGE_NAMES[vcode]
        t_v = time.perf_counter()
        records = list(
            iter_sqlite_features(
                sqlite_path,
                village_code_filter=vcode,
                village_name_en_override=en_name,
                include_owners=True,
            )
        )
        totals["source_parcels"] += len(records)

        try:
            with session_scope() as session:
                rep = ingest_feature_batch(
                    session,
                    meta,
                    records,
                    target_utm_epsg=settings.baramati_utm_epsg,
                )
                if rep.accepted_count + rep.rejected_count != len(records):
                    raise RuntimeError(
                        f"Feature accounting mismatch in {en_name}: "
                        f"{rep.accepted_count}+{rep.rejected_count} != {len(records)}"
                    )
                if rep.hash_conflict_count > 0:
                    raise RuntimeError(
                        f"Hash conflict detected in {en_name}: count={rep.hash_conflict_count}"
                    )

                # Per-village PostGIS sanity check before transaction commits
                v_chk = session.execute(
                    text(
                        """
                        SELECT
                            COUNT(*) FILTER (WHERE NOT ST_IsValid(pgv.geom_wgs84) OR NOT ST_IsValid(pgv.geom_utm)) AS bad_valid,
                            COUNT(*) FILTER (WHERE ST_IsEmpty(pgv.geom_wgs84) OR ST_IsEmpty(pgv.geom_utm)) AS empty_cnt
                        FROM parcel_geometry_versions pgv
                        JOIN parcels p ON pgv.parcel_id = p.parcel_id
                        JOIN villages v ON p.village_id = v.village_id
                        WHERE v.giscode = :giscode AND pgv.stage = 'RAW_BHUNAKSHA'
                        """
                    ),
                    {"giscode": giscode},
                ).mappings().one()
                if int(v_chk["bad_valid"]) != 0 or int(v_chk["empty_cnt"]) != 0:
                    raise RuntimeError(
                        f"PostGIS validation failed pre-commit for {en_name}: {dict(v_chk)}"
                    )

            elapsed_v = time.perf_counter() - t_v
            if rep.status == "IMPORTED":
                totals["villages_imported"] += 1
            elif rep.status == "PARTIAL":
                totals["villages_partial"] += 1
            else:
                totals["villages_failed"] += 1

            totals["accepted_parcels"] += rep.accepted_count
            totals["newly_imported_parcels"] += rep.newly_imported_count
            totals["already_existing_parcels"] += rep.already_existing_count
            totals["rejected_parcels"] += rep.rejected_count
            totals["hash_conflicts"] += rep.hash_conflict_count
            totals["owners_imported"] += rep.owners_imported_count

            manifest_entries.append(
                {
                    "index": idx,
                    "village_code": vcode,
                    "giscode": giscode,
                    "village_name_en": en_name,
                    "village_name_mr": mr_name,
                    "batch_id": str(rep.batch_id),
                    "status": rep.status,
                    "source_parcels": len(records),
                    "accepted": rep.accepted_count,
                    "newly_imported": rep.newly_imported_count,
                    "already_existing": rep.already_existing_count,
                    "rejected": rep.rejected_count,
                    "owners_imported": rep.owners_imported_count,
                    "runtime_sec": round(elapsed_v, 3),
                }
            )
            if rep.status != "IMPORTED" or idx % 15 == 0 or idx == len(target_villages):
                print(
                    f"[{idx:03d}/{len(target_villages):03d}] {en_name:<22} "
                    f"status={rep.status:<8} src={len(records):4d} new={rep.newly_imported_count:4d} "
                    f"exist={rep.already_existing_count:3d} rej={rep.rejected_count:2d} "
                    f"owners+={rep.owners_imported_count:5d} ({elapsed_v:.2f}s)"
                )
        except Exception as exc:
            elapsed_v = time.perf_counter() - t_v
            totals["villages_failed"] += 1
            logger.error("Village %s (%s) rolled back: %s", en_name, vcode, exc)
            manifest_entries.append(
                {
                    "index": idx,
                    "village_code": vcode,
                    "giscode": giscode,
                    "village_name_en": en_name,
                    "village_name_mr": mr_name,
                    "batch_id": None,
                    "status": "FAILED",
                    "source_parcels": len(records),
                    "error": f"{type(exc).__name__}: {exc}",
                    "runtime_sec": round(elapsed_v, 3),
                }
            )
            print(f"[{idx:03d}/{len(target_villages):03d}] {en_name:<22} FAILED (rolled back): {exc}")

    total_elapsed = time.perf_counter() - t_start
    sha_after = compute_file_sha256(sqlite_path)
    sqlite_unchanged = sha_before == sha_after

    manifest_path = settings.reports_dir / args.manifest_name
    manifest_payload = {
        "sqlite_sha256_before": sha_before,
        "sqlite_sha256_after": sha_after,
        "sqlite_unchanged": sqlite_unchanged,
        "total_runtime_sec": round(total_elapsed, 3),
        "totals": totals,
        "villages": manifest_entries,
        "pii_exposed_in_manifest": False,
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== STAGE C MIGRATION SUMMARY ===")
    print(f"Total Runtime (s)   : {total_elapsed:.2f}")
    print(f"SQLite SHA-256 Same : {sqlite_unchanged} ({sha_after})")
    print(f"Villages            : attempted={totals['villages_attempted']}, imported={totals['villages_imported']}, partial={totals['villages_partial']}, failed={totals['villages_failed']}")
    print(f"Parcels             : source={totals['source_parcels']}, accepted={totals['accepted_parcels']}, new={totals['newly_imported_parcels']}, existing={totals['already_existing_parcels']}, rejected={totals['rejected_parcels']}")
    print(f"Owners Imported (+) : {totals['owners_imported']}")
    print(f"Manifest Path       : {manifest_path}")

    if not sqlite_unchanged or totals["villages_failed"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
