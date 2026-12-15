# PostGIS Baseline Persistence Report — ACIS V6 `acis_v6` (`117` Villages & `307` Seams)

**Date:** 2026-12-14  
**Database Target:** PostgreSQL 16 + PostGIS 3.4 (`acis_v6_postgis`, `127.0.0.1:5436`, Alembic revision `0002_phase4_planar_topology`)  
**Persistence Engine:** `acis_v6/backend/app/gis/persistence.py` (`PERSISTENCE_ALGORITHM_VERSION = "v6_phase4_persistence_1.0"`)

---

## 1. Before vs After Database Record Counts & Protection Verification

*(Clean baseline taken before pre-Phase-4.9 execution via `preflight_4_9.py` & `acis_v6_pre_phase4_9_20261214.dump`; note one initial village run [`555` vertices / `835` edges] committed cleanly right prior to canceling aborted script `task-1538`, and was deterministically reused idempotently [`pass1_reused_existing = 1`] when the production batch ran to completion.)*

| Table | Pre-Batch Clean Baseline (`acis_v6`) | Post-Pass 1 (`117` Villages + Seams) | Post-Pass 2 Idempotency Verification | Status / Change |
|---|---:|---:|---:|---|
| `villages` | `117` | `117` | `117` | Protected (unchanged) |
| `parcels` | `51,922` | `51,922` | `51,922` | Protected (unchanged) |
| `parcel_geometry_versions` (Total) | `51,922` | `51,922` | `51,922` | Protected (unchanged) |
| `parcel_geometry_versions` (`RAW_BHUNAKSHA`) | `51,922` | `51,922` | `51,922` | **100% preserved** |
| `parcel_geometry_versions` (`HUMAN_APPROVED`) | **`0`** | **`0`** | **`0`** | **Zero unapproved promotions** |
| `parcel_owners` | `247,866` | `247,866` | `247,866` | Protected (unchanged) |
| `ingestion_batches` | `121` | `121` | `121` | Protected (unchanged) |
| `ingestion_rejections` | `9` | `9` | `9` | Traceable rejections preserved |
| `ground_control_points` | `0` | `0` | `0` | No fabricated GCPs |
| `processing_jobs` | `0` | `118` | `118` | `117` village + `1` seam (`+0` on rerun) |
| `audit_logs` | `0` | `118` | `118` | Complete lineage audit trail |
| `planar_graph_runs` | `0` | `118` | `118` | `117` `VILLAGE` + `1` `TALUKA_SEAMS` (`SUCCEEDED`) |
| `planar_vertices` | `0` | `99,875` | `99,875` | Canonical `PLANAR_RAW`, `0.0 m` shift |
| `planar_edges` | `0` | `151,460` | `151,460` | Unique canonical edges per run |
| `parcel_face_relationships` | `0` | `53,270` | `53,270` | M:N `PARCEL_FACE` / `OVERLAP_FACE` / `ENCLOSED_GAP_FACE` |
| `parcel_adjacencies` | `0` | `116,335` | `116,335` | `parcel_a_id < parcel_b_id`, `0` near-misses |
| `geometry_quality_issues` | `0` | `40,176` | `40,176` | Non-destructive quality flags |
| `topology_issues` | `0` | `3,167` | `3,167` | Gaps, overlaps, corridors & sliver classes |
| `village_seams` | `0` | `307` | `307` | Upserted with V5 forensic comparison |
| `village_seam_segments` | `0` | `12,924` | `12,924` | Full segment & border parcel lineage |

---

## 2. Database Storage Footprint Growth

- **Clean Pre-Batch Database Size:** `170,553,827` bytes (`163 MB`)
- **Post-Batch Database Size:** `506,212,835` bytes (`483 MB`)
- **Total Baseline Storage Growth:** **`+335,659,008` bytes (`+320.11 MiB`)** across all Phase 4 tables & GIST/B-tree indexes (incremental growth vs mid-restart script snapshot `176,108,003` B: `+330,104,832` B).

| Persisted Phase 4 Relation | Storage (`pg_total_relation_size`, Bytes) | ~Size (`MiB`) | Row Count |
|---|---:|---:|---:|
| `planar_edges` | `137,510,912` | `131.14` | `151,460` |
| `parcel_adjacencies` | `54,452,224` | `51.93` | `116,335` |
| `parcel_face_relationships` | `45,744,128` | `43.62` | `53,270` |
| `planar_vertices` | `43,794,432` | `41.77` | `99,875` |
| `geometry_quality_issues` | `36,773,888` | `35.07` | `40,176` |
| `village_seam_segments` | `12,468,224` | `11.89` | `12,924` |
| `topology_issues` | `3,407,872` | `3.25` | `3,167` |
| `village_seams` | `573,440` | `0.55` | `307` |
| `planar_graph_runs` | `196,608` | `0.19` | `118` |

*(Original Phase 3 core relations remained identical to pre-batch byte sizes: `parcel_geometry_versions = 74,399,744` B, `parcel_owners = 61,267,968` B, `parcels = 15,433,728` B.)*

---

## 3. Idempotency, Referential Integrity & Spatial Index Checks

| Integrity Verification Check | Observed Result |
|---|---|
| Full `117`-village + taluka-seam Pass 2 re-verification | **`117 / 117`** villages + `TALUKA_SEAMS` returned `reused_existing = True`, identical `(run_id, run_hash)`, `0` mismatches |
| Post-Pass 2 table row invariance (`post_db.counts == post_pass1_db.counts`) | **`True`** (zero duplicate jobs, runs, vertices, edges, faces, issues, or audit logs) |
| Orphaned foreign-key rows across all Phase 4 tables | **`0`** (`planar_vertices_missing_run=0`, `planar_edges_missing_vertex=0`, `faces_missing_geom_version=0`) |
| Invalid `parcel_a_id >= parcel_b_id` adjacency pairs | **`0`** |
| Duplicate `coord_key` or `edge_hash` within any `graph_run_id` | **`0`** |
| Non-zero `snap_tolerance_m` or non-`SUCCEEDED` graph runs | **`0`** |
| Duplicate `VILLAGE` runs per `village_id` | **`0`** |
| Active GIST spatial indexes verified in `public` | **`17`** (`idx_planar_edges_geom_utm`, `idx_planar_vertices_orig_pt_utm`, `idx_planar_vertices_curr_pt_utm`, `idx_parcel_face_relationships_geom_utm`, `idx_geometry_quality_issues_issue_geom_utm`, `idx_topology_issues_issue_geom_utm`, `idx_village_seams_shared_geom_utm`, `idx_village_seam_segments_geom_utm`, plus Phase 3 indexes) |
| Live PostGIS `&&` spatial bbox query (`Malegaon_Khurd` edges) | **`614` edges returned in `1.79 ms`** |
