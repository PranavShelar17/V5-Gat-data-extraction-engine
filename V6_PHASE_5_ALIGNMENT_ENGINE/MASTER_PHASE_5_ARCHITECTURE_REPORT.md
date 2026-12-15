# MASTER PHASE 5 ARCHITECTURE REPORT — Constrained Vertex-Graph Ground Alignment Engine (ACIS V6)

**Date:** 2026-12-14  
**Prerequisite Completed:** Phase 4 Raw GIS Foundation (`117 / 117` Baramati villages, `51,922` `RAW_BHUNAKSHA` parcels, `99,875` `PLANAR_RAW` vertices, `307` seams, `41 / 41` pytest passing).  
**Phase 5 Inspection Status:** **Read-Only Audit & Blueprint Complete** — zero database rows, source files, or legacy scripts modified.

---

## 1. Executive Synthesis & Critical Realities Found

1. **No Additional Database Migrations Needed for Phase 5.1–5.5:** Alembic revision `0002_phase4_planar_topology` already deploys all required tables (`ground_control_points`, `imagery_sources`, `boundary_evidence`, `validation_results`, `algorithm_configs`) and GIST indexes cleanly alongside the `PLANAR_RAW` topology vault.
2. **Legacy Overpass Road API Is Permanently Banned (`overpass-api.de`):** Both cached files in `data_cache/osm/` contain permanent ban messages, and no `.osm.pbf` or PMGSY/WRD shapefile exists on disk yet. Phase 5 replaces live Overpass calls with an **offline corridor importer** (`.osm`/GeoJSON/Shapefile/GPKG) plus vector extraction from cached **`176` ESRI World Transportation (`z17`) tiles**.
3. **Massive Offline Imagery Cache Ready (`145,766` Satellite Tiles):** `143,101` Google Satellite (`z18`/`z19`) and `2,665` ESRI World Imagery tiles (`z18`/`z19`) plus `467` BhuNaksha WMS raster tiles already exist locally on disk and can be registered and cross-checked in PostGIS without blind re-downloading.
4. **`final_gat_mmkh.kmz` Requires Archival Normalization:** Currently resides outside the project tree (`66,055` B user brain attachment). Phase 5.1 archives a checksummed copy cleanly inside `acis_v6/data/reference/` and partitions clean junctions deterministically into `FIT` / `VALIDATE` / `AUDIT` (`BENCHMARK_KMZ`, `SOFT`).
5. **Solver & Environment Upgrades Identified:** `acis_v6/backend/.venv` requires `scipy`, `opencv-python-headless`, `Pillow`, and `requests` cleanly added before Phase 5.1–5.4. Algorithmic fixes directly replace `v6_alignment_solver.py`'s post-hoc overlap rollback (which collapsed `Pinglewasti` fine snapping to `0.0 m`) with **per-iteration diffeomorphic edge-barrier line search** + **post-convergence straightening** (`1.25 m`).
6. **Conflict Quarantine Guard:** The **`227` internal duplicate Gats** (`Dorlewadi`, `Pandare`, `Undawadi_KP`) and **`13` inter-village overlap conflicts (`66.500343 Ha`)** identified in Phase 4.9 remain frozen (`CONFLICT_FLAGGED`) from joint seam merging until human/7-12 adjudication.

---

## 2. Package & Dataflow Architecture (`acis_v6/backend/app/alignment/`)

- `benchmark_loader.py` — Clean canonical parser & deduplicator for `malegaon_khurd_benchmark.kmz` (`defusedxml`, outlier isolation).
- `gcp_ingestion.py` — Stratified `FIT` / `VALIDATE` / `AUDIT` importer (`QGIS` CSV/GeoJSON, `RTK_GNSS`, `BENCHMARK_KMZ`, offline corridors + convex-hull quality diagnostics).
- `imagery_registry.py` — Cached tile footprint indexer (`imagery_sources`) + cross-provider registration residual checker.
- `boundary_evidence.py` — Multi-date persistence + `ExG`/HSV shadow masking + non-dilated WMS thinning (`WMS_RECOVERED` + `boundary_evidence`).
- `vertex_solver.py` — Adaptive transform + corridor RBF + diffeomorphic barrier-guarded `Huber` vertex solver outputting `CANDIDATE_ALIGNED`.
- `seam_solver.py` — Regional `lsqr` shared-seam optimizer honoring conflict quarantine.
- `validator.py` — Strict zero-leakage 8-axis `validation_results` scorer (`VERIFIED` vs `VISUALLY_ALIGNED` vs `NEEDS_REVIEW` vs `UNRESOLVED`).

---

## 3. Documents Created in `V6_PHASE_5_ALIGNMENT_ENGINE/`

1. [01_PHASE_5_ASSET_AND_ENV_AUDIT.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/01_PHASE_5_ASSET_AND_ENV_AUDIT.md)
2. [02_GCP_AND_CORRIDOR_ANCHOR_STRATEGY.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/02_GCP_AND_CORRIDOR_ANCHOR_STRATEGY.md)
3. [03_IMAGERY_WMS_AND_MULTIDATE_EVIDENCE_DESIGN.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/03_IMAGERY_WMS_AND_MULTIDATE_EVIDENCE_DESIGN.md)
4. [04_CONSTRAINED_VERTEX_ALIGNMENT_SOLVER_DESIGN.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/04_CONSTRAINED_VERTEX_ALIGNMENT_SOLVER_DESIGN.md)
5. [05_VALIDATION_AND_CALIBRATION_BENCHMARK_DESIGN.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/05_VALIDATION_AND_CALIBRATION_BENCHMARK_DESIGN.md)
6. [06_PHASE_5_IMPLEMENTATION_ROADMAP.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/06_PHASE_5_IMPLEMENTATION_ROADMAP.md)
7. [MASTER_PHASE_5_ARCHITECTURE_REPORT.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/MASTER_PHASE_5_ARCHITECTURE_REPORT.md)
8. [PHASE_5_1_READINESS_REPORT.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_5_ALIGNMENT_ENGINE/PHASE_5_1_READINESS_REPORT.md)
