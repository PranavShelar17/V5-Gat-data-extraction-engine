# 07 — Testing & Phase 3 Acceptance Report

**Latest Test Run:** `2026-12-12` (`acis_v6/backend/.venv/Scripts/pytest.exe -v`)  
**Result:** **8 / 8 passed in 1.71 s (0 failures, 0 skipped, 0 warnings)**

---

## 1. Automated Test Suite Results (`pytest`)

| Test Function | Category | Verified Behavior | Status |
|---|---|---|---|
| `test_live_acis_v6_health` | Database & API | Live `acis_v6` connection, PostgreSQL `16.4`, PostGIS `3.4.3`, `postgis_topology`, FastAPI `db_health()` | **Tested and passed** |
| `test_all_tables_and_spatial_indexes_exist` | Database | All 21 tables + `alembic_version`, `GIST` partial indexes, revision `89a5bd3ca9f4` | **Tested and passed** |
| `test_constraints_pk_fk_unique_check` | Database | PK, FK, `uq_parcels_identity` duplicate rejection, `ck_parcels_parcel_kind_valid` rejection | **Tested and passed** |
| `test_crs_refuses_missing_and_catches_legacy_mismatch` | Geospatial | Missing CRS fails, degree coords tagged `32643` fail without hint, explicit dual-CRS projection + sub-mm round-trip | **Tested and passed** |
| `test_geometry_and_identifier_checks` | Geospatial | Null/empty/bowtie rejection, duplicate/missing Gat ID detection | **Tested and passed** |
| `test_kml_kmz_geojson_and_tiff_readers` | Ingestion | KML, KMZ, GeoJSON, TIFF metadata, GPKG (`pyogrio`), Shapefile (`pyogrio`) readers | **Tested and passed** |
| `test_sqlite_read_only_and_zero_byte_rejection` | Data Integrity | Rejects `0-byte` SQLite, reads active SQLite via `?mode=ro`, SHA-256 identical before/after | **Tested and passed** |
| `test_version_lineage_immutability_rejections_and_pii_safety` | Data Integrity | `RAW_BHUNAKSHA` preserved on `CANDIDATE_ALIGNED` insert, `HUMAN_APPROVED` blocked without `HumanReview`, non-silent rejections, zero PII in logs/JSON/`repr` | **Tested and passed** |

---

## 2. Phase 3 Section 11 Acceptance Checklist

| Criterion | Evidence | Status |
|---|---|---|
| 1. PostgreSQL running locally | Container `acis_v6_postgis` (`127.0.0.1:5436`, healthy) | **Tested and passed** |
| 2. PostGIS enabled | `postgis 3.4.3`, `postgis_topology 3.4.3`, `uuid-ossp 1.1` | **Tested and passed** |
| 3. Schema matches approved design | All 21 tables + relationships implemented per `01_DATABASE_SCHEMA_REVIEW.md` | **Tested and passed** |
| 4. Migrations work | Alembic `89a5bd3ca9f4` applied cleanly on `acis_v6` & `acis_v6_test` | **Tested and passed** |
| 5. Backups can be created | `pg_dump -Fc` created `acis_v6_stage_a.dump` | **Tested and passed** |
| 6. Restore tested in isolation | Restored to temporary `acis_v6_restore_test` (`15` parcels, `15` versions, `103` owners), then dropped | **Tested and passed** |
| 7. Small geospatial dataset imported | Stage A imported `15` Baramati records (`Anjangaon`) cleanly | **Tested and passed** |
| 8. CRS & geometry validation work | Explicit `pyproj` checks + Shapely validity + dual SRID storage | **Tested and passed** |
| 9. Source lineage preserved | `ingestion_batches` SHA-256 + `source_feature_id` + immutable `RAW_BHUNAKSHA` | **Tested and passed** |
| 10. Original SQLite data untouched | `?mode=ro` verified + identical SHA-256 before/after | **Tested and passed** |
| 11. Automated tests pass | `8 / 8 passed` | **Tested and passed** |
| 12. Documentation complete | All 11 reports in `V6_PHASE_3_DATABASE/` | **Implemented** |
| Stage B (1 full village) & Stage C (117 villages) | Stage B plan prepared; awaiting explicit user approval per Step 12 | **Requires user decision** |
