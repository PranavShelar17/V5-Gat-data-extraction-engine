# 01 — V6 Database Schema Review & Entity Mapping
## Step 4: Reconciliation of Phase 2 Design (`04_V6_DATABASE_DESIGN.md`) for Alembic Implementation

**Date:** 2026-12-12  
**Database Name:** `acis_v6` (PostgreSQL 16 + PostGIS 3.4 + `postgis_topology`)  
**Scope:** Logical-to-physical review before writing SQLAlchemy/GeoAlchemy2 models and Alembic migrations.

---

## 1. Phase 2 Reference Verification & Adjustments

Inspecting `V6_PHASE_2_ARCHITECTURE/04_V6_DATABASE_DESIGN.md` identified 18 numbered entity bullets, with three clarifications resolved before implementation:

1. **Bullet 18 Split (`users` + `audit_logs`):** Bullet 18 grouped two distinct tables (`users & audit_logs`). Implementing them as **separate physical tables (`users` and `audit_logs`)** yields **19 core tables** matching the Phase 2 Mermaid ER diagram (`users ||--o{ human_reviews`, `users ||--o{ audit_logs`).
2. **Safe Ingestion Lineage Tables (Added for Phase 3 Section 6):** Phase 3 requires tracking source file checksums, CRS checks, staging outcomes, and **non-silent rejected records**. Rather than overloading `processing_jobs` or discarding bad features silently, we add **`ingestion_batches`** and **`ingestion_rejections`** (linked to `villages` / `users`), bringing the full Phase 3 DDL to **21 clean, normalized tables**.
3. **UTM Zone Support (`32643` + Future Zones):** `04_V6_DATABASE_DESIGN.md` specifies `GEOMETRY(..., 32643)` for `geom_utm` columns across Baramati/Pune District (verified `74.21°–74.71° E` -> UTM Zone 43N). Using `SRID=32643` for `geom_utm` and `SRID=4326` for `geom_wgs84` enforces strict projection discipline via PostGIS typmod while allowing future eastern Maharashtra districts (`EPSG:32644`) via schema configuration or multi-SRID partition views in Phase 13.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    states ||--o{ districts : contains
    districts ||--o{ talukas : contains
    talukas ||--o{ villages : contains
    villages ||--o{ parcels : owns
    parcels ||--o{ parcel_owners : has_7_12_holders
    parcels ||--o{ parcel_geometry_versions : versions
    processing_jobs ||--o{ parcel_geometry_versions : produces
    villages ||--o{ planar_vertices : hosts
    villages ||--o{ planar_edges : hosts
    planar_edges }o--|| planar_vertices : start_end_vertex
    villages ||--o{ ground_control_points : anchors
    villages ||--o{ boundary_evidence : extracts
    imagery_sources ||--o{ boundary_evidence : sources
    villages ||--o{ village_seams : borders_a_or_b
    villages ||--o{ processing_jobs : runs
    algorithm_configs ||--o{ processing_jobs : configures
    processing_jobs ||--o{ validation_results : produces
    parcels ||--o{ validation_results : evaluates
    validation_results ||--o{ human_reviews : escalates
    users ||--o{ human_reviews : reviews
    users ||--o{ ground_control_points : collects
    users ||--o{ audit_logs : triggers
    ingestion_batches ||--o{ ingestion_rejections : logs_rejected
    ingestion_batches ||--o{ parcel_geometry_versions : traces_source
```

---

## 3. Complete Table-by-Table Specification (19 Core + 2 Ingestion Lineage Tables)

### Group A: Administrative & Cadastral Core
| # | Table | Primary Key | Foreign Keys | Unique Constraints | Sensitive / Special Columns |
|---|---|---|---|---|---|
| 1 | `states` | `state_id` (`SERIAL`) | — | `state_code` | `default_utm_epsg` (`NOT NULL DEFAULT 32643`) |
| 2 | `districts` | `district_id` (`SERIAL`) | `state_id -> states` | `(state_id, district_code)` | Supports Maharashtra-wide districts |
| 3 | `talukas` | `taluka_id` (`SERIAL`) | `district_id -> districts` | `(district_id, taluka_code)` | `category` (`Rural`/`Urban`) |
| 4 | `villages` | `village_id` (`SERIAL`) | `taluka_id -> talukas` | `giscode` | `bbox_geom` (`GEOMETRY(Polygon, 4326)` `GIST`), `utm_epsg` (`DEFAULT 32643`) |
| 5 | `parcels` | `parcel_id` (`BIGSERIAL`) | `village_id -> villages` | `(village_id, gat_no, parcel_kind, plot_id_norm)` | `parcel_kind` `CHECK` (`SQLITE_GAT`, `SPLIT_GAT`, `ROAD`, `CANAL`, `RIVER`, `PUBLIC_UNNUMBERED`), `recorded_area_ha`, `pot_kharaba_ha` |
| 6 | `parcel_owners` | `owner_id` (`BIGSERIAL`) | `parcel_id -> parcels` | — | **PII RESTRICTED:** `holder_name`, `khata_no`, `sub_survey_no` — never logged or exposed in ingestion summaries |

### Group B: Versioned Geometry & Shared Planar Topology
| # | Table | Primary Key | Foreign Keys | Geometry Columns (SRID) & Indexes | Critical Rules & Check Constraints |
|---|---|---|---|---|---|
| 7 | `parcel_geometry_versions` | `geom_version_id` (`BIGSERIAL`) | `parcel_id -> parcels`, `job_id -> processing_jobs` (nullable), `batch_id -> ingestion_batches` (nullable) | `geom_wgs84` (`MultiPolygon, 4326`, `GIST`), `geom_utm` (`MultiPolygon, 32643`, `GIST`), partial `GIST` & unique `WHERE is_current = TRUE` | `stage` `CHECK` IN (`RAW_BHUNAKSHA`, `WMS_RECOVERED`, `PLANAR_RAW`, `CANDIDATE_ALIGNED`, `TOPOLOGY_CORRECTED`, `SEAM_RECONCILED`, `HUMAN_APPROVED`); `source_authority` `CHECK` IN (`AUTHORITATIVE_VECTOR`, `RASTER_RECOVERED`, `MANUAL_BENCHMARK`, `RTK_SURVEY`, `AI_ALIGNED`); `version_no >= 1`; `is_valid_geom`; `validation_status`; `review_status` |
| 8 | `planar_vertices` | `vertex_id` (`BIGSERIAL`) | `village_id -> villages`, `seam_id -> village_seams` (nullable) | `orig_pt_utm` (`Point, 32643`, `GIST`), `curr_pt_utm` (`Point, 32643`, `GIST`) | `version_tag`, `degree`, `is_junction`, `is_seam_vertex` |
| 9 | `planar_edges` | `edge_id` (`BIGSERIAL`) | `village_id -> villages`, `start_vertex_id -> planar_vertices`, `end_vertex_id -> planar_vertices`, `left_parcel_id -> parcels`, `right_parcel_id -> parcels` | `geom_utm` (`LineString, 32643`, `GIST`) | `edge_type` `CHECK` IN (`PARCEL_BOUNDARY`, `ROAD_EDGE`, `CANAL_EDGE`, `VILLAGE_SEAM`) |

### Group C: Ground Control, Imagery & Boundary Evidence
| # | Table | Primary Key | Foreign Keys | Geometry Columns (SRID) | Constraints |
|---|---|---|---|---|---|
| 10 | `ground_control_points` | `gcp_id` (`BIGSERIAL`) | `village_id -> villages`, `collected_by -> users` | `orig_pt_utm` (`Point, 32643`), `target_pt_utm` (`Point, 32643`) | `split_role` (`FIT`, `VALIDATE`, `AUDIT`), `constraint_tier` (`HARD`, `SOFT`), `source` (`RTK_GNSS`, `SURVEY_RECORD`, `OSM_INTERSECTION`, `QGIS_PIN`, `BENCHMARK_KMZ`), `confidence BETWEEN 0 AND 1` |
| 11 | `imagery_sources` | `imagery_id` (`BIGSERIAL`) | — | `footprint_wgs84` (`Polygon, 4326`, `GIST`) | `provider`, `acquisition_date`, `zoom_level`, `resolution_m`, `tile_uri`, `registration_residual_m` |
| 12 | `boundary_evidence` | `evidence_id` (`BIGSERIAL`) | `village_id -> villages`, `imagery_id -> imagery_sources` | `geom_utm` (`LineString, 32643`, `GIST`) | `evidence_class`, `persistence_score`, `model_version`, `confidence BETWEEN 0 AND 1` |

### Group D: Seams, Processing, Quality, Governance & Ingestion Lineage
| # | Table | Primary Key | Foreign Keys | Geometry / Special Columns | Constraints |
|---|---|---|---|---|---|
| 13 | `village_seams` | `seam_id` (`BIGSERIAL`) | `village_a_id -> villages`, `village_b_id -> villages` | `shared_geom_utm` (`MultiLineString, 32643`, `GIST`) | `CHECK (village_a_id < village_b_id)`, `UNIQUE (village_a_id, village_b_id)`, `reconciliation_status` (`PENDING`, `RECONCILED`, `CONFLICT_FLAGGED`) |
| 14 | `algorithm_configs` | `config_id` (`SERIAL`) | — | `params_json` (`JSONB`) | `UNIQUE (version_tag, model_version)` |
| 15 | `processing_jobs` | `job_id` (`UUID` PK) | `algorithm_config_id -> algorithm_configs` | `scope_type` (`VILLAGE`, `BLOCK`, `TALUKA`, `INGESTION`), `scope_id`, `celery_task_id`, `status` | `status` (`QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELLED`) |
| 16 | `validation_results` | `val_id` (`BIGSERIAL`) | `job_id -> processing_jobs`, `village_id -> villages`, `parcel_id -> parcels` (nullable) | 8-axis quality columns (`mean_error_m`..`positional_conf`) | `validation_status` (`VERIFIED`, `VISUALLY_ALIGNED`, `NEEDS_REVIEW`, `UNRESOLVED`) |
| 17 | `human_reviews` | `review_id` (`BIGSERIAL`) | `val_id -> validation_results`, `parcel_id -> parcels`, `seam_id -> village_seams` (nullable), `assigned_to -> users` | `decision`, `reviewer_notes`, `reviewed_at` | `decision` (`PENDING`, `APPROVED`, `REJECTED`, `GCP_PINNED`) |
| 18 | `users` | `user_id` (`SERIAL`) | — | `username`, `email`, `password_hash`, `role`, `is_active` | `UNIQUE (username)`, `role` (`viewer`, `operator`, `gis_engineer`, `qa_approver`, `admin`) |
| 19 | `audit_logs` | `audit_id` (`BIGSERIAL`) | `user_id -> users` (nullable) | `action`, `entity_type`, `entity_id`, `before_hash`, `after_hash`, `metadata_json`, `created_at` | Append-only governance log (no PII stored) |
| 20 | `ingestion_batches` | `batch_id` (`UUID` PK) | `initiated_by -> users` (nullable) | `source_path`, `source_format`, `source_sha256`, `detected_crs`, `target_crs`, `total_features`, `accepted_count`, `rejected_count`, `status`, `summary_json` | Non-destructive file provenance & import metrics |
| 21 | `ingestion_rejections` | `rejection_id` (`BIGSERIAL`) | `batch_id -> ingestion_batches` | `source_feature_ref`, `village_ref`, `gat_ref`, `reason_code`, `reason_detail`, `raw_wkt_excerpt` | Guarantees zero silent record drops (PII excluded) |

---

## 4. PII Protection & Data Governance Rules

1. **Strict PII Isolation:** `parcel_owners` (`holder_name`, `khata_no`, `sub_survey_no`) is restricted to authenticated `parcel_owners` inserts only. No owner fields are ever written to `ingestion_batches.summary_json`, `ingestion_rejections`, Python application logs, test reports, or future LLM context.
2. **Non-Overwriting Geometry History:** A candidate version cannot mutate an existing `RAW_BHUNAKSHA` row, and `CANDIDATE_ALIGNED` can never transition to `HUMAN_APPROVED` without a linked `human_reviews` record with `decision = 'APPROVED'` by a `qa_approver` or `admin`.
3. **Uniqueness Note on Split/Public Parcels:** In SQLite `fields`, `(village_id, gat_no)` is unique, whereas V6 also supports `SPLIT_GAT`, `ROAD`, `CANAL`, etc. Normalizing `plot_id` (`plot_id_norm = COALESCE(plot_id, '')` via expression index or `NOT NULL DEFAULT ''`) makes `UNIQUE (village_id, gat_no, parcel_kind, plot_id_norm)` safe even when `plot_id` is empty.
