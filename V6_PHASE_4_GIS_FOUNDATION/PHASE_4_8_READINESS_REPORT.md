# Phase 4.8 Readiness Report — Modules 8 & 9: PostGIS Migration & Multi-Layer GIS Exporters

**Date:** 2026-12-14  
**Prerequisites:** Phases 4.1–4.7 complete and verified (`34 / 34` pytest passed; `117 / 117` Baramati villages validated read-only across raw quality, planar graph, adjacency, gap/overlap/sliver, and cross-village seams)  
**Target Scope:**
1. Additive, reversible **Alembic migration `0002_phase4_planar_topology`** in `acis_v6` (with mandatory pre-migration `pg_dump -Fc` backup + restore verification).
2. **`acis_v6/backend/app/gis/persistence.py`** — safe idempotent writer persisting Phase 4 outputs linked to `processing_jobs` & `planar_graph_runs`.
3. **`acis_v6/backend/app/gis/exporters.py`** (`Module 8` per `09_GIS_VISUALIZATION_AND_OUTPUT_PLAN.md`) — 10 strictly PII-free GIS audit layers across GeoPackage (`.gpkg`), GeoJSON (`.geojson`), KML/KMZ (`.kml`/`.kmz`), JSON (`.json`), and CSV (`.csv`).

---

## 1. Existing Phase 3 Schema & Migration Plan (`08_POSTGIS_SCHEMA_AND_MIGRATION_PLAN.md`)

1. **Mandatory Pre-Migration Backup Gate:**
   - Create timestamped custom-format `pg_dump -Fc` backup of `acis_v6` (`127.0.0.1:5436`), record SHA-256 checksum & size, and verify readability via `pg_restore --list` before altering schema.
2. **Existing Phase 3 Tables Reused / Non-Destructively Extended:**
   - **Reused as-is:** `processing_jobs`, `algorithm_configs`, `audit_logs`, `village_seams`, `validation_results`.
   - **Extended via additive nullable columns only (zero `DROP` / zero data mutation on `RAW_BHUNAKSHA`):**
     - `planar_vertices`: add `graph_run_id`, `coord_key`, `incident_parcel_count` + index.
     - `planar_edges`: add `graph_run_id`, `edge_length_m`, `edge_hash`, `is_dangling`, `boundary_type`, `component_id`, `source_provenance_json` + index.
3. **6 New Additive Phase 4 Tables (with Foreign Keys, CHECKs, Unique Keys & GIST Spatial Indexes):**
   1. `planar_graph_runs` (`run_id` UUID PK, `job_id`, `village_id`, `source_stage`, `metric_epsg`, `snap_tolerance_m`, `algorithm_version`, `run_hash`, counts, `runtime_sec`, `status`, `created_at`) — enables `ON DELETE CASCADE` clean run rollback.
   2. `parcel_face_relationships` (many-to-many `face_id <-> parcel_id`, `geom_version_id`, `face_role`, `edge_ids_json`, `area_sqm`, `perimeter_m`, `geom_utm` GIST).
   3. `parcel_adjacencies` (`parcel_a_id < parcel_b_id`, `adjacency_type`, `shared_edge_count`, `shared_boundary_len_m`, `edge_ids_json`, `is_cross_village`).
   4. `geometry_quality_issues` (`run_id`, `village_id`, `parcel_id`, `geom_version_id`, `gat_no`, `issue_category`, `severity`, `metric_value`, `diagnostic_msg`, `recommended_action`, `issue_geom_utm` GIST, `review_status`).
   5. `topology_issues` (`graph_run_id`, `village_id`, `issue_type`, `affected_parcel_ids` JSONB, `area_sqm`, `perimeter_m`, `compactness`, `minor_width_m`, `severity`, `detection_method`, `issue_geom_utm` GIST, `review_status`).
   6. `village_seam_segments` (`seam_id` FK `village_seams`, `graph_run_id`, `segment_type`, `length_m`, `overlap_sqm`, `gap_width_m`, `v5_reference_json`, `geom_utm` GIST, `review_status`).
4. **Full Reversibility Test:** Verify `alembic upgrade head` -> `alembic downgrade 89a5bd3ca9f4` -> `alembic upgrade head` preserves `117 / 51,922 / 247,866 / 9` intact!

---

## 2. Multi-Layer GIS Exporter Plan (`app/gis/exporters.py`)

Outputs exclusively to isolated `acis_v6/data/outputs/phase4_review/` (never overwrites original SQLite or V5 deliverables) with strictly **zero PII** (no `holder_name` or `khata_no`):
- **All 10 Layers across GPKG + GeoJSON + KML/KMZ + JSON/CSV:**
  1. `01_raw_parcels`
  2. `02_validated_processing_copies`
  3. `03_shared_vertices`
  4. `04_shared_edges`
  5. `05_parcel_adjacency`
  6. `06_internal_gaps`
  7. `07_overlaps`
  8. `08_sliver_candidates`
  9. `09_village_seams`
  10. `10_geometry_rejections` (reconstructed read-only from `ingestion_rejections` / SQLite WKT excerpts)

---

## 3. Approval Request

Phase 4.7 is complete and verified. **Because Phase 4.8 creates the Alembic schema migration (`0002_phase4_planar_topology`) on live `acis_v6` (after creating a verified `pg_dump` backup), do you explicitly approve proceeding with ACIS V6 Phase 4.8 (`PostGIS Migration, Persistence & GIS Exporters`)?**
