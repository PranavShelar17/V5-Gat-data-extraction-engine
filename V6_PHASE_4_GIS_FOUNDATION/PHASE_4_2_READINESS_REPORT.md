# Phase 4.2 Readiness Report — Raw Geometry Management Module

**Prerequisite:** Phase 4.1 (`16 / 16` tests passed, compatible runtime verified, `acis_v6` untouched)  
**Target Module for Phase 4.2:** `acis_v6/backend/app/gis/raw_geometry.py` (`Module 1` from `02_RAW_GEOMETRY_ENGINE_DESIGN.md`)

---

## 1. Implementation Requirements for Phase 4.2

1. **Read-Only PostGIS Loader (`load_village_raw_parcels`):**
   - Queries `villages`, `parcels`, and `parcel_geometry_versions (stage = 'RAW_BHUNAKSHA', is_current = TRUE)` ordered deterministically by `(village_id, parcel_id)`.
   - Also provides `load_village_rejected_raw_records(village_id)` reading `ingestion_rejections` so rejected raw polygons remain visible in quality audits.
2. **Immutable Processing Copies (`RawParcelContext`):**
   - Returns frozen/immutable processing copies with `parcel_id`, `village_id`, `village_code`, `giscode`, `gat_no`, `parcel_kind`, `geom_version_id`, `source_hash`, `source_crs_original`, `metric_epsg`, `geom_wgs84`, `geom_utm`, `measured_area_sqm`, `perimeter_m`, and `recorded_area_ha`.
   - Verifies integrity hash (`SHA-256(geom_wgs84.wkb) == source_hash`) on load.
3. **Dynamic Projected Metric CRS Support:**
   - Resolves `metric_epsg = resolve_utm_epsg(centroid.x, centroid.y)` (`32643` for Baramati `74°E`; transforms via `pyproj` if a parcel lies outside `32643`, e.g., `32644` for synthetic or future eastern Maharashtra districts `> 78°E`).
4. **Provenance & Timestamp Tracking:**
   - Captures versioned `ProcessingCopyBatch` metadata (`run_timestamp`, `algorithm_version="v6_raw_geom_1.0"`, `source_stage="RAW_BHUNAKSHA"`) strictly in memory/diagnostic reports — never mutating `RAW_BHUNAKSHA`.

---

## 2. Testing Requirements Before Phase 4.2 Closure

1. Unit tests verifying frozen `RawParcelContext` integrity, dynamic reprojection (`EPSG:32643` and synthetic `EPSG:32644`), and explicit error raising if `source_hash` mismatches.
2. Integration read-only tests against real Baramati villages in `acis_v6`: `Pinglewasti` (`77` parcels), `Malegaon_Khurd` (`222` parcels), and `Naroli` (`191` accepted + `1` rejection record loaded cleanly).
3. Regression verification confirming all Phase 3 + 4.1 (`16` tests) + Phase 4.2 tests pass and `RAW_BHUNAKSHA` rows remain unchanged.

---

## 3. Approval Request

Phase 4.1 is complete and verified. **Do you explicitly approve proceeding with Phase 4.2 (`Raw Geometry Management Engine`) implementation?**
