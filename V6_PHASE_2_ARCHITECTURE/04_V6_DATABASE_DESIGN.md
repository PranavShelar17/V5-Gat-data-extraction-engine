# 04 — V6 Logical Database Design (PostgreSQL + PostGIS)

> **Phase 2 Scope Note:** Logical design only. No SQL migrations are executed in Phase 2. Extends the existing blueprint in `10_Documentation/postgis_schema_soilpilot.sql`.

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    states ||--o{ districts : contains
    districts ||--o{ talukas : contains
    talukas ||--o{ villages : contains
    villages ||--o{ parcels : owns
    parcels ||--o{ parcel_owners : "has_7_12_holders"
    parcels ||--o{ parcel_geometry_versions : versions
    villages ||--o{ planar_vertices : hosts
    villages ||--o{ planar_edges : hosts
    planar_edges }o--|| planar_vertices : "start_vertex / end_vertex"
    villages ||--o{ ground_control_points : anchors
    villages ||--o{ boundary_evidence : extracts
    villages ||--o{ village_seams : "village_a / village_b"
    villages ||--o{ processing_jobs : runs
    processing_jobs ||--o{ validation_results : produces
    parcels ||--o{ validation_results : evaluates
    validation_results ||--o{ human_reviews : escalates
    users ||--o{ human_reviews : reviews
    users ||--o{ audit_logs : triggers
```

---

## 2. Core Table Specifications

### A. Administrative & Cadastral Core (**Mandatory V1**)
1. **`states`** (`state_id` PK, `state_code` UNIQUE, `state_name`, `default_utm_epsg` e.g. `32643`).
2. **`districts`** (`district_id` PK, `state_id` FK, `district_code`, `district_name`, UNIQUE `(state_id, district_code)`).
3. **`talukas`** (`taluka_id` PK, `district_id` FK, `taluka_code`, `taluka_name`, `category`, UNIQUE `(district_id, taluka_code)`).
4. **`villages`** (`village_id` PK, `taluka_id` FK, `village_code`, `village_name_mr`, `village_name_en`, `giscode` UNIQUE, `utm_epsg`, `bbox_geom` `GEOMETRY(Polygon, 4326)`, `processing_status`).
5. **`parcels`** (replaces `fields`; `parcel_id` PK, `village_id` FK, `gat_no`, `survey_no`, `plot_id`, `parcel_kind` ENUM(`SQLITE_GAT`, `SPLIT_GAT`, `ROAD`, `CANAL`, `RIVER`, `PUBLIC_UNNUMBERED`), `recorded_area_ha`, `pot_kharaba_ha`, `is_active`, UNIQUE `(village_id, gat_no, parcel_kind, plot_id)`).
6. **`parcel_owners`** (replaces `field_owners`; `owner_id` PK, `parcel_id` FK, `sub_survey_no`, `holder_name`, `khata_no`, `recorded_area`, `pot_kharaba`, `holder_order`, `source_date` — **PII-restricted table**).

### B. Geometry Versioning & Shared Topology (**Mandatory V1**)
7. **`parcel_geometry_versions`**: Never overwrites original geometry!
   - `geom_version_id` (PK), `parcel_id` (FK), `job_id` (FK nullable), `stage` ENUM(`RAW_BHUNAKSHA`, `WMS_RECOVERED`, `PLANAR_RAW`, `CANDIDATE_ALIGNED`, `TOPOLOGY_CORRECTED`, `SEAM_RECONCILED`, `HUMAN_APPROVED`).
   - `geom_wgs84` `GEOMETRY(MultiPolygon, 4326)` (`GIST`), `geom_utm` `GEOMETRY(MultiPolygon, 32643)` (`GIST`).
   - `area_sqm`, `area_change_pct`, `source_authority` (`AUTHORITATIVE_VECTOR`, `RASTER_RECOVERED`, `MANUAL_BENCHMARK`, `AI_ALIGNED`), `source_hash`, `is_current` BOOLEAN, `created_at`.
8. **`planar_vertices`** (`vertex_id` PK, `village_id` FK, `version_tag`, `orig_pt_utm` `GEOMETRY(Point, 32643)`, `curr_pt_utm` `GEOMETRY(Point, 32643)`, `degree` INT, `is_junction` BOOLEAN, `is_seam_vertex` BOOLEAN, `seam_id` FK nullable).
9. **`planar_edges`** (`edge_id` PK, `village_id` FK, `start_vertex_id` FK, `end_vertex_id` FK, `left_parcel_id` FK, `right_parcel_id` FK, `edge_type` (`PARCEL_BOUNDARY`, `ROAD_EDGE`, `CANAL_EDGE`, `VILLAGE_SEAM`), `geom_utm` `GEOMETRY(LineString, 32643)`).

### C. Ground Control, Evidence & Imagery (**Mandatory V1**)
10. **`ground_control_points`**:
    - `gcp_id` (PK), `village_id` (FK), `orig_pt_utm` `GEOMETRY(Point, 32643)`, `target_pt_utm` `GEOMETRY(Point, 32643)`, `source` (`RTK_GNSS`, `SURVEY_RECORD`, `OSM_INTERSECTION`, `QGIS_PIN`, `BENCHMARK_KMZ`), `horizontal_accuracy_m`, `confidence` (`0..1`), `split_role` ENUM(`FIT`, `VALIDATE`, `AUDIT`), `constraint_tier` ENUM(`HARD`, `SOFT`), `collected_by` (FK `users`), `verified_at`.
11. **`imagery_sources`** (`imagery_id` PK, `provider` (`GOOGLE_SAT`, `ESRI_WORLD_IMAGERY`, `SENTINEL_2`, `DRONE_ORTHO`), `acquisition_date`, `zoom_level`, `resolution_m`, `footprint_wgs84` `GEOMETRY(Polygon, 4326)`, `tile_uri`, `registration_residual_m`).
12. **`boundary_evidence`** (`evidence_id` PK, `village_id` FK, `imagery_id` FK, `evidence_class` (`FIELD_BUND`, `ROAD_CORRIDOR`, `CANAL_BANK`, `WALL_CURB`), `geom_utm` `GEOMETRY(LineString, 32643)`, `persistence_score`, `model_version`, `confidence`).

### D. Seams, Jobs, Validation & Governance (**Mandatory V1**)
13. **`village_seams`** (`seam_id` PK, `village_a_id` FK, `village_b_id` FK, `shared_geom_utm` `GEOMETRY(MultiLineString, 32643)`, `overlap_ha`, `mismatch_m`, `has_duplicate_claim` BOOLEAN, `reconciliation_status` (`PENDING`, `RECONCILED`, `CONFLICT_FLAGGED`)).
14. **`processing_jobs`** (`job_id` PK UUID, `scope_type` (`VILLAGE`, `BLOCK`, `TALUKA`), `scope_id`, `algorithm_config_id` FK, `celery_task_id`, `status`, `started_at`, `finished_at`, `runtime_sec`, `error_log`).
15. **`algorithm_configs`** (`config_id` PK, `version_tag`, `model_version`, `params_json` JSONB, `created_at`).
16. **`validation_results`** (`val_id` PK, `job_id` FK, `village_id` FK, `parcel_id` FK nullable, `mean_error_m`, `median_error_m`, `p95_error_m`, `max_error_m`, `indep_check_count`, `overlap_count`, `gap_count`, `invalid_count`, `foldover_count`, `area_change_pct`, `evidence_conf`, `positional_conf`, `validation_status` (`VERIFIED`, `VISUALLY_ALIGNED`, `NEEDS_REVIEW`, `UNRESOLVED`)).
17. **`human_reviews`** (`review_id` PK, `val_id` FK, `parcel_id` FK, `seam_id` FK nullable, `assigned_to` FK `users`, `decision` (`PENDING`, `APPROVED`, `REJECTED`, `GCP_PINNED`), `reviewer_notes`, `reviewed_at`).
18. **`users` & `audit_logs`** (`user_id`, `role`, `action`, `entity_type`, `entity_id`, `before_hash`, `after_hash`, `timestamp`).

---

## 3. Spatial Indexing, Partitioning & Geometry Lifecycle

- **Spatial Indexes:** `GIST` index on every `geom_wgs84`, `geom_utm`, `orig_pt_utm`, `target_pt_utm`, and `shared_geom_utm` column; partial index `WHERE is_current = TRUE` on `parcel_geometry_versions` for fast tile serving (`ST_AsMVT`).
- **Maharashtra Scaling Strategy:** Declarative PostgreSQL range/list partitioning on `parcel_geometry_versions` and `validation_results` by `district_id`, keeping each district partition (`~50k–150k` parcels) hot in shared buffers.
- **Geometry Lifecycle:** `RAW_BHUNAKSHA` (immutable) → `PLANAR_RAW` (shared arcs + thinned WMS) → `CANDIDATE_ALIGNED` (solver output) → `TOPOLOGY_CORRECTED` → `SEAM_RECONCILED` → `HUMAN_APPROVED` (promoted only after QA sign-off).
