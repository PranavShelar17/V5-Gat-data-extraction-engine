# Phase 5.2 Implementation Report — Satellite Imagery Registry & Georeferencing Audit

**Date:** 2026-12-15  
**Stage Status:** Complete (Stopped at Phase 5.2 Gate — waiting for explicit user approval before Phase 5.3)  
**Alembic Schema Revision:** `0002_phase4_planar_topology` (Zero database migrations performed)  
**Test Suite Result:** `51 passed` (`0` failed, `0` skipped)

---

## 1. Pre-Execution Database Backup & Data Protection Verification

Before writing into `acis_v6.imagery_sources`, a dedicated custom-format backup was captured and verified:

- **Backup File:** `acis_v6/database/backups/acis_v6_pre_phase5_2_20261215.dump`
- **File Size:** `94,281,918` bytes
- **SHA-256:** `1020548B3C3C0D794CC5DF410733C4F3C1DA9430482AF1118F253E138C729058`
- **TOC Verification (`pg_restore --list`):** Exit code `0`, `328` TOC lines verified

### Protected Baseline State Comparison (Before vs After Phase 5.2)

| Verification Target | Pre-Phase 5.2 | Post-Phase 5.2 | Status |
|---|---:|---:|---|
| `alembic_version` | `0002_phase4_planar_topology` | `0002_phase4_planar_topology` | Unchanged |
| `villages` / `parcels` | `117` / `51,922` | `117` / `51,922` | Preserved |
| `parcel_geometry_versions` (`RAW_BHUNAKSHA`) | `51,922` | `51,922` | Preserved (`0` edits) |
| `parcel_geometry_versions` (`HUMAN_APPROVED`) | `0` | `0` | Preserved (`0` approvals) |
| `ground_control_points` (`RTK_GNSS` / `SURVEY_RECORD`) | `0` | `0` | Zero fabricated survey GCPs |
| `ground_control_points` (`BENCHMARK_KMZ`, `SOFT`) | `139` | `139` | Preserved (`FIT:86 / VALIDATE:28 / AUDIT:25`) |
| `boundary_evidence` (`ROAD_CORRIDOR`, `Pinglewasti`) | `685` | `685` | Preserved |
| `imagery_sources` | `0` | **`243`** | Idempotent Phase 5.2 registry |
| `validation_results` | `0` | `0` | Reserved for Phase 5.5 |
| `ingestion_batches` | `122` | `122` | Preserved |
| `processing_jobs` | `122` | `372` | `+243` Pass-1 + `+7` Pass-2 idempotency checks |
| `audit_logs` | `122` | `372` | `+250` `PHASE5_IMAGERY_REGISTRY_AUDIT` entries |
| `planar_graph_runs` | `118` | `118` | Preserved |
| `soilpilot_cadastral.sqlite` SHA-256 | `1BD15DCCF1...75DDB437` | `1BD15DCCF1...75DDB437` | `sqlite_unchanged = true` |
| `malegaon_khurd_benchmark.kmz` SHA-256 | `9DCA782EF1...294E0B60` | `9DCA782EF1...294E0B60` | `mmkh_archive_unchanged = true` |

---

## 2. Implemented Architecture & Modules

