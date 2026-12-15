"""Phase 5.2 Operational CLI: Satellite Imagery Registry & Georeferencing Audit."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text

from app.alignment.benchmark_loader import DEFAULT_ARCHIVE_DIR, ARCHIVE_FILENAME
from app.alignment.gcp_ingestion import _deg2tile
from app.alignment.imagery_registry import (
    DEFAULT_ESRI_TILES_CACHE_DIR,
    DEFAULT_GOOGLE_TILES_CACHE_DIR,
    DEFAULT_WMS_TILES_CACHE_DIR,
    IMAGERY_REGISTRY_VERSION,
    audit_web_mercator_tile_grid,
    register_and_audit_cached_basemaps_all_villages,
    verify_reference_category_separation,
)
from app.core.config import ACIS_V6_ROOT, REPO_ROOT, get_settings
from app.core.logging import configure_logging
from app.database.session import get_engine, session_scope
from app.ingestion.base import compute_file_sha256


def _db_phase5_2_snapshot() -> dict:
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


def _scan_workspace_geotiffs() -> list[str]:
    found: list[str] = []
    for ext in ("*.tif", "*.tiff", "*.jp2", "*.vrt"):
        for p in REPO_ROOT.rglob(ext):
            if ".venv" not in p.parts:
                found.append(str(p))
    return sorted(found)


def _audit_mmkh_legacy_meta_consistency() -> dict:
    meta_path = REPO_ROOT / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "data_cache" / "mmkh_meta.json"
    if not meta_path.exists():
        return {"found": False}
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    b_lon0, b_lat0, b_lon1, b_lat1 = meta["bounds_wgs84"]
    xa, ya = _deg2tile(b_lat1, b_lon0, 18)
    xb, yb = _deg2tile(b_lat0, b_lon1, 18)
    grid = audit_web_mercator_tile_grid(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb), 18, target_metric_epsg=32643)
    return {
        "found": True,
        "mmkh_meta_shape": meta.get("mosaic_shape"),
        "grid_shape": [grid.height_px, grid.width_px],
        "mmkh_meta_tile_bounds_wgs84": meta.get("tile_bounds_wgs84"),
        "grid_bounds_wgs84": list(grid.bounds_wgs84),
        "mmkh_meta_meters_per_pixel": meta.get("meters_per_pixel"),
        "grid_spherical_gsd_m": grid.spherical_gsd_m,
        "grid_utm_gsd_x_m": grid.utm_gsd_x_m,
        "grid_utm_gsd_y_m": grid.utm_gsd_y_m,
        "tile2deg_vs_epsg3857_max_residual_m": grid.tile2deg_vs_epsg3857_max_residual_m,
        "half_pixel_convention_offset_m": grid.half_pixel_convention_offset_m,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="ACIS V6 Phase 5.2 Satellite Imagery Registry & Georeferencing Audit")
    parser.add_argument("--write-report-json", action="store_true", help="Write summary JSON in acis_v6/data/reports/")
    parser.add_argument("--verify-idempotency", action="store_true", help="Re-run benchmark villages to prove zero duplicates")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging("WARNING", extra_secrets=(settings.postgres_password.get_secret_value(),))

    sqlite_sha_before = compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper()
    mmkh_archive_path = DEFAULT_ARCHIVE_DIR / ARCHIVE_FILENAME
    mmkh_sha_before = compute_file_sha256(mmkh_archive_path).upper()
    pre_snap = _db_phase5_2_snapshot()

    workspace_rasters = _scan_workspace_geotiffs()
    wms_count = len(list(DEFAULT_WMS_TILES_CACHE_DIR.glob("*"))) if DEFAULT_WMS_TILES_CACHE_DIR.exists() else 0
    mmkh_grid_check = _audit_mmkh_legacy_meta_consistency()

    with session_scope() as session:
        reg_summary = register_and_audit_cached_basemaps_all_villages(
            session,
            google_cache_dir=DEFAULT_GOOGLE_TILES_CACHE_DIR,
            esri_cache_dir=DEFAULT_ESRI_TILES_CACHE_DIR,
        )

    idemp_summary: dict | None = None
    if args.verify_idempotency:
        with session_scope() as session:
            idemp_summary = register_and_audit_cached_basemaps_all_villages(
                session,
                google_cache_dir=DEFAULT_GOOGLE_TILES_CACHE_DIR,
                esri_cache_dir=DEFAULT_ESRI_TILES_CACHE_DIR,
                village_filter=("Malegaon_Khurd", "Pinglewasti"),
            )

    with session_scope() as session:
        sep_check = verify_reference_category_separation(session)

    post_snap = _db_phase5_2_snapshot()
    sqlite_sha_after = compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper()
    mmkh_sha_after = compute_file_sha256(mmkh_archive_path).upper()

    payload = {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "algorithm_version": IMAGERY_REGISTRY_VERSION,
        "pre_snapshot": pre_snap,
        "post_snapshot": post_snap,
        "workspace_geotiff_files": workspace_rasters,
        "wms_cached_tiles_count_reserved_phase5_3": wms_count,
        "mmkh_grid_formula_audit": mmkh_grid_check,
        "registration_summary": reg_summary,
        "idempotency_probe_mmkh_pinglewasti": idemp_summary,
        "reference_category_separation": sep_check,
        "sqlite_sha256_before": sqlite_sha_before,
        "sqlite_sha256_after": sqlite_sha_after,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "mmkh_archive_sha256_before": mmkh_sha_before,
        "mmkh_archive_sha256_after": mmkh_sha_after,
        "mmkh_archive_unchanged": mmkh_sha_before == mmkh_sha_after,
        "raw_bhunaksha_unchanged": post_snap["raw_bhunaksha"] == pre_snap["raw_bhunaksha"] == 51922,
        "human_approved_unchanged": post_snap["human_approved"] == pre_snap["human_approved"] == 0,
        "gcp_count_unchanged": post_snap["counts"]["ground_control_points"] == pre_snap["counts"]["ground_control_points"] == 139,
        "boundary_evidence_unchanged": post_snap["counts"]["boundary_evidence"] == pre_snap["counts"]["boundary_evidence"] == 685,
    }

    if args.write_report_json:
        rep_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_2_imagery_registry_audit.json"
        rep_path.parent.mkdir(parents=True, exist_ok=True)
        rep_path.write_text(json.dumps(payload, indent=2, default=str, ensure_ascii=False), encoding="utf-8")

    # Compact stdout preview (full details are inside JSON report)
    compact = {k: v for k, v in payload.items() if k != "registration_summary"}
    compact["registration_totals"] = {
        k: v
        for k, v in reg_summary.items()
        if k not in ("cross_provider_registrations", "partial_coverage_entries", "esri_overlap_entries")
    }
    print(json.dumps(compact, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
