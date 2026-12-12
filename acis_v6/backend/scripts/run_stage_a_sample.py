"""Stage A Safe Small-Sample Import Script for ACIS V6.

Reads only 15 sample features from the read-only legacy SQLite database,
verifies SHA-256 non-modification, runs explicit CRS/geometry checks, and records
immutable RAW_BHUNAKSHA versions in PostgreSQL/PostGIS (`acis_v6`).
"""

from __future__ import annotations

from pathlib import Path
import sys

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


def main() -> int:
    settings = get_settings()
    logger = configure_logging(settings.log_level, extra_secrets=(settings.postgres_password.get_secret_value(),))
    sqlite_path = settings.resolved_legacy_sqlite_path()

    sha_before = compute_file_sha256(sqlite_path)
    meta = inspect_sqlite_source(sqlite_path)
    sample_records = list(
        iter_sqlite_features(
            sqlite_path,
            taluka_code_filter="13",
            limit=15,
            include_owners=True,
        )
    )

    with session_scope() as session:
        report = ingest_feature_batch(session, meta, sample_records, target_utm_epsg=settings.baramati_utm_epsg)
        village_count = session.execute(select(func.count(Village.village_id))).scalar_one()
        parcel_count = session.execute(select(func.count(Parcel.parcel_id))).scalar_one()
        geom_ver_count = session.execute(select(func.count(ParcelGeometryVersion.geom_version_id))).scalar_one()
        owner_count = session.execute(select(func.count(ParcelOwner.owner_id))).scalar_one()
        valid_postgis = session.execute(
            text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE ST_IsValid(geom_wgs84) AND ST_IsValid(geom_utm)")
        ).scalar_one()

    sha_after = compute_file_sha256(sqlite_path)
    sqlite_untouched = sha_before == sha_after

    print("=== ACIS V6 STAGE A SAMPLE IMPORT REPORT ===")
    print(f"Batch ID            : {report.batch_id}")
    print(f"Status              : {report.status}")
    print(f"Source Format       : {report.source_format} ({report.source_filename})")
    print(f"Source SHA-256 Match: {sqlite_untouched} (read-only preserved)")
    print(f"Sample Features     : total={report.total_features}, accepted={report.accepted_count}, rejected={report.rejected_count}")
    print(f"DB Totals           : villages={village_count}, parcels={parcel_count}, geom_versions={geom_ver_count}, owners_linked={owner_count}")
    print(f"PostGIS Valid Geoms : {valid_postgis} / {geom_ver_count}")
    print(f"JSON Report         : {report.report_path}")
    if not sqlite_untouched:
        logger.error("CRITICAL: Legacy SQLite SHA-256 changed!")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