1. **[imagery_registry.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/imagery_registry.py)** (`IMAGERY_REGISTRY_VERSION = "v6_phase5_imagery_registry_1.0"`, exported via [__init__.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/__init__.py)):
   - `scan_xyz_tile_cache()` — Single-pass offline XYZ tile indexer reading `(prefix)_(z)_(x)_(y).(jpg|png)` files without external downloads.
   - `audit_web_mercator_tile_grid()` — Audits Slippy Tile `tile2deg` / `deg2tile` geometry directly against PyProj `EPSG:3857 -> EPSG:4326` and `EPSG:3857 -> EPSG:32643`, recording spherical GSD, ellipsoidal UTM X/Y GSD, projection residual, and half-pixel convention offset.
   - `audit_geotiff_imagery()` — Non-destructive GeoTIFF/TIFF audit extending [vector_readers.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/ingestion/vector_readers.py) (`read_tiff_metadata`) to parse `GeoKeyDirectoryTag` (`34735`), `ModelPixelScaleTag` (`33550`), `ModelTiepointTag` (`33922`), `ModelTransformationTag` (`34264`), `RPCCoefficientTag` (`50844` + `.rpb`/`.rpc` sidecars), `.tfw`/`.tifw` worldfiles, `.prj`, `GDAL_NODATA` (`42113`), `DateTime`, `.meta.json` sidecars, NoData pixel percentages, and SHA-256 checksums while failing cleanly (`FAIL_GEOREF` / `ValueError`) on ungeoreferenced or unsupported rasters (`.jp2`, etc.).
   - `audit_cached_tile_mosaic_for_village()` & `register_and_audit_cached_basemaps_all_villages()` — Computes buffered (`240 m`) village tile grids, exact union intersection coverage %, JPEG integrity & artifact scans, deterministic manifest SHA-256 hashes, and explicit missing-metadata flags.
   - `compute_tile_pair_phase_shift()` & `measure_cross_provider_registration()` — Uses Sobel-magnitude normalized `cv2.phaseCorrelate` with a 2D Hanning window (`min_laplacian_var = 20.0`, `min_response = 0.08`, `max_shift_px = 40.0`) on overlapping `(x, y)` Google vs ESRI tiles without mutating images or cadastral vectors.
   - `register_imagery_asset()` & `verify_reference_category_separation()` — Idempotent writers into `imagery_sources` + full structured JSON logging into `audit_logs` (`PHASE5_IMAGERY_REGISTRY_AUDIT`) and `processing_jobs`, plus strict verification isolating imagery from `RTK_GNSS`, `BENCHMARK_KMZ`, `OSM_INTERSECTION`, `QGIS_PIN`, and `RAW_BHUNAKSHA`.
2. **[run_phase5_2_imagery_audit.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/scripts/run_phase5_2_imagery_audit.py)** — Operational CLI writing [phase5_2_imagery_registry_audit.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_2_imagery_registry_audit.json).

---

## 3. Automated Testing Verification (`test_phase5_2_imagery_registry.py`)

Added `5` comprehensive tests in [test_phase5_2_imagery_registry.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_2_imagery_registry.py) and ran the entire repository suite (`pytest -v acis_v6\backend\tests`):
1. `test_geotiff_metadata_crs_gsd_rpc_nodata_and_checksum` — Verifies GeoTIFF affine, `EPSG:4326`/`EPSG:32643` rotated transform, `.rpb` RPC flag, `GDAL_NODATA` (`6.25%`), SHA-256 sensitivity, missing metadata flags, `FAIL_GEOREF` on raw TIFF, and unsupported `.jp2` `ValueError`.
2. `test_web_mercator_tile_grid_validation_and_mmkh_formula` — Verifies Web Mercator `tile2deg` vs `EPSG:3857` `< 1e-4 m` residual and matches `mmkh_meta.json` (`0.567446 m/px`).
3. `test_tile_nodata_corrupt_artifact_and_partial_coverage_checks` — Verifies zero-byte/corrupt byte detection, black/white solid tile flags, partial coverage %, and zero fabricated cloud/date metadata (`None`).
4. `test_cross_provider_phase_shift_recovery` — Recovers exact injected `(+4.0 px, -3.0 px)` translation within `< 0.35 px` via Sobel + Hanning FFT phase correlation.
5. `test_live_persisted_imagery_registry_and_reference_separation` — Verifies all `243` live DB `imagery_sources` rows (`117/117` Google `z18`), zero fabricated dates on XYZ tiles (`0`), `0` RTK GCPs, `51,922` `RAW_BHUNAKSHA`, `0` `HUMAN_APPROVED`, and untouched archive/SQLite checksums.

- **Full Suite Result:** `51 passed` (`46` Phase 3/4/5.1 + `5` Phase 5.2), `0` failed, `0` skipped.
