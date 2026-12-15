# Phase 4.8 Implementation Report — Reversible PostGIS Migration, GIS Persistence & Exporters

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`38 / 38` pytest passed in `15.50 s`, zero warnings; live `acis_v6` migrated cleanly to `0002_phase4_planar_topology`; temporary verification DBs cleaned up)** — Stopped cleanly before Phase 4.9  
**Data & Code Protection:** Zero edits to V4/V5/V6 alignment scripts (`git status` confirms zero legacy V4/V5/V6 edits), zero modifications to `RAW_BHUNAKSHA` (`51,922` unchanged), zero promotions to `HUMAN_APPROVED` (`0`), zero alteration to `soilpilot_cadastral.sqlite`, zero GitHub pushes.

---

## 1. Phase 4.7 Historical Seam-Count Discrepancy Resolution

Before persisting or exporting cross-village seam data, the difference between the Phase 4.7 candidate seam inventory (`307`) and `Baramati_V5_Seam_Validation_Report.csv` (`477` rows) was fully reconciled across all `117` live Baramati villages:

1. **Exact `477 = 307 + 170` Partition:**
   - **`307` pairs (`<= 150.0 m` raw separation in UTM):** Captured completely by Phase 4.7 (`analyze_taluka_seams`), covering **`13 / 13`** failed V5 seams (`1` `RAW_SOURCE_CONFLICT` [`Sayambachiwadi <-> Jalgaon_KP`], `9` `PURE_V5_ALIGNMENT_ARTIFACT`, `3` `MISSING_CORRIDOR_OR_BFS_DRIFT`).
   - **`170` pairs (`171.71 m – 4,208.08 m` apart in raw `SQLITE_GAT`):** **`0`** failed in V5 (`unmatched_any_v5_fail = []`). `169 / 170` had `shared_len_m = 0.0`, `overlap_ha = 0.0`, and `seam_mismatch_m = 0.0`. The remaining `1` pair (`Karanje <-> Khandobachiwadi`, `180.54 m` raw separation) reported V5 `shared_len_m = 157.9 m, seam_mismatch_m = 0.001 m, seam_ok = True` solely because V5 WMS `+P` recovery bridged the intervening river corridor.
2. **Exact Raw Overlap Totals (`13` `OVERLAP_CONFLICT` Pairs within `150.0 m`):**
   - **Grand Total Overlap:** **`66.500343 Ha`**
     - `9` major pre-existing raw overlaps (`> 0.01 Ha`): **`66.500199 Ha`** (`7` `V5_CLIPPING_MASKED_RAW_CONFLICT` totaling `52.0468 Ha` + `2` `RAW_SOURCE_CONFLICT` totaling `14.4535 Ha`).
     - `4` sub-`1 m²` raw micro-overlaps (`<= 0.0001 Ha`): **`0.000144 Ha`** (`Ambi_Khurd <-> Chandgudewadi` `0.8844 m²`, `Ambi_Budruk <-> Jogawadi` `0.3167 m²`, `Ambi_Budruk <-> Morgaon` `0.1298 m²`, `Sonwadi_Supe <-> Undawadi_KP` `0.1084 m²`).

---

## 2. Backup & Isolated Restore Verification

| Verification Check | Result |
|---|---|
| Timestamped custom-format backup | `acis_v6/database/backups/acis_v6_pre_phase4_8_20261214_164503.dump` |
| Backup file size | `32,071,569` bytes (~30.59 MB) |
| Backup `SHA-256` checksum | `67AE5B8C8C8A9369F67FEA2F9B896BD3CE98544C2F96AAC40B9EA7B7FB55DEF1` |
| Archive TOC check (`pg_restore --list`) | Passed (`240` TOC entries) |
| Isolated restore test (`acis_v6_phase4_8_verify`) | `PG_RESTORE_EXIT = 0`; `alembic = 89a5bd3ca9f4`; counts verified (`117 / 51,922 / 51,922 / 247,866 / 9 / 121`) before migrating |

---

## 3. Reversible Alembic Migration (`0002_phase4_planar_topology`)

### Schema Changes Implemented (`acis_v6/backend/app/models/planar_topology_v4.py` & `migrations/versions/0002_phase4_planar_topology_0002_phase4_planar_topology.py`)

