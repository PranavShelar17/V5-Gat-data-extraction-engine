# 08 — Module 9: PostGIS Schema Evaluation & Alembic Migration Plan

**Phase Status:** **Design & Review Only — Zero Schema Modifications Applied**

---

## 1. Existing Phase 3 Schema Audit First (`Section 13` Check)

Before proposing new tables, existing tables in `acis_v6` (`alembic = 89a5bd3ca9f4`, `21` core tables) were inspected:

| Existing Phase 3 Table | Current Capabilities | Why Insufficient Alone for Phase 4 | Phase 4 Decision |
|---|---|---|---|
| `planar_vertices` | Has `vertex_id`, `village_id`, `seam_id`, `version_tag`, `orig_pt_utm`, `curr_pt_utm`, `degree`, `is_junction`, `is_seam_vertex` | Lacks `graph_run_id`, deterministic `coord_key` uniqueness per run, and `incident_parcel_count` | **EXTEND non-destructively** (`ADD COLUMN graph_run_id`, `coord_key`, `incident_parcel_count`) |
| `planar_edges` | Has `edge_id`, `village_id`, `start_vertex_id`, `end_vertex_id`, `left_parcel_id`, `right_parcel_id`, `edge_type`, `geom_utm` | Lacks `graph_run_id`, `edge_length_m`, `edge_hash`, `is_dangling`, `component_id`, `source_provenance` | **EXTEND non-destructively** (`ADD COLUMN ...`) |
| `village_seams` | Has `seam_id`, `village_a_id < village_b_id`, `shared_geom_utm`, `overlap_ha`, `mismatch_m`, `has_duplicate_claim`, `reconciliation_status` | Stores 1 coarse summary row per village pair; lacks segment-level gap/overlap geometry & `v5` comparison fields | **REUSE summary** + add `village_seam_segments` child table |
| `validation_results` | Aggregate per-parcel/village counts (`overlap_count`, `gap_count`, `invalid_count`) | No geometry column to visualize exact overlap/gap/sliver shapes, nor diagnostic issue classification | **KEEP for Phase 10 QA**; add `geometry_quality_issues` & `topology_issues` |
| `processing_jobs` / `algorithm_configs` / `audit_logs` | Job UUIDs, config JSONB, immutable audit hashes | **Directly reusable as-is** for Phase 4 run provenance & rollback auditing! | **REUSE AS-IS** |

*Note on Maharashtra Multi-UTM Support:* Existing `SRID=32643` covers Baramati/Pune (`72°–78° E`). For future Eastern Maharashtra districts (`> 78° E`, `EPSG:32644`), new Phase 4 geometry tables will either parameterize `metric_srid` alongside `geom_utm` (`Geometry(srid=0)` generic projected or dual-zone indexed functional views) documented prior to Phase 13 expansion.

---

## 2. Proposed New Phase 4 Entities (6 Non-Destructive Tables, Deferred to Approved Migration)

1. **`planar_graph_runs`** (`run_id` UUID PK, `job_id` FK `processing_jobs`, `village_id` FK nullable, `source_stage` (`'RAW_BHUNAKSHA'`), `metric_epsg`, `snap_tolerance_m` (`0.0`), `algorithm_version`, `run_hash`, `vertex_count`, `edge_count`, `face_count`, `dangling_edge_count`, `component_count`, `status`, `runtime_sec`, `created_at`). Enables deterministic, restartable runs and exact deletion/rollback by `run_id` via `ON DELETE CASCADE`.
2. **`parcel_face_relationships`** (`face_id` BIGSERIAL PK, `graph_run_id` FK, `village_id` FK, `parcel_id` FK nullable, `geom_version_id` FK nullable, `face_role` (`'PARCEL_FACE'`, `'OVERLAP_FACE'`, `'ENCLOSED_GAP_FACE'`), `edge_ids_json` JSONB, `area_sqm`, `perimeter_m`, `geom_utm` GIST). Bridges raw/versioned polygons to planar graph topology cleanly without mutating `RAW_BHUNAKSHA`.
3. **`parcel_adjacencies`** (`adjacency_id` BIGSERIAL PK, `graph_run_id` FK, `parcel_a_id` FK, `parcel_b_id` FK `CHECK (parcel_a_id < parcel_b_id)`, `village_a_id`, `village_b_id`, `adjacency_type` (`'SHARED_EDGE'`, `'VERTEX_TOUCH'`, `'OVERLAP'`), `shared_edge_count`, `shared_boundary_len_m`, `edge_ids_json` JSONB, `is_cross_village` BOOLEAN, UNIQUE `(graph_run_id, parcel_a_id, parcel_b_id, adjacency_type)`).
4. **`geometry_quality_issues`** (`issue_id` BIGSERIAL PK, `run_id` UUID FK, `village_id` FK, `parcel_id` FK nullable, `geom_version_id` FK nullable, `gat_no`, `issue_category`, `severity`, `metric_value`, `diagnostic_msg`, `recommended_action`, `issue_geom_utm` GIST nullable, `review_status`).
5. **`topology_issues`** (`topo_issue_id` BIGSERIAL PK, `graph_run_id` UUID FK, `village_id` FK, `issue_type` (`'INTERNAL_GAP'`, `'GAP_SLIVER'`, `'LARGE_UNCOVERED_GAP'`, `'PARCEL_OVERLAP'`, `'DUPLICATE_COVERAGE'`, `'CROSS_VILLAGE_OVERLAP'`, `'SLIVER_CANDIDATE'`, `'CROSSING_EDGE'`, `'DANGLING_EDGE'`), `affected_parcel_ids` JSONB, `area_sqm`, `perimeter_m`, `compactness`, `minor_width_m`, `severity`, `detection_method`, `issue_geom_utm` GIST, `review_status`).
6. **`village_seam_segments`** (`segment_id` BIGSERIAL PK, `seam_id` FK `village_seams`, `graph_run_id` UUID FK nullable, `segment_type` (`'SHARED_EDGE'`, `'BORDER_GAP'`, `'BORDER_OVERLAP'`, `'DISCONNECTED_SEGMENT'`, `'ENDPOINT_MISMATCH'`, `'DUPLICATE_SEGMENT'`), `length_m`, `overlap_sqm`, `gap_width_m`, `v5_reference_json` JSONB, `geom_utm` GIST, `review_status`).

---

## 3. Safe Reversible Alembic Migration Strategy (`Phase 4.8`)

- Pre-migration `pg_dump -Fc` backup verified before `alembic upgrade head`.
- Zero `DROP COLUMN` or data-destructive changes on existing `states`..`ingestion_rejections` tables; `downgrade()` cleanly drops only the 6 new Phase 4 tables and the 3–6 additive nullable columns on `planar_vertices` / `planar_edges`.
