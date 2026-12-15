# 02 — Stage C CRS & Geometry Readiness Report

**Audit Date:** 2026-12-14  
**Scope Verified:** All `51,931` Baramati SQLite rows (`taluka_code = '13'`)

---

## 1. Root Cause of the Legacy CRS Warning

Inspection of `soilpilot_cadastral.sqlite` (`fields` table) confirms `100%` of Baramati rows (`51,931 / 51,931`) carry string `'EPSG:32643'` in `source_crs`, while `geometry_wkt_wgs84` actually stores longitude/latitude decimal degrees in **`EPSG:4326`**:
- Verified Baramati geographic envelope: **`lon 74.209918°–74.711504° E`**, **`lat 18.046577°–18.391423° N`** (`0` rows out of Baramati envelope; all `51,931` geometry types = `MultiPolygon`, `0` empty geometries).
- Cause: V5's legacy extraction script projected BhuNaksha UTM Zone 43N geometries into WGS84 (`utm43n_to_latlon`) for KML/SQLite storage while keeping `'EPSG:32643'` as the column default string.

---

## 2. Verification of Warning Deduplication & Coordinate Safeguards

1. **Deduplication Fix Verified (`crs_validator.py` & `pipeline.py`):**
   - Earlier Stage B (`Malegaon_Khurd`) produced `222` unique warning strings (`47 KB`) because polygon `bounds` were embedded in `CrsTransformResult.warning`.
   - Updated `coordinates_match_crs()` (verified by `test_crs_warning_deduplication_in_batch`, `9/9` pytest pass) emits one canonical pattern (`LEGACY_CRS_MISMATCH_DEGREES_IN_PROJECTED`) and aggregates per-batch counts in `summary_json["crs_warning_counts"]`. Genuine coordinate errors raising `CrsValidationError` retain exact bounds for debugging.
2. **Coordinate-Range Defense & Provenance Tracking:**
   - Geographic coordinate plausibility (`72..81.5° E, 15..22.8° N`) is never treated alone as proof of survey accuracy or datum correctness—only as unit disambiguation between degrees (`EPSG:4326`) and projected meters (`EPSG:32643`).
   - During Gate B execution, `ParcelGeometryVersion.metadata_json` will explicitly store both `"declared_crs_raw": "EPSG:32643"` (original SQLite tag) and `"interpreted_crs": "EPSG:4326"` alongside `"file_sha256"`, while `ingestion_batches.detected_crs` retains `'EPSG:32643'` and `geom_wgs84` (`4326`) + `geom_utm` (`32643`) are populated via `pyproj.Transformer(..., always_xy=True)`.
3. **Future Statewide Maharashtra Mandate:**
   - Baramati lies inside UTM Zone 43N (`EPSG:32643`, `72°–78° E`). Eastern Maharashtra districts east of `78° E` require **`EPSG:32644`** (UTM Zone 44N); Stage C remains strictly scoped to Baramati (`EPSG:32643`).
