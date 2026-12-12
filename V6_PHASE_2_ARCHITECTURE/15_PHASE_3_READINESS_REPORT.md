# 15 — Phase 3 Readiness Report

## 1. Architecture Decisions Completed in Phase 2

1. **Database Standard:** PostgreSQL 16 + PostGIS 3.4 + `postgis_topology` with immutable `RAW_BHUNAKSHA` and versioned `parcel_geometry_versions` (`04_V6_DATABASE_DESIGN.md`).
2. **Topology-First Paradigm:** Pre-alignment raw-space `SharedPlanarGraph` (`v6_planar_graph.py` upgraded with thinning-based WMS extraction and micro-sliver absorption); permanent retirement of `resolve_locked_overlaps` clipping (`07_TOPOLOGY_AND_SEAM_ENGINE_DESIGN.md`).
3. **Alignment & Seam Paradigm:** Vertex-graph solver combining GCP Delaunay piecewise-affine + local corridor RBF + diffeomorphic Huber vertex snap + simultaneous global `scipy.sparse.linalg.lsqr` seam optimization (`05_V6_ALIGNMENT_ENGINE_ARCHITECTURE.md`, `07_TOPOLOGY_AND_SEAM_ENGINE_DESIGN.md`).
4. **Validation & Status Integrity:** Multi-axis quality scores keeping `geometry_validity` strictly separate from held-out `AUDIT` positional accuracy (`12_V6_QUALITY_AND_ACCEPTANCE_FRAMEWORK.md`).
5. **Application Stack:** FastAPI + Celery/Redis + Next.js/MapLibre GL JS + bounded LangGraph agent orchestration (`08`, `09`, `14`).

---

## 2. Open Technical Decisions (To Resolve Before/At Phase 3 Entry)

1. **PostgreSQL / Docker Host Selection:** Local Windows workstation Docker Desktop vs. dedicated Linux VM/cloud PostGIS instance (`GDAL`/`osgeo` and `torch` are currently absent from the Windows `.venv`).
2. **Offline OSM & Road/Canal Vector Source:** Confirm download/storage of Maharashtra `.osm.pbf` extract (and whether PMGSY/WRD road & canal shapefiles are available) to replace timed-out Overpass APIs and empty ESRI transportation tiles.
3. **Imagery Licensing & Multi-Date Providers:** Decide approved imagery providers for pilot vs. production (Google/ESRI Wayback vs. Sentinel-2/NIC Bhuvan/commercial APIs).
4. **GCP Collection Commitment:** Confirm whether rapid manual GCP pinning (`6–8+` perimeter+interior pins per village) or RTK field survey checkpoints will be executed prior to Phase 12 pilot sign-off.
5. **7/12 Border-Claim Arbitration:** Obtain domain confirmation on the `Jalgaon_KP <-> Sayambachiwadi` (`7.03 Ha`) and `Late <-> Malwadi_Late` (`0.51 Ha`) boundary overlaps.

---

## 3. Required Datasets & Infrastructure Dependencies for Phase 3

- **Existing Data Ready to Migrate:** `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` (`120.35 MB`, `85,386` fields, `364,113` owners) and `final_gat_mmkh.kmz` (to be archived inside the project before Phase 3 ETL).
- **Dependencies to Provision in Phase 3 Environment:** PostgreSQL + PostGIS, Redis, `psycopg`/`asyncpg`, `GeoAlchemy2`, `Alembic`, `GDAL/ogr2ogr` (for indexed GPKG & PBF ingest), `defusedxml`, `FastAPI`, `Celery`.

---

## 4. Phase 3 Entry Criteria

Phase 3 (**Database Foundation & Data Ingestion**) is ready to start once:
1. Target PostgreSQL + PostGIS environment is confirmed/provisioned.
2. `final_gat_mmkh.kmz` is copied into a canonical repository archive path (removing the external `.gemini` user-upload path dependency).
3. Phase 2 architecture documents (`V6_PHASE_2_ARCHITECTURE/`) are reviewed and approved by the project owner.
