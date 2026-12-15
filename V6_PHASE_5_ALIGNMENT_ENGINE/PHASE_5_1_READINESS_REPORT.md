# Phase 5.1 Readiness Report — Environment Setup, Benchmark Archival & GCP / Corridor Ingestion Engine

**Date:** 2026-12-14  
**Prerequisites Verified:** Phase 4 (`4.1–4.9`) complete (`41 / 41` pytest passing; `117 / 117` villages & `51,922` `RAW_BHUNAKSHA` parcels + `307` seams persisted); Phase 5 architecture and asset audit complete.

---

## 1. Proposed Phase 5.1 Implementation Scope

### A. Isolated Environment Preparation (`acis_v6/backend/.venv`)
Add strictly required numerical/imaging dependencies inside `acis_v6/backend/.venv` (leaving legacy `05_AI_Ground_Alignment/.venv` untouched) and update `acis_v6/backend/requirements.txt`:
- `scipy>=1.14,<1.16` (Delaunay triangulation, `cKDTree`, `RBFInterpolator`, sparse `lsqr` for later Phase 5 stages)
- `opencv-python-headless>=4.10,<4.12` (Zhang-Suen thinning, morphological & gradient filters, tile cross-correlation)
- `Pillow>=10.4,<12.0` (RGB/RGBA tile loading without GUI bloat)
- `requests>=2.32,<3.0` (only when user explicitly enables authorized tile downloads; never calling banned `overpass-api.de`)

### B. Canonical Benchmark Archival & Loader (`app/alignment/benchmark_loader.py`)
1. Copy `media_1795669823894_9ab0de4c.kmz` (`66,055` B, `final_gat_mmkh.kmz`) read-only into `acis_v6/data/reference/malegaon_khurd_benchmark.kmz` with recorded `SHA-256` manifest.
2. Parse via `defusedxml` + `shapely.make_valid`, deduplicate Gats `132` & `138`, isolate outlier `Gat 62` (`248.39 m`), and extract deterministic shared-junction correspondence pairs (`PLANAR_RAW` vertex <-> clean MMKH boundary junction) tagged strictly `source='BENCHMARK_KMZ'`, `constraint_tier='SOFT'`, `horizontal_accuracy_m=3.0`.

### C. Stratified GCP & Offline Corridor Ingestion (`app/alignment/gcp_ingestion.py`)
1. Implement idempotent writers into `acis_v6.ground_control_points` (using `FIT`, `VALIDATE`, `AUDIT` deterministic spatial splits + SHA-256 duplicate prevention):
   - QGIS / RTK CSV & GeoJSON GCP importer (with CRM/UTM bounds check, displacement outlier guard, convex-hull & perimeter coverage diagnostics).
   - Offline road/canal vector importer (`.geojson`, `.gpkg`, `.shp`) + `tiles_roads/` vector junction extractor (`source='OSM_INTERSECTION'`, `constraint_tier='SOFT'`).
2. Strictly prohibit writing fabricated GCPs into `RTK_GNSS` or modifying `RAW_BHUNAKSHA`, `PLANAR_RAW`, or `HUMAN_APPROVED`.

### D. Automated Verification Suite (`tests/test_phase5_1_gcp_and_env.py`)
- Verify `scipy`, `cv2`, `PIL`, `requests` compatibility without breaking any existing `41` Phase 3/4 tests.
- Test deterministic `FIT`/`VALIDATE`/`AUDIT` split isolation, convex-hull & perimeter spread warnings, malformed CSV/CRS rejection, idempotent GCP insertion (inside `db_session` rollback isolation), and clean deduplication/quarantine of `malegaon_khurd_benchmark.kmz`.

---

## 2. Database & Code Protection Guarantees

- **Zero schema changes** (live Alembic stays at `0002_phase4_planar_topology`; fresh `pg_dump -Fc` snapshot verified cleanly before touching `acis_v6.ground_control_points`).
- **Zero vertex deformation yet** (no alignment transformations executed in Phase 5.1; purely GCP, benchmark archival, and corridor anchor infrastructure).
- **Zero edits to V4/V5 alignment scripts or `soilpilot_cadastral.sqlite`; zero GitHub push.**

---

## 3. Approval Request

Phase 5 planning and asset inspection are complete. **Do you explicitly approve proceeding with ACIS V6 Phase 5.1 (`Environment Dependencies, Benchmark KMZ Archival & Stratified GCP / Corridor Ingestion Engine`)?**