- **Six new additive Phase 4 tables (with PKs, FK constraints, CHECKs, UNIQUE constraints, B-tree & GIST spatial indexes):**
  1. `planar_graph_runs` (`run_id` UUID PK, partial unique indexes `uq_planar_runs_idempotent_village` & `uq_planar_runs_idempotent_taluka` enabling safe idempotent re-runs and `ON DELETE CASCADE` run cleanup)
  2. `parcel_face_relationships` (many-to-many `face_index <-> parcel_id`, `geom_version_id`, `face_role`, `geom_utm` GIST `idx_parcel_face_relationships_geom_utm`)
  3. `parcel_adjacencies` (`parcel_a_id < parcel_b_id` check constraint, `adjacency_type`, `shared_boundary_len_m`, `overlap_area_sqm`, `edge_ids_json`)
  4. `geometry_quality_issues` (`issue_category`, `severity`, `source_geom_version_id`, `metric_value`, `diagnostic_msg`, `issue_geom_utm` GIST `idx_geometry_quality_issues_issue_geom_utm`)
  5. `topology_issues` (`issue_domain`, `issue_type`, `affected_parcel_ids_json`, `affected_edge_ids_json`, `affected_face_ids_json`, `area_sqm`, `compactness`, `minor_width_m`, `issue_geom_utm` GIST `idx_topology_issues_issue_geom_utm`)
  6. `village_seam_segments` (`seam_id` FK `village_seams`, `graph_run_id`, `segment_type`, `v5_reference_json`, `geom_utm` GIST `idx_village_seam_segments_geom_utm`)
- **Non-destructive additive nullable extensions:** `planar_vertices` (`graph_run_id`, `coord_key`, `incident_parcel_count`, `is_high_degree_suspect`), `planar_edges` (`graph_run_id`, `edge_length_m`, `edge_hash`, `is_shared`, `is_dangling`, `is_short_suspect`, `boundary_type`, `component_id`, `source_provenance_json`), `village_seams` (`shared_len_m`, `min_separation_m`, `geometric_consistency_status`, `positional_accuracy_status`, `has_ground_control_reference`, `v5_comparison_diagnosis`, `seam_hash`, `metadata_json`).

### Migration & Rollback Verification Results

| Target Database | Sequence Verified | Result |
|---|---|---|
| Restored `acis_v6_phase4_8_verify` | `upgrade head` (`17` GIST) -> `downgrade 89a5bd3ca9f4` (6 tables removed, `117 / 51,922 / 247,866 / 9` intact) -> `upgrade head` | **PASSED (`exit=0`)** |
| Ephemeral pytest `acis_v6_phase4_8_migtest` (`test_isolated_migration_upgrade_and_downgrade_cycle`) | `89a5bd3ca9f4` + sentinel `RAW_BHUNAKSHA` parcel -> `upgrade head` -> `downgrade 89a5bd3ca9f4` (sentinel intact, new cols/tables removed) -> `upgrade head` -> clean drop | **PASSED** |
| Live `acis_v6` | `alembic upgrade head` (`-> 0002_phase4_planar_topology`) | **PASSED (`29` tables, `17` GIST indexes)** |

---

## 4. Idempotent PostGIS Persistence Engine (`acis_v6/backend/app/gis/persistence.py`)

- Implemented `persist_village_phase4_bundle` and `persist_taluka_seams` (`PERSISTENCE_ALGORITHM_VERSION = "v6_phase4_persistence_1.0"`):
  - Enforces `snap_precision_m == 0.0` (refuses non-`NO-MOVE` graphs) and disallows `HUMAN_APPROVED` mutations.
  - Deterministic SHA-256 `run_hash` reuses existing `SUCCEEDED` runs (`reused_existing = True`, zero duplicate writes) and safely cleans up stale `FAILED` runs.
  - Preserves complete lineage (`parcel_id`, `geom_version_id`, `source_hash`, `graph_run_id`, `algorithm_version`) and writes audit entries into `audit_logs` & `processing_jobs`.
- **Real-Data Verification on Isolated Restored Copy `acis_v6_phase4_8_verify` (before cleanup):**
  - Persisted `Malegaon_Khurd` (`v=404, e=614, faces=224, adj=435, q=189, top=17`), `Baramati_Rural` (`v=624, e=964, faces=373, adj=669, q=326, top=36`), `Jalgaon_KP` (`v=636, e=961, faces=335, adj=696, q=275, top=17`), `Sayambachiwadi` (`v=1306, e=1986, faces=701, adj=1715, q=510, top=74`), `Naroli` (`v=365, e=552, faces=198, adj=387, q=176, top=12`), plus 2-pair `persist_taluka_seams` (`segments=72`).
  - Repeat runs returned **`reused_existing=True`** on every village and taluka seam call; GIST bbox query on `planar_edges` returned `2,564` edges; `raw_geom_versions` stayed `51,922`, `human_approved_versions` stayed `0`.

---

