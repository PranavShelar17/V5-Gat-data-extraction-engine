"""Stage B Complete Village Import Script: Malegaon_Khurd (272500130317870000).

Enforces expected source count verification before writing, read-only SQLite access,
strict PII protection, dual-CRS projection (4326 + 32643), and idempotent re-run safety.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import session_scope
from app.ingestion.base import compute_file_sha256
from app.ingestion.pipeline import ingest_feature_batch
from app.ingestion.sqlite_reader import inspect_sqlite_source, iter_sqlite_features
from app.models.admin_cadastral import Parcel, ParcelOwner, Village
from app.models.geometry_topology import ParcelGeometryVersion

TARGET_VILLAGE_CODE = "272500130317870000"
TARGET_VILLAGE_NAME_EN = "Malegaon_Khurd"
EXPECTED_PARCELS = 222
EXPECTED_OWNERS = 1640


def main() -> int:
    settings = get_settings()
    logger = configure_logging(settings.log_level, extra_secrets=(settings.postgres_password.get_secret_value(),))
    sqlite_path = settings.resolved_legacy_sqlite_path()

    sha_before = compute_file_sha256(sqlite_path)
    meta = inspect_sqlite_source(sqlite_path)
    records = list(
        iter_sqlite_features(
            sqlite_path,
            village_code_filter=TARGET_VILLAGE_CODE,
            village_name_en_override=TARGET_VILLAGE_NAME_EN,
            include_owners=True,
        )
    )
    actual_owners_in_source = sum(len(r.owners) for r in records)

    if len(records) != EXPECTED_PARCELS or actual_owners_in_source != EXPECTED_OWNERS:
        logger.error(
            "ABORT Stage B: Source count mismatch! expected=(%d parcels, %d owners), actual=(%d parcels, %d owners)",
            EXPECTED_PARCELS,
            EXPECTED_OWNERS,
            len(records),
            actual_owners_in_source,
        )
        return 2

    t0 = time.perf_counter()
    with session_scope() as session:
        report = ingest_feature_batch(
            session,
            meta,
            records,
            target_utm_epsg=settings.baramati_utm_epsg,
        )
        mk_village = session.execute(
            select(Village).where(Village.village_code == TARGET_VILLAGE_CODE)
        ).scalar_one()
        mk_parcels = session.execute(
            select(func.count(Parcel.parcel_id)).where(Parcel.village_id == mk_village.village_id)
        ).scalar_one()
        mk_versions = session.execute(
            select(func.count(ParcelGeometryVersion.geom_version_id))
            .join(Parcel, ParcelGeometryVersion.parcel_id == Parcel.parcel_id)
            .where(Parcel.village_id == mk_village.village_id, ParcelGeometryVersion.stage == "RAW_BHUNAKSHA")
        ).scalar_one()
        mk_owners = session.execute(
            select(func.count(ParcelOwner.owner_id))
            .join(Parcel, ParcelOwner.parcel_id == Parcel.parcel_id)
            .where(Parcel.village_id == mk_village.village_id)
        ).scalar_one()

        db_stats = session.execute(
            text(
                """
                SELECT
                    (SELECT COUNT(*) FROM villages) AS total_villages,
                    (SELECT COUNT(*) FROM parcels) AS total_parcels,
                    (SELECT COUNT(*) FROM parcel_geometry_versions) AS total_versions,
                    (SELECT COUNT(*) FROM parcel_owners) AS total_owners,
                    (SELECT COUNT(*) FROM parcel_geometry_versions WHERE NOT ST_IsValid(geom_wgs84) OR NOT ST_IsValid(geom_utm)) AS invalid_geoms,
                    (SELECT COUNT(*) FROM parcel_geometry_versions WHERE ST_IsEmpty(geom_wgs84) OR ST_IsEmpty(geom_utm)) AS empty_geoms,
                    (SELECT COUNT(*) FROM parcel_owners po LEFT JOIN parcels p ON po.parcel_id = p.parcel_id WHERE p.parcel_id IS NULL) AS orphan_owners,
                    (SELECT pg_size_pretty(pg_database_size('acis_v6'))) AS db_size
                """
            )
        ).mappings().one()
    elapsed_sec = time.perf_counter() - t0

    sha_after = compute_file_sha256(sqlite_path)
    sqlite_untouched = sha_before == sha_after

    print("=== ACIS V6 STAGE B COMPLETE VILLAGE IMPORT: MALEGAON_KHURD ===")
    print(f"Batch ID            : {report.batch_id}")
    print(f"Status              : {report.status}")
    print(f"Runtime Seconds     : {elapsed_sec:.3f}")
    print(f"SQLite SHA-256 Same : {sqlite_untouched} ({sha_after})")
    print(f"Malegaon_Khurd Rows : parcels={mk_parcels}, raw_versions={mk_versions}, owners={mk_owners}")
    print(
        f"Global DB Totals    : villages={db_stats['total_villages']}, parcels={db_stats['total_parcels']}, "
        f"versions={db_stats['total_versions']}, owners={db_stats['total_owners']}, db_size={db_stats['db_size']}"
    )
    print(
        f"PostGIS Integrity   : invalid={db_stats['invalid_geoms']}, empty={db_stats['empty_geoms']}, "
        f"orphan_owners={db_stats['orphan_owners']}"
    )
    print(f"JSON Report         : {report.report_path}")
    return 0 if sqlite_untouched else 1


if __name__ == "__main__":
    raise SystemExit(main())
