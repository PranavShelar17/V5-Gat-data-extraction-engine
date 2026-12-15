# Phase 4.2 Implementation Report — Module 1: Raw Geometry Management

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`18 / 18` pytest passed)** — Stopped cleanly before Phase 4.3  
**Schema & Database Impact:** Zero schema changes (`alembic = 89a5bd3ca9f4`); zero modifications to `RAW_BHUNAKSHA` (`51,922` unchanged)

---

## 1. Module Implemented

- **`acis_v6/backend/app/gis/raw_geometry.py`** (`RAW_GEOMETRY_ALGORITHM_VERSION = "v6_raw_geom_1.0"`):
  - `RawParcelContext` *(frozen)* & `ProcessingGeometryCopy` *(frozen, `copy_id` UUID, `parent_geom_version_id`, `source_hash`, `created_at_utc`, deep-cloned WKB geometries)*
  - `RejectedRawRecord` & `RawVillageDataset`
  - `build_raw_parcel_context()` — enforces Polygon/MultiPolygon type guard (`RawGeometryTypeError`), re-computes `SHA-256(geom_wgs84.wkb)` against `source_hash` (`RawLineageHashError`), and dynamically resolves local UTM projection (`resolve_utm_epsg` -> `32643` vs `32644` with `pyproj` reprojection if `stored_utm_epsg != resolved_metric_epsg`)
  - `load_village_raw_parcels()` & `load_village_rejected_raw_records()` — deterministic read-only PostGIS loader (`ORDER BY p.parcel_id ASC`) surfacing both valid `RAW_BHUNAKSHA` records and traceable ingestion rejections

---

## 2. Automated Verification (`tests/test_phase4_2_raw_geometry.py`)

| Test Case | Verified Scope | Result |
|---|---|---|
| `test_raw_parcel_context_lineage_validation_and_dynamic_reprojection` | `79.10°E` Eastern MH `EPSG:32644` dynamic reprojection, `create_processing_copy()` deep isolation, `RawLineageHashError`, `RawGeometryTypeError` | **PASSED** |
| `test_load_real_baramati_villages_read_only` | Live `acis_v6` load of `Pinglewasti` (`77` verified), `Malegaon_Khurd` (`222` verified, `1051.1771 Ha`), `Naroli` (`191` valid + `1` `Gat 113` `INVALID_GEOMETRY` rejection) | **PASSED** |
| Full `pytest -v` regression (`18` tests total) | Phase 3 (`9`), Phase 4.1 (`7`), Phase 4.2 (`2`) | **`18 / 18 PASSED in 1.87 s`** |
