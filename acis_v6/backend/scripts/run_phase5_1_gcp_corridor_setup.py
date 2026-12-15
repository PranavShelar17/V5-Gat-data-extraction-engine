"""Phase 5.1 Operational CLI: Benchmark Archival & Stratified GCP / Corridor Ingestion."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text

from app.alignment.benchmark_loader import DEFAULT_ARCHIVE_DIR, DEFAULT_SOURCE_MMKH_KMZ, archive_mmkh_benchmark
from app.alignment.gcp_ingestion import (
    DEFAULT_ROAD_TILES_CACHE_DIR,
    extract_cached_road_tile_corridors,
    ingest_corridor_references,
    ingest_gcp_file,
    ingest_mmkh_benchmark_correspondences,
    summarize_village_gcp_coverage,
)
from app.core.config import ACIS_V6_ROOT, get_settings
from app.core.logging import configure_logging
from app.database.session import get_engine, session_scope
from app.gis.raw_geometry import load_village_raw_parcels
from app.ingestion.base import compute_file_sha256


def _db_phase5_snapshot() -> dict:
    with get_engine().connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        counts = {
            t: int(conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one())
            for t in (
                "villages",
                "parcels",
                "parcel_geometry_versions",
                "ground_control_points",
                "boundary_evidence",
                "imagery_sources",
                "validation_results",
                "ingestion_batches",
                "processing_jobs",
                "audit_logs",
                "planar_graph_runs",
            )
        }
        raw_cnt = int(
            conn.execute(
                text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'RAW_BHUNAKSHA'")
            ).scalar_one()
        )
        app_cnt = int(
            conn.execute(
                text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'HUMAN_APPROVED'")
            ).scalar_one()
        )
    return {"alembic_revision": rev, "counts": counts, "raw_bhunaksha": raw_cnt, "human_approved": app_cnt}


def main() -> int:
    parser = argparse.ArgumentParser(description="ACIS V6 Phase 5.1 GCP, Benchmark & Corridor Ingestion")
    parser.add_argument("--archive-mmkh-only", action="store_true", help="Archive Malegaon_Khurd KMZ without DB writes")
    parser.add_argument("--ingest-mmkh", action="store_true", help="Archive & ingest MMKH BENCHMARK_KMZ correspondences")
    parser.add_argument("--probe-pinglewasti-tiles", action="store_true", help="Run cached road-tile extraction on Pinglewasti")
    parser.add_argument("--gcp-file", type=str, default="", help="Optional CSV/GeoJSON GCP file to ingest")
    parser.add_argument("--corridor-file", type=str, default="", help="Optional GeoJSON/GPKG/SHP corridor file to ingest")
    parser.add_argument("--village-code", type=str, default="", help="Target village_code for --gcp-file / --corridor-file")
    parser.add_argument("--gcp-source", type=str, default="QGIS_PIN", help="Source type for --gcp-file")
    parser.add_argument("--gcp-crs", type=str, default="EPSG:4326", help="Coordinate CRS for --gcp-file")
    parser.add_argument("--corridor-class", type=str, default="ROAD_CORRIDOR", help="Evidence class for --corridor-file")
    parser.add_argument("--write-report-json", action="store_true", help="Write summary JSON in acis_v6/data/reports/")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging("WARNING", extra_secrets=(settings.postgres_password.get_secret_value(),))

    sqlite_sha_before = compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper()
    pre_snap = _db_phase5_snapshot()

    out: dict = {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "pre_snapshot": pre_snap,
        "sqlite_sha256_before": sqlite_sha_before,
        "operations": {},
    }

    if args.archive_mmkh_only:
        arch = archive_mmkh_benchmark(DEFAULT_SOURCE_MMKH_KMZ, DEFAULT_ARCHIVE_DIR)
        out["operations"]["mmkh_archive"] = {
            "archived_kmz_path": str(arch.archived_kmz_path),
            "sha256": arch.sha256,
            "file_size_bytes": arch.file_size_bytes,
            "reused_existing": arch.reused_existing_archive,
        }

    if args.ingest_mmkh:
        with session_scope() as session:
            arch, g1 = ingest_mmkh_benchmark_correspondences(session)
        with session_scope() as session:
            _, g2 = ingest_mmkh_benchmark_correspondences(session)
            cov = summarize_village_gcp_coverage(session, village_code=g1.village_code)
        out["operations"]["mmkh_ingestion"] = {
            "archived_kmz_path": str(arch.archived_kmz_path),
            "manifest_json_path": str(arch.manifest_json_path),
            "sha256": arch.sha256,
            "file_size_bytes": arch.file_size_bytes,
            "placemarks": arch.placemark_count,
            "raw_polygons": arch.raw_polygon_count,
            "unique_gat_names": arch.unique_gat_name_count,
            "invalid_raw_rings": list(arch.invalid_raw_rings),
            "pass1": g1.__dict__,
            "pass2_idempotency": g2.__dict__,
            "coverage": cov.__dict__,
        }

    if args.probe_pinglewasti_tiles:
        with session_scope() as session:
            ds_pw = load_village_raw_parcels(session, village_name_en="Pinglewasti")
            c1 = extract_cached_road_tile_corridors(session, ds_pw, tile_cache_dir=DEFAULT_ROAD_TILES_CACHE_DIR)
        with session_scope() as session:
            ds_pw2 = load_village_raw_parcels(session, village_name_en="Pinglewasti")
            c2 = extract_cached_road_tile_corridors(session, ds_pw2, tile_cache_dir=DEFAULT_ROAD_TILES_CACHE_DIR)
        out["operations"]["pinglewasti_road_tiles"] = {
            "pass1": c1.__dict__,
            "pass2_idempotency": c2.__dict__,
        }

    if args.gcp_file:
        if not args.village_code:
            print("ERROR: --village-code required with --gcp-file")
            return 2
        with session_scope() as session:
            gs = ingest_gcp_file(
                session,
                args.gcp_file,
                village_code=args.village_code,
                default_source_crs=args.gcp_crs,
                default_source=args.gcp_source,
            )
            cov = summarize_village_gcp_coverage(session, village_code=args.village_code)
        out["operations"]["gcp_file_ingestion"] = {"summary": gs.__dict__, "coverage": cov.__dict__}

    if args.corridor_file:
        if not args.village_code:
            print("ERROR: --village-code required with --corridor-file")
            return 3
        with session_scope() as session:
            cs = ingest_corridor_references(
                session,
                args.corridor_file,
                village_code=args.village_code,
                evidence_class=args.corridor_class,
            )
        out["operations"]["corridor_file_ingestion"] = cs.__dict__

    post_snap = _db_phase5_snapshot()
    sqlite_sha_after = compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper()
    out["post_snapshot"] = post_snap
    out["sqlite_sha256_after"] = sqlite_sha_after
    out["sqlite_unchanged"] = sqlite_sha_before == sqlite_sha_after
    out["raw_bhunaksha_unchanged"] = post_snap["raw_bhunaksha"] == pre_snap["raw_bhunaksha"] == 51922
    out["human_approved_unchanged"] = post_snap["human_approved"] == pre_snap["human_approved"] == 0

    if args.write_report_json:
        rep_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_1_gcp_corridor_summary.json"
        rep_path.parent.mkdir(parents=True, exist_ok=True)
        rep_path.write_text(json.dumps(out, indent=2, default=str, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
