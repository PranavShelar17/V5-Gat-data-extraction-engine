"""Read-only SQLite cadastral extractor for SoilPilot legacy databases.

STRICT GUARANTEE: Connects strictly using `?mode=ro` URI and rejects 0-byte files.
"""

from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Iterator

from app.ingestion.base import RawFeatureRecord, SourceMetadata, compute_file_sha256, ensure_non_empty_file


def inspect_sqlite_source(sqlite_path: Path) -> SourceMetadata:
    """Inspect legacy SQLite metadata and row counts without modifying anything."""
    size = ensure_non_empty_file(sqlite_path)
    sha256 = compute_file_sha256(sqlite_path)
    uri = f"file:{sqlite_path.resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        ]
        fields_count = conn.execute("SELECT COUNT(*) FROM fields").fetchone()[0] if "fields" in tables else 0
        distinct_crs = (
            conn.execute("SELECT DISTINCT source_crs FROM fields").fetchall() if "fields" in tables else []
        )
        declared_crs = ",".join(str(r[0]) for r in distinct_crs if r[0]) or None
    finally:
        conn.close()

    return SourceMetadata(
        source_path=str(sqlite_path.resolve()),
        source_filename=sqlite_path.name,
        source_format="SQLITE",
        file_size_bytes=size,
        sha256=sha256,
        declared_crs=declared_crs,
        extra_meta={"tables": tables, "fields_row_count": fields_count, "read_only_mode": True},
    )


def iter_sqlite_features(
    sqlite_path: Path,
    taluka_code_filter: str | None = None,
    taluka_name_filter: str | None = None,
    village_code_filter: str | None = None,
    village_name_filter: str | None = None,
    village_name_en_override: str | None = None,
    limit: int | None = None,
    include_owners: bool = True,
) -> Iterator[RawFeatureRecord]:
    """Yield RawFeatureRecord objects cleanly using SQLite read-only mode."""
    ensure_non_empty_file(sqlite_path)
    uri = f"file:{sqlite_path.resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        clauses: list[str] = []
        params: list[object] = []
        if taluka_code_filter:
            clauses.append("TRIM(t.taluka_code) = TRIM(?)")
            params.append(taluka_code_filter)
        if taluka_name_filter:
            clauses.append("LOWER(TRIM(t.taluka_name)) = LOWER(TRIM(?))")
            params.append(taluka_name_filter)
        if village_code_filter:
            clauses.append("TRIM(v.village_code) = TRIM(?)")
            params.append(village_code_filter)
        if village_name_filter:
            clauses.append("LOWER(TRIM(v.village_name)) = LOWER(TRIM(?))")
            params.append(village_name_filter)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        limit_sql = f"LIMIT {int(limit)}" if limit is not None else ""

        sql = f"""
            SELECT
                s.field_id,
                s.gat_no,
                s.survey_no,
                s.plot_id,
                s.recorded_area_ha,
                s.pot_kharaba_ha,
                s.source_crs,
                s.geometry_wkt_wgs84,
                v.village_code,
                v.village_name,
                v.giscode,
                t.taluka_code,
                t.taluka_name,
                d.district_code,
                d.district_name,
                d.state_code,
                d.state_name
            FROM fields s
            JOIN villages v ON s.village_id = v.village_id
            JOIN talukas t ON v.taluka_id = t.taluka_id
            JOIN districts d ON t.district_id = d.district_id
            {where_sql}
            ORDER BY v.village_id, s.field_id
            {limit_sql}
        """

        rows = conn.execute(sql, params).fetchall()
        owner_map: dict[int, list[dict]] = {}
        if include_owners and rows:
            field_ids = [int(r["field_id"]) for r in rows]
            chunk_size = 500
            for start in range(0, len(field_ids), chunk_size):
                chunk = field_ids[start : start + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                o_rows = conn.execute(
                    f"""
                    SELECT field_id, sub_survey_no, holder_name, khata_no, recorded_area, pot_kharaba, holder_order
                    FROM field_owners
                    WHERE field_id IN ({placeholders})
                    ORDER BY holder_order, owner_record_id
                    """,
                    chunk,
                ).fetchall()
                for o in o_rows:
                    owner_map.setdefault(int(o["field_id"]), []).append(
                        {
                            "sub_survey_no": o["sub_survey_no"],
                            "holder_name": o["holder_name"],
                            "khata_no": o["khata_no"],
                            "recorded_area": float(o["recorded_area"]) if o["recorded_area"] is not None else None,
                            "pot_kharaba": float(o["pot_kharaba"]) if o["pot_kharaba"] is not None else None,
                            "holder_order": int(o["holder_order"] or 1),
                        }
                    )

        for r in rows:
            fid = int(r["field_id"])
            yield RawFeatureRecord(
                source_feature_ref=f"sqlite:fields:{fid}",
                village_giscode=str(r["giscode"]),
                village_code=str(r["village_code"]),
                village_name_en=village_name_en_override or str(r["village_name"]),
                village_name_mr=str(r["village_name"]),
                taluka_code=str(r["taluka_code"]),
                taluka_name=str(r["taluka_name"]),
                district_code=str(r["district_code"]),
                district_name=str(r["district_name"]),
                state_code=str(r["state_code"]),
                state_name=str(r["state_name"]),
                gat_no=r["gat_no"],
                survey_no=r["survey_no"],
                plot_id=r["plot_id"],
                parcel_kind="SQLITE_GAT",
                recorded_area_ha=float(r["recorded_area_ha"]) if r["recorded_area_ha"] is not None else None,
                pot_kharaba_ha=float(r["pot_kharaba_ha"]) if r["pot_kharaba_ha"] is not None else None,
                legacy_sqlite_field_id=fid,
                source_crs=str(r["source_crs"] or "EPSG:4326"),
                # SQLite geometry_wkt_wgs84 stores EPSG:4326 degree WKT despite source_crs='EPSG:32643' tag
                legacy_wkt_crs_hint="EPSG:4326",
                raw_geometry=r["geometry_wkt_wgs84"],
                source_authority="AUTHORITATIVE_VECTOR",
                stage="RAW_BHUNAKSHA",
                owners=owner_map.get(fid, []),
            )
    finally:
        conn.close()
