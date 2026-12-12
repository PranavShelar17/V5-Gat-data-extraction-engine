# 06 — Stage B Automated Test & Execution Results

**Test Command:** `acis_v6/backend/.venv/Scripts/pytest.exe -v`  
**Executed:** `2026-12-12` (against isolated ephemeral `acis_v6_test` DB, including newly added idempotent rerun assertion)  
**Result:** **8 / 8 Passed in 2.07 s (0 failures, 0 skipped, 0 warnings)**

---

## 1. Test Case Breakdown

| Test Case | Coverage Verification | Result |
|---|---|---|
| `test_sqlite_read_only_and_zero_byte_rejection` | Active SQLite `?mode=ro` read-only integrity + 0-byte SQLite rejection | **PASSED** |
| `test_version_lineage_immutability_rejections_and_pii_safety` | `RAW_BHUNAKSHA` immutability, **idempotent re-import produces 0 duplicate parcels/owners/versions**, `HUMAN_APPROVED` review guard, zero PII exposure | **PASSED** |
| `test_live_acis_v6_health` | Live `acis_v6` PostgreSQL `16.4`, PostGIS `3.4.3`, `postgis_topology`, `/health/db` | **PASSED** |
| `test_all_tables_and_spatial_indexes_exist` | All `21` schema tables + `alembic_version`, `GIST` partial indexes | **PASSED** |
| `test_constraints_pk_fk_unique_check` | PK/FK/Unique/`CHECK` constraint enforcement | **PASSED** |
| `test_crs_refuses_missing_and_catches_legacy_mismatch` | Missing CRS fails, unit mismatch detection, `4326 <-> 32643` round-trip | **PASSED** |
| `test_geometry_and_identifier_checks` | Null/empty/invalid bowtie rejection, duplicate/missing Gat ID detection | **PASSED** |
| `test_kml_kmz_geojson_and_tiff_readers` | KML, KMZ, GeoJSON, TIFF metadata, GPKG & Shapefile readers | **PASSED** |
