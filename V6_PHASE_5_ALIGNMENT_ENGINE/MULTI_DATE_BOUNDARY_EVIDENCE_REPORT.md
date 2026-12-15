# Multi-Date Boundary Evidence & Epistemic Separation Report (Phase 5.3)

**Date:** 2026-12-15  
**Engine Version:** `v6_phase5_multidate_evidence_1.0`  
**Summary Artifact:** [phase5_3_evidence_and_wms_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_3_evidence_and_wms_summary.json)

---

## 1. Strict Temporal & Epistemic Classification Across All 117 Baramati Villages

Because Phase 5.2 proved that cached `GOOGLE_SATELLITE_CACHED` (`143,101` JPGs) and `ESRI_WORLD_IMAGERY_CACHED` (`2,665` JPGs) contain **zero EXIF acquisition dates**, ACIS V6 Phase 5.3 refuses to fabricate dates or claim verified multi-date ground truth across Baramati:

| Temporal / Provenance Status | Village Count | Boundary Evidence Class Persisted | Segment Count | Epistemic Interpretation |
|---|---:|---|---:|---|
| **`VERIFIED_INDEPENDENT_DATES`** | **`0 / 117`** | `VERIFIED_MULTIDATE_BUND` | **`0`** | Reserved strictly for sources carrying `>= 2` verified distinct non-NULL `acquisition_date` values (verified on synthetic GeoTIFF scenes). |
| **`CROSS_PROVIDER_UNKNOWN_DATES_UNVERIFIED_INDEPENDENCE`** | **`16 / 117`** | `CROSS_PROVIDER_BUND` | **`5,498`** | Structural edges concordant between `Google z18` & shifted-in-memory `ESRI z18` (`Malegaon_Khurd`, `Pinglewasti`, and `14` partial overlap neighbors). Confidence strictly capped (`<= 0.72`) because dates & source independence are unverified. |
| **`SINGLE_PROVIDER_NO_DATE`** | **`101 / 117`** | `GOOGLE_SINGLE_EPOCH_BUND` | **`428,212`** | Structural edges from `Google z18` alone (`101` villages have **`0` ESRI tiles**, plus non-overlapping margins on the `14` partial ESRI border villages). Confidence capped (`<= 0.60`). |
| **Provider Conflict Review Layer** | `16` overlap villages | `PROVIDER_DISAGREEMENT_EDGE` | **`1,872`** | Macroscopic differences exceeding `5×5` (`~1.4 m`) tolerance tolerance (`disagreement_delta_threshold = 0.46`) between Google & ESRI; preserved explicitly for human review. |

> **Critical Integrity Check:** `SELECT COUNT(*) FROM boundary_evidence WHERE evidence_class = 'VERIFIED_MULTIDATE_BUND'` equals **`0`**. Zero optical basemap edges were mixed into `ground_control_points` (`139 BENCHMARK_KMZ SOFT`, `0 RTK_GNSS`).

---

## 2. Missing Imagery Coverage & Cross-Provider Disagreement Statistics

- **Villages Lacking `ESRI_WORLD_IMAGERY_CACHED` (`101 / 117`):** Explicitly listed in `phase5_3_evidence_and_wms_summary.json` (`missing_esri_villages`, e.g., `Anjangaon`, `Vadhane`, `Shirsuphal`, `Morgaon`, `Baramati` outer taluka) rather than silently allocating empty black placeholder arrays.
- **Cross-Provider Structural Disagreement Across `16` Overlap Villages:**
  - Minimum disagreement fraction: `0.0%`
  - Median disagreement fraction: **`6.465%`** of mutually valid `z18` ROI pixels
  - Maximum disagreement fraction: **`13.997%`**
  - *Engineering takeaway:* Even after applying Phase 5.2's `(dx_px, dy_px)` local rigid shift registration inside in-memory buffers (`0` modification to cached tiles on disk!), seasonal crop/canopy differences cause `~6.5%` median macroscopic edge disagreement between providers. Phase 5.4 alignment MUST weight `CROSS_PROVIDER_BUND` above `GOOGLE_SINGLE_EPOCH_BUND` without trusting `PROVIDER_DISAGREEMENT_EDGE` zones blindly.

---

## 3. Complete `boundary_evidence` Breakdown (`483,133` Total Segments)

| `evidence_class` | Total Segments | Origin & Pipeline Stage |
|---|---:|---|
| `GOOGLE_SINGLE_EPOCH_BUND` | `428,212` | Phase 5.3 single-provider Google `z18` multi-scale structural extractor (`model_version = 'v6_phase5_multidate_evidence_1.0'`) |
| `WMS_RIVER_CORRIDOR` | `28,100` | Phase 5.3 non-dilated WMS skeleton branches (`wms_recovery`) |
| `WMS_ROAD_CORRIDOR` | `8,917` | Phase 5.3 non-dilated WMS road skeleton branches |
| `CROSS_PROVIDER_BUND` | `5,498` | Phase 5.3 Google × ESRI `z18` concordant structural ridges (unknown dates) |
| `WMS_UNCERTAIN_CORRIDOR` | `4,060` | Phase 5.3 low-confidence / unlabelled / low-calibration WMS corridors (`Karanjepul`, `Pandharwadi`, etc.) |
| `AMBIGUOUS_CANOPY_EDGE` | `2,477` | Phase 5.3 preserved canopy-shadow obscured ridges flagged for human review |
| `PROVIDER_DISAGREEMENT_EDGE` | `1,872` | Phase 5.3 Google vs ESRI structural conflict edges flagged for review |
| `WMS_VEGETATION_CORRIDOR` | `1,852` | Phase 5.3 WMS corridors covered by dense spectral vegetation cues |
| `WMS_CANAL_CORRIDOR` | `1,460` | Phase 5.3 WMS constant-width water/canal corridors |
| `ROAD_CORRIDOR` | `685` | Phase 5.1 Pinglewasti cached `tiles_roads` baseline (`cached_road_tile_z17_v1`, untouched) |
