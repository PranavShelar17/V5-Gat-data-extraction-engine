# Phase 5.1 Implementation Report — Environment, Benchmark Archival & Stratified GCP / Corridor Ingestion

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`46 / 46` pytest passed in `16.42 s`, zero failures/skips/warnings)** — Stopped cleanly before Phase 5.2.  
**Database & Code Protection:** Live `acis_v6` at Alembic `0002_phase4_planar_topology` (zero schema changes); `RAW_BHUNAKSHA == 51,922` unchanged; `HUMAN_APPROVED == 0`; surveyed `RTK_GNSS`/`SURVEY_RECORD` count `== 0`; original [soilpilot_cadastral.sqlite](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite) `SHA-256` unchanged (`1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437`); legacy V4/V5 alignment scripts and legacy `.venv` untouched; zero GitHub pushes.

---

## 1. Pre-Execution Backup Verification

| Artifact / Check | Result |
|---|---|
| Custom-format PostgreSQL backup (`pg_dump -Fc`) | `acis_v6/database/backups/acis_v6_pre_phase5_1_20261214.dump` |
| Backup Size & `SHA-256` | `94,250,515` bytes; `SHA-256 = E5766ACBA654B08B4014D307273B09F58AFE9A6ED6782F52FD6034EF359C2B47` |
| TOC verification (`pg_restore --list`) | Passed (`328` TOC entries) |

---

## 2. Isolated Backend Environment & Dependency Pinning

Installed cleanly **only** inside `acis_v6/backend/.venv` (preserving `numpy == 2.4.6`, `shapely == 2.2.0`, `pyogrio == 0.13.0`, `pyproj == 3.7.2`, and leaving `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/.venv` untouched):

| Package Installed | Version Pinned (`requirements.txt`) | Verification (`pip check`) | Purpose |
|---|---:|---|---|
| `scipy` | `1.17.1` | Pass | Delaunay triangulation, `cKDTree`, sparse `lsqr` (Phase 5.4/5.6) |
| `opencv-python-headless` | `5.1.0.95` | Pass | Road overlay closing, Hough extraction, image/tile checks |
| `pillow` | `13.0.0` | Pass | Cached PNG/JPEG satellite & road tile reading |
| `requests` | `2.34.2` | Pass | Transitive deps: `urllib3 2.8.0`, `charset-normalizer 3.5.3` |

- Exact complete freeze stored in [requirements-lock.txt](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/requirements-lock.txt) alongside [requirements.txt](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/requirements.txt).
- **Deferred / Uninstalled Optional Packages:** `torch`, `onnxruntime`, `osmium`, `pyrosm` (not required for Phase 5.1; deferred until Phase 5.3/6 ML segmentation or `.osm.pbf` ingestion approval).

---

## 3. Modules & CLI Implemented

1. **[benchmark_loader.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/benchmark_loader.py):**
   - `archive_mmkh_benchmark`: Immutable archival with source/archive SHA-256 verification and tamper refusal (`ValueError` on mismatch).
   - `load_clean_mmkh_benchmark`: Read-only parsing (`defusedxml`), WGS84 bounds check -> UTM `32643`, detection of raw invalid polygons (`Gat 17`), multi-part Gat deduplication against `RAW_BHUNAKSHA`, and `> 150 m` outlier isolation (`Gat 62`).
   - `extract_mmkh_junction_correspondences`: Unambiguous `>= 3` shared-Gat topological triple-junction matcher yielding `139` visual `BENCHMARK_KMZ` (`SOFT`) correspondences (`13.13 m` – `124.95 m` non-uniform distortion across `Malegaon_Khurd`).
2. **[gcp_ingestion.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/gcp_ingestion.py):**
   - Enforces `FIT_CONTROL -> FIT`, `VALIDATION_CHECK -> VALIDATE`, `AUDIT_REFERENCE -> AUDIT` role separation (`<= 0.5 m` cross-split collision rejection), epistemic guard (forbids tagging visual/macro sources as `HARD` or survey-verified), coordinate bounds (`EPSG:4326` India / Maharashtra UTM `32643`/`32644` + `2.5 km` village extent check + `<= 500 m` shift bound), idempotency, and audit logging (`processing_jobs`, `ingestion_batches`, `audit_logs`).
   - Implements `ingest_gcp_file` (CSV/GeoJSON), `ingest_mmkh_benchmark_correspondences`, `ingest_corridor_references` (GeoJSON/GPKG/Shapefile vector clip & dedup), `extract_cached_road_tile_corridors` (offline `tiles_roads/` extraction covering both `et` and `gh` PNG tiles), and `summarize_village_gcp_coverage`.
3. **[run_phase5_1_gcp_corridor_setup.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/scripts/run_phase5_1_gcp_corridor_setup.py)** & **[test_phase5_1_gcp_and_env.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_1_gcp_and_env.py)** (summarized in [phase5_1_gcp_corridor_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_1_gcp_corridor_summary.json)).

---

## 4. Automated Test & Integrity Verification

- **`pytest -v acis_v6/backend/tests`:** **`46 / 46 PASSED in 16.42 s`** (`41` Phase 3/4 tests incl. updated surveyed-GCP invariant + `5` new Phase 5.1 tests covering package compatibility, KMZ archive immutability/tamper refusal/outlier handling, CSV/GeoJSON GCP CRS/bounds/duplicate/epistemic/cross-role tests, vector & PNG corridor extraction idempotency, and live persisted MMKH/Pinglewasti checks).
- **Live DB Post-Ingestion Counts (`acis_v6`):** `ground_control_points = 139` (`BENCHMARK_KMZ`, `SOFT`, `0` `RTK_GNSS`), `boundary_evidence = 685` (`Pinglewasti` `ROAD_CORRIDOR`), `RAW_BHUNAKSHA = 51,922`, `HUMAN_APPROVED = 0`, `villages = 117`, `parcels = 51,922`.

