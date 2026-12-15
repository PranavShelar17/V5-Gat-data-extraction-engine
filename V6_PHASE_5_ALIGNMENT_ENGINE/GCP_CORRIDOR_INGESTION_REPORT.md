# Stratified GCP & Corridor Ingestion Report (Phase 5.1)

**Date:** 2026-12-14  
**Module:** [gcp_ingestion.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/gcp_ingestion.py) (`GCP_INGESTION_VERSION = "v6_phase5_gcp_corridor_ingestion_1.0"`)  
**Summary Artifact:** [phase5_1_gcp_corridor_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_1_gcp_corridor_summary.json)

---

## 1. Engine Architecture & Safety Rules Implemented

### A. Epistemic & Role Isolation (`ground_control_points`)
1. **Strict Semantic Split Mapping (`map_semantic_split_role`):**
   - `FIT_CONTROL` -> PostgreSQL `split_role = 'FIT'` (fitting/calibration)
   - `VALIDATION_CHECK` -> PostgreSQL `split_role = 'VALIDATE'` (holdout error measurement)
   - `AUDIT_REFERENCE` -> PostgreSQL `split_role = 'AUDIT'` (historical comparison / blind gate)
2. **Cross-Role Leakage Guard (`_ingest_validated_gcp_candidates`):**
   - Any point whose `orig_pt_utm` OR `target_pt_utm` lies within `<= 0.5 m` of an existing or in-batch GCP with a different `split_role` is rejected (`cross_role_conflict_count += 1`) before DB insertion.
3. **Epistemic Source Guards:**
   - Allowed DB sources: `RTK_GNSS`, `SURVEY_RECORD`, `OSM_INTERSECTION`, `QGIS_PIN`, `BENCHMARK_KMZ`.
   - Raises `ValueError` if `BENCHMARK_KMZ` or `OSM_INTERSECTION` attempts `constraint_tier = 'HARD'` or `is_survey_verified = True`, or if `QGIS_PIN` claims `is_survey_verified = True`.
   - `verified_at` is populated **only** when `source in {'RTK_GNSS', 'SURVEY_RECORD'}` AND verification is explicitly confirmed.
4. **Coordinate, Domain & Displacement Validation (`_normalize_crs_coords`):**
   - Refuses non-finite coordinates, unsupported CRS strings, WGS84 outside India bounds `[68..90, 6..36]`, UTM outside Maharashtra bounds `[100000..900000, 1500000..2600000]`, coordinates outside the village's `2,500 m` buffered UTM bbox, invalid `horizontal_accuracy_m` (`<= 0` or `> 100 m`), and shifts exceeding `max_displacement_m = 500.0 m`.

---

## 2. Offline Vector Corridor & Cached Road-Tile Ingestion (`boundary_evidence`)

1. **Vector File Importer (`ingest_corridor_references`):**
   - Reads `.geojson`, `.gpkg`, or `.shp` strictly requiring non-empty CRS metadata (`pyogrio.read_info`).
   - Reprojects into the village's resolved metric UTM EPSG (`32643`), clips to a `250.0 m` buffered village bbox, explodes `LineString` segments `>= 2.0 m`, and deduplicates idempotently via `SHA-256(ST_AsBinary(geom_utm, 'NDR'))`.
   - Supported evidence classes: `ROAD_CORRIDOR`, `CANAL_BANK`, `RIVER_BANK`, `WALL_CURB`, `FIELD_BUND`.
2. **Cached Tile Extractor (`extract_cached_road_tile_corridors`):**
   - Zero network calls (`overpass-api.de` never called); operates exclusively on `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/data_cache/tiles_roads/`.
   - Uses Web Mercator `z17` PNG RGBA masks (`alpha > 60`), `5×5` elliptical morphological close, `cv2.HoughLinesP`, and `min_segment_length_m = 30.0` to suppress short place-label strokes inside Google `gh_17_*.png` tiles.

---

## 3. Live Persisted Ingestion & Idempotency Results

### A. Malegaon_Khurd `BENCHMARK_KMZ` Correspondences (`village_id = 2`)

| Metric | Pass 1 (Initial Import) | Pass 2 (Idempotency Re-run) |
|---|---:|---:|
| `total_candidates` | `139` | `139` |
| `accepted_count` | **`139`** | **`0`** |
| `duplicate_skipped_count` | `0` | **`139`** |
| `cross_role_conflict_count` | `0` | `0` |
| `invalid_rejected_count` | `0` | `0` |
| `role_counts` | `FIT_CONTROL: 86`, `VALIDATION_CHECK: 28`, `AUDIT_REFERENCE: 25` | All `0` |
| `tier_counts` | `HARD: 0`, `SOFT: 139` | `HARD: 0`, `SOFT: 0` |
| `survey_grade_count` / `has_survey_verification` | `0` / `false` | `0` / `false` |
| `job_id` | `9fd6c457-ae09-46a4-96f6-6c76631b344d` | `e636dc6f-de93-43bd-bc6d-de7a93f99fb8` |

