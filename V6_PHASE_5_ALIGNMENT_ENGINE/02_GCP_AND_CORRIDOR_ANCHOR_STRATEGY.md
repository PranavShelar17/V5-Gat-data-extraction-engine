# 02 — Ground Control Point (GCP) & Infrastructure Corridor Strategy

**Database Targets:** `acis_v6.ground_control_points`, `acis_v6.boundary_evidence`, `acis_v6.audit_logs`

---

## 1. Strict Epistemic & Constraint Rules

Existing database CHECK constraints in `ground_control_points` enforce exact provenance and role boundaries:
- **`source`:** `'RTK_GNSS'`, `'SURVEY_RECORD'`, `'OSM_INTERSECTION'`, `'QGIS_PIN'`, `'BENCHMARK_KMZ'`.
- **`split_role`:** `'FIT'` (~60%), `'VALIDATE'` (~20%), `'AUDIT'` (~20%) — deterministic spatial/hash separation so `AUDIT` checkpoints **never** leak into transformation fitting or regularization tuning.
- **`constraint_tier`:** `'HARD'` (RTK/verified survey anchors with known uncertainty) vs `'SOFT'` (`BENCHMARK_KMZ`, `OSM_INTERSECTION`, unverified visual pins).

> **Mandatory Rule:** Never fabricate survey GCPs (`0` synthetic ground targets). Never allow `BENCHMARK_KMZ` (`~1–3 m` Google Earth visual accuracy) or `OSM_INTERSECTION` (`~4–6 m`) to overwrite physical RTK classification (`source_authority = MANUAL_BENCHMARK`, never `RTK_SURVEY`).

---

## 2. Three-Track Acquisition & Ingestion Pipeline (`app/alignment/gcp_ingestion.py`)

### Track A — Clean Visual Benchmark Archive (`Malegaon_Khurd`)
1. Archive a checksummed read-only copy of `media_1795669823894_9ab0de4c.kmz` (`final_gat_mmkh.kmz`) into `acis_v6/data/reference/malegaon_khurd_benchmark.kmz`.
2. Reuse `v6_planar_graph.load_clean_mmkh_benchmark` logic (ported cleanly into `acis_v6/backend/app/alignment/benchmark_loader.py` using `defusedxml` + `shapely.make_valid`), deduplicating Gats `132` & `138` and quarantining outliers (`Gat 62` `248.39 m` centroid shift).
3. Extract clean shared junction correspondences (`PLANAR_RAW` vertex <-> clean MMKH boundary junction) into `ground_control_points` tagged `source='BENCHMARK_KMZ'`, `constraint_tier='SOFT'`, `horizontal_accuracy_m=3.0`, partitioned deterministically into `FIT` / `VALIDATE` / `AUDIT` (spatially stratified by easting/northing blocks so calibration holdout mirrors multi-sheet warping).

### Track B — Offline Infrastructure Corridors & Road Skeletons (Zero Overpass Dependency)
Replacing the banned `overpass-api.de` client:
1. **Offline Vector Ingestion Loader:** Support local GeoPackage/Shapefile/GeoJSON/filtered `.osm` exports (`OSM` Maharashtra extract, PMGSY roads, WRD canals) registered with `SHA-256` + source authority.
2. **Cached ESRI Road Overlay Vectorization Fallback:** Process `data_cache/tiles_roads/` (and additional configurable offline/local tile sets) via thinning + Hough/topological junction extraction (`degree >= 2` or bend `> 28 deg`), inserting candidate macro-corridor intersections strictly as `source='OSM_INTERSECTION'`, `constraint_tier='SOFT'`, `horizontal_accuracy_m=5.0`.

### Track C — QGIS CSV / GeoJSON Manual Pin & RTK Survey Importer
Provide a strict validator & idempotent importer (`ingest_gcp_file`) accepting QGIS pinned landmark CSV/GeoJSON or RTK DGPS station files (`village_code`, `orig_x`, `orig_y`, `target_x`, `target_y`, `crs`, `source`, `horizontal_accuracy_m`, `confidence`), validating:
- Both `orig` and `target` lie inside the village's `2 km` UTM buffer.
- Reasonable shift magnitude (`<= 500 m` flag warning).
- Minimum convex-hull & perimeter coverage diagnostics (`perimeter_share_pct`, interior grid spacing, and convex-hull area ratio relative to village bbox) so sparse centroid clusters warn the user instead of extrapolating wildly.
