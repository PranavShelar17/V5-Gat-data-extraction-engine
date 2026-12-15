# Malegaon_Khurd Benchmark Archive & Provenance Report (Phase 5.1)

**Date:** 2026-12-14  
**Village:** `Malegaon_Khurd` (`village_id = 2`, `village_code = 272500130317870000`)  
**Loader Algorithm Version:** `v6_mmkh_benchmark_loader_1.0` ([benchmark_loader.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/benchmark_loader.py))

---

## 1. Immutable Archival & SHA-256 Verification

The external Google Earth visual reference KMZ was copied unmodified into canonical ACIS V6 storage with mandatory read-back checksum and size verification:

- **Original External Path:** `C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795669823894_9ab0de4c.kmz`
- **Canonical Archive Path:** [malegaon_khurd_benchmark.kmz](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reference/malegaon_khurd_benchmark.kmz)
- **Provenance Manifest:** [malegaon_khurd_benchmark_manifest.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reference/malegaon_khurd_benchmark_manifest.json)
- **File Size:** `66,055` bytes
- **SHA-256 Checksum:** `9DCA782EF1D29046C0851F597F45E0997F231A31BD31926FE610DE3B294E0B60`
- **ZIP Entries:** `B8ABB9A43EE3450B8701E266F526A92B.xsl`, `doc.kml`
- **Archival Policy Enforcement:** Verified via `test_mmkh_benchmark_archive_integrity_dedup_and_outliers` that tampering with an archived copy raises `ValueError` instead of silently overwriting historical reference bytes.

---

## 2. CRS, Bounds & Epistemic Classification

| Property | Recorded Value |
|---|---|
| `source_crs` | `EPSG:4326` |
| `interpreted_crs` | `EPSG:4326` |
| `target_metric_epsg` | `32643` |
| `bounds_wgs84` (`min_lon, min_lat, max_lon, max_lat`) | `[74.4937881, 18.1338238, 74.5359491, 18.1683737]` |
| `reference_type` | `MANUAL_VISUAL_KMZ` |
| `verification_status` | `UNVERIFIED_VISUAL_REFERENCE_NOT_RTK` |
| `immutable_policy` | `Original KMZ is archived unmodified; cleaning occurs strictly in memory.` |

> **Important Limitation:** `malegaon_khurd_benchmark.kmz` represents manual Google Earth visual digitization (`horizontal_accuracy_m = 3.0`), **not** field-surveyed RTK/GNSS control points. All derived correspondences are constrained strictly to `source = 'BENCHMARK_KMZ'`, `constraint_tier = 'SOFT'`, `verified_at = NULL`.

---

## 3. Structural Parsing, Multi-Part Deduplication & Outlier Audit

Parsed read-only using `defusedxml.ElementTree` + `shapely`:

- **Placemarks:** `237` (`220` named, `17` unnamed)
- **Raw `<Polygon>` Elements:** `243`
- **Unique Named Gats Resolved (after in-memory deduplication & `< 2.0 m²` fragment filtering):** `215`
- **Multi-Part Named Gats (`raw_polygon_count > 1`):** `9` Gats (`Gat 100`: `2`, `Gat 102`: `2`, `Gat 126`: `2`, `Gat 132`: `4`, `Gat 138`: `2`, `Gat 142`: `2`, `Gat 152`: `2`, `Gat 212`: `2`, `Gat 23`: `2`)
  - Resolution strategy in `load_clean_mmkh_benchmark()`: if the `gat_no` exists in `RAW_BHUNAKSHA`, select the part whose centroid lies closest to the raw parcel centroid; otherwise keep the largest-area part.
- **Invalid Raw Ring Detected & Repaired In-Memory Only (`make_valid` + `_extract_dominant_polygon`):**
  - `Gat 17`: `Ring Self-intersection[74.5021178461597 18.1459971917662]` (archived KMZ itself remains untouched)
- **Extreme Outlier Quarantined (`> 150.0 m` centroid displacement vs `RAW_BHUNAKSHA`):**
  - `Gat 62` (`248.39 m` centroid shift noted in ingestion/audit lineage; excluded by `if b_parcel.is_extreme_outlier: continue` inside `extract_mmkh_junction_correspondences()` and logged in `IngestionBatch` with `status = 'PARTIAL'`, `rejected_count = 1`)

---

## 4. Homologous Triple-Junction Correspondence Statistics (`139` Correspondences)

Extracting vertices shared by `>= 3` Gats in the Malegaon_Khurd `PLANAR_RAW` graph where matching non-outlier benchmark Gat polygons converge within `max_corner_spread_m = 3.5 m` and `max_shift_m = 150.0 m` yielded **`139`** homologous correspondences persisted in `ground_control_points` (`village_id = 2`):

- **Measured Raw-to-Benchmark Displacement Distribution (`ST_Distance(orig_pt_utm, target_pt_utm)`):**
  - **Minimum shift:** `13.132 m`
  - **Median shift:** `50.756 m`
  - **95th percentile (P95) shift:** `79.197 m`
  - **Maximum shift:** `124.948 m`
  - *Implication:* Across a single village (`Malegaon_Khurd`), raw BhuNaksha distortion spans more than `111 m` (`13.1 m` to `124.9 m`), proving mathematically why a uniform translation cannot align Baramati parcels.
- **Deterministic Stratified `3×3` Spatial Partition:**
  - `FIT_CONTROL` (`FIT`): `86` points
  - `VALIDATION_CHECK` (`VALIDATE`): `28` points
  - `AUDIT_REFERENCE` (`AUDIT`): `25` points
  - Strata populated (`7` active non-empty cells): `S_0_1`: `11`, `S_0_2`: `19`, `S_1_0`: `46`, `S_1_1`: `16`, `S_1_2`: `9`, `S_2_0`: `18`, `S_2_1`: `20`
  - **Convex Hull Coverage:** `8,093,725.77 m²` / `10,511,770.93 m²` village parcel area (**`hull_coverage_ratio = 0.77`**)

