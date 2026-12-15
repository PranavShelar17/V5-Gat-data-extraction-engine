# Phase 5.2 Readiness Report — Satellite Imagery Registry, Georeferencing Audit & Registration Diagnostics

**Date:** 2026-12-14  
**Prerequisite Stage:** Phase 5.1 Complete (`46 / 46` pytest passing; `117 / 117` villages & `51,922` `RAW_BHUNAKSHA` intact; `malegaon_khurd_benchmark.kmz` archived & `139` visual correspondences + `685` Pinglewasti road segments persisted)

---

## 1. Verification of Phase 5.2 Target Schema & Local Cache Assets

Existing live PostGIS table `acis_v6.imagery_sources` (`0` rows, indexed by GIST on `footprint_wgs84`) is already deployed in migration `0001`/`0002` with columns:
- `imagery_id`, `provider`, `acquisition_date`, `zoom_level`, `resolution_m`, `footprint_wgs84` (`POLYGON`, `4326`), `tile_uri`, `registration_residual_m`, `created_at`

Offline local caches verified in earlier Phase 5 planning (`01_PHASE_5_ASSET_AND_ENV_AUDIT.md`, `03_IMAGERY_WMS_AND_MULTIDATE_EVIDENCE_DESIGN.md`):
- Google Satellite cache (`data_cache/tiles/`): `143,101` cached tiles (`z18` / `z19`)
- ESRI World Imagery cache (`data_cache/tiles_esri/`): `2,665` cached tiles (`z18` / `z19`)
- BhuNaksha WMS raster cache (`data_cache/wms/`): `467` cached tiles (reserved for Phase 5.3 non-dilated WMS corridor recovery)

---

## 2. Proposed Phase 5.2 Scope (Strictly Registration Audit & Indexing — Zero Warping)

1. **Implement `acis_v6/backend/app/alignment/imagery_registry.py`:**
   - Parse offline cached Web Mercator `(z, x, y)` tile filenames across Google Satellite and ESRI World Imagery without performing unauthorized external tile downloads.
   - Index per-village or per-tile mosaic metadata idempotently into `acis_v6.imagery_sources` (`provider`, `zoom_level`, exact pixel ground sampling distance `resolution_m`, `EPSG:4326` `footprint_wgs84`, local `tile_uri`).
2. **Coordinate Grid & Cross-Provider Registration Verification Gate:**
   - Audit `EPSG:3857` corner-vs-pixel-center formulas (`tile2deg` vs PyProj `EPSG:3857 -> EPSG:32643`) to ensure zero half-pixel or Web-Mercator-to-UTM systematic drift.
   - Compute cross-provider registration offsets (`dx_m`, `dy_m`, normalized cross-correlation confidence) between overlapping Google (`tiles/`) and ESRI (`tiles_esri/`) tiles where both exist (beginning on `Malegaon_Khurd` and `Pinglewasti`), recording measured offset in `imagery_sources.registration_residual_m`.
   - Enforce invariant: **Never shift cadastral boundaries to compensate for satellite provider misregistration.** Flag tiles with high provider disagreement (`> 2.5 m`) prior to Phase 5.3 multi-date evidence extraction.
3. **Operational CLI & Verification Tests (`tests/test_phase5_2_imagery_registry.py`):**
   - Synthetic half-pixel shift recovery test (`cv2.phaseCorrelate` / template normalized cross-correlation within `< 0.5 px`).
   - CRS bounds & footprint read-back checks into `imagery_sources`.
   - Real read-only audit on cached `Malegaon_Khurd` / `Pinglewasti` tiles + full regression check.

---

## 3. Protection Guarantees & Known Risks

- **Zero Schema Migration Needed:** `acis_v6.imagery_sources` already matches Phase 5.2 storage needs; optional batch/audit details use `processing_jobs` and `audit_logs`.
- **Zero Cadastral Geometry Mutation:** `RAW_BHUNAKSHA` (`51,922`), `PLANAR_RAW` (`99,875` vertices), and `HUMAN_APPROVED` (`0`) stay strictly read-only.
- **No Acquisition Date Inside Tile Filenames:** Standard XYZ tile filenames encode `(z, x, y)` rather than capture timestamps (`acquisition_date = NULL` unless supplied by sidecar metadata); Phase 5.2 will distinguish `GOOGLE_SATELLITE_CACHED` vs `ESRI_WORLD_IMAGERY_CACHED` as distinct epoch providers without fabricating dates.
- **Zero GitHub Push / Zero V4/V5 Edits:** Legacy `05_AI_Ground_Alignment` scripts remain unmodified.

---

## 4. Approval Request

Phase 5.1 deliverables are complete, verified (`46 / 46` tests passed), and persisted cleanly with a verified pre-Phase-5.1 backup. **Do you approve proceeding with ACIS V6 Phase 5.2 (`Satellite Imagery Registry & Georeferencing Audit`)?**