## 5. Multi-Format PII-Free GIS Exporters & Read-Back Validator (`acis_v6/backend/app/gis/exporters.py`)

- Implemented `export_village_review_bundle` and `validate_exported_outputs` (`EXPORTER_ALGORITHM_VERSION = "v6_phase4_exporter_1.0"`) writing strictly to `acis_v6/data/outputs/phase4_review/` with zero PII columns (`FORBIDDEN_PII_COLUMNS = {"holder_name", "khata_no"}`):
  - **10 Vector Layers:** `01_raw_parcels`, `02_validated_processing_copies`, `03_shared_vertices`, `04_shared_edges`, `05_parcel_adjacency`, `06_internal_gaps`, `07_overlaps`, `08_sliver_candidates`, `09_village_seams`, `10_geometry_rejections` (reconstructed read-only from `ingestion_rejections` without altering raw sources; mixed-geometry layers use OGR `geometry_type="Unknown"` in `.gpkg` so Point/LineString/Polygon diagnostic shapes store natively in `EPSG:32643`).
  - **Formats Generated per Bundle:** Multi-layer `.gpkg` (`EPSG:32643`), per-layer `.geojson` (`EPSG:4326`), `.kml`, compressed `.kmz`, `_diagnostics.json`, and `_quality_and_topology.csv`.

### Real Review Bundles Exported & Validated (`24 / 24` Read-Back Checks Each)

| Village Bundle | Output Directory | Layer Counts (`01`..`10`) | Read-Back Validation |
|---|---|---|---|
| `Malegaon_Khurd` (`272500130317870000`) | `acis_v6/data/outputs/phase4_review/Malegaon_Khurd_272500130317870000/` | `222, 222, 404, 614, 435, 1, 1, 4, 68, 0` (`1,114,112` B `.gpkg`, `249,607` B `.kmz`) | **`passed=True` (`24/24` checks, `0` failed, `0` PII)** |
| `Naroli` (`272500130317080000`) | `acis_v6/data/outputs/phase4_review/Naroli_272500130317080000/` | `191, 191, 365, 552, 387, 4, 3, 1, 0, 1` (`917,504` B `.gpkg`, `193,527` B `.kmz`) | **`passed=True` (`24/24` checks, `0` failed, `0` PII)** |

---

## 6. Automated Regression Suite & Post-Migration Integrity Comparison

- **Pytest Regression (`pytest -v acis_v6/backend/tests`):** **`38 / 38 PASSED in 15.50 s`** (`0` failures, `0` skipped, `0` warnings), including:
  - Updated `test_database_foundation.py` (`28` app tables + `spatial_ref_sys`, all new GIST indexes, `alembic_rev == "0002_phase4_planar_topology"`).
  - Four new tests in `test_phase4_8_persistence_and_exporters.py`: `test_isolated_migration_upgrade_and_downgrade_cycle`, `test_phase4_persistence_idempotency_fk_and_lineage_protection`, `test_phase4_exporters_and_roundtrip_validation_all_10_layers`, `test_real_malegaon_khurd_and_naroli_export_readback`.
- **Live `acis_v6` Post-Migration vs Pre-Migration Comparison:**

| Metric / Entity | Pre-Migration (`89a5bd3ca9f4`) | Post-Migration (`0002_phase4_planar_topology`) | Status |
|---|---:|---:|---|
| Public Tables (incl. `spatial_ref_sys`) | `23` | `29` (`+6` Phase 4 tables) | Verified |
| GIST Spatial Indexes | `13` | `17` (`+4` Phase 4 GIST indexes) | Verified |
| `villages` | `117` | `117` | Unchanged |
| `parcels` | `51,922` | `51,922` | Unchanged |
| `parcel_geometry_versions` (`RAW_BHUNAKSHA`) | `51,922` | `51,922` | Unchanged |
| `parcel_geometry_versions` (`HUMAN_APPROVED`) | `0` | `0` | Protected |
| `parcel_owners` | `247,866` | `247,866` | Unchanged |
| `ingestion_rejections` | `9` | `9` | Unchanged |
| `ingestion_batches` | `121` | `121` | Unchanged |
| `ground_control_points` | `0` | `0` | Verified |
| `planar_graph_runs` (live `acis_v6`) | `0` | `0` *(deferred to approved Phase 4.9 batch)* | Clean |

- **Original SQLite Integrity (`SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite`):** `126,197,760` bytes, `SHA-256 = 1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437` (unchanged). Temporary databases `acis_v6_phase4_8_verify`, `acis_v6_phase4_8_migtest`, and `acis_v6_test` dropped cleanly after checks.