### B. Pinglewasti Cached Road-Tile Probe (`village_id = 92`, `village_code = 272500130317970000`)

Direct tile inspection across `data_cache/tiles_roads/`:
- `et_17_*.png` (ESRI Transportation): **`88` tiles, `0` non-empty** (transparent blank tiles).
- `gh_17_*.png` (Google Road Overlay): **`88` tiles, `36` non-empty**.

| Metric | Pass 1 (Initial Extraction) | Pass 2 (Idempotency Re-run) |
|---|---:|---:|
| `evidence_class` | `ROAD_CORRIDOR` | `ROAD_CORRIDOR` |
| `source_label` | `cached_gh_z17 (36/176 tiles)` | `cached_gh_z17 (36/176 tiles)` |
| `source_sha256` | `dfedd1f4a4ef979f79e984dbd4cbf022df82d62f3a61bedff2d31d92f0dca9b3` | Same |
| `segments_inserted` | **`685`** | **`0`** |
| `duplicate_skipped_count` | `0` | **`685`** |
| `total_length_m` | **`49,410.145 m`** | `0.0 m` |
| `model_version` / `confidence` | `cached_road_tile_z17_v1` / `0.6500` | Unchanged |
| `job_id` | `b159e014-ea3c-4a78-98dc-8e2eeea5dc86` | `d6c41eac-d42a-4cd3-b33a-a39486ca3266` |

---

## 4. Synthetic & Live Automated Test Coverage (`test_phase5_1_gcp_and_env.py`)

All 5 Phase 5.1 tests passed inside `46 / 46`:
1. `test_phase5_1_environment_dependencies_compatible` — Validates `numpy`, `scipy.spatial.Delaunay`, `scipy.sparse.linalg.lsqr`, `cv2.HoughLinesP`, `PIL.Image`, `requests.Session`.
2. `test_mmkh_benchmark_archive_integrity_dedup_and_outliers` — Tests KMZ archival read-back SHA check, reuse idempotency, tamper detection (`ValueError`), multi-part deduplication (`Gat 142`), `Gat 17` raw invalid ring note, `Gat 62` outlier exclusion, and `>= 100` `SOFT` correspondence extraction.
3. `test_gcp_split_mapping_crs_validation_epistemic_guards_and_separation` — Verifies CSV/GeoJSON `RTK_GNSS` + `SURVEY_RECORD` + `QGIS_PIN` ingestion, bad-bounds/far-shift rejection (`invalid_rejected_count = 2`), cross-role leak rejection (`cross_role_conflict_count = 1`), epistemic `ValueError` when tagging `BENCHMARK_KMZ` as `HARD`, Pass-2 idempotency (`duplicate_skipped_count = 3`), and coverage diagnostics.
4. `test_corridor_vector_and_cached_tile_ingestion_idempotency` — Verifies offline GeoJSON road clipping (`1` inside `200.0 m`, `1` outside rejected), cached PNG tile extraction + `30 m` line detection, and Pass-2 zero-duplicate idempotency.
5. `test_live_mmkh_persisted_benchmark_and_corridor_provenance` — Verifies live PostgreSQL state (`139` Malegaon_Khurd `SOFT` GCPs, `0` survey GCPs, `685` Pinglewasti `ROAD_CORRIDOR` segments, `51,922` `RAW_BHUNAKSHA`, `0` `HUMAN_APPROVED`).

---

## 5. Practical Guidance & Limitations

- Because `gh_17_*.png` blends raster street centerlines with text labels (`Shirashne`, `Pargaon`, etc.) in a single alpha channel, only longer straight strokes (`>= 30 m`) were retained, tagged `confidence = 0.65`. Clean vector PMGSY/WRD road & canal extracts should still be ingested via `ingest_corridor_references()` before relying on `ROAD_CORRIDOR` anchors for taluka-wide rigid shifts.
- Across the remaining `116` Baramati villages, **`0` visual `QGIS_PIN` and `0` `RTK_GNSS` GCPs are currently ingested**; user-pinned QGIS CSV/GeoJSON anchors or offline road/canal centerlines can now be loaded directly with `run_phase5_1_gcp_corridor_setup.py --gcp-file ... --village-code ...` or `--corridor-file ...`.
