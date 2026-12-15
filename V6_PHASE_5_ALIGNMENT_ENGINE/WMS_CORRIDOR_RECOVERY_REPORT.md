# Non-Dilated WMS Corridor Recovery Report (Phase 5.3)

**Date:** 2026-12-15  
**Module:** [wms_recovery.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/wms_recovery.py) (`v6_phase5_wms_nondilated_1.0`)  
**Protected Separation:** Stored strictly under `stage = 'WMS_RECOVERED'`, `source_authority = 'RASTER_RECOVERED'` (separate from `RAW_BHUNAKSHA` `51,922` `SQLITE_GAT` parcels and `HUMAN_APPROVED = 0`).

---

## 1. Cached WMS Asset Coverage & Non-Dilated Pipeline

Across the `467` files in `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/data_cache/wms/`:
- **`116 / 117` Baramati villages** have complete `(def, tan, plt)` PNG layer triples (`Ambi_Budruk` `272500130317150000` had two cached resolutions; highest-resolution `4000×5025 px` triple selected cleanly).
- **`1 / 117` village missing WMS cache (`Malegaon_Khurd`, `272500130317870000`):** Explicitly logged `wms_available = false` (`MISSING_CACHED_WMS_PNG_TRIPLE`); no synthetic placeholder corridors invented.
- **Zero Dilation / Zero Coordinate Modification Guarantee:**
  - `extract_nondilated_wms_corridors()` extracts unnumbered interiors directly via `village_alpha & (~green_borders)` without calling `cv2.dilate` on border masks or corridor connected components.
  - Uses `zhang_suen_thinning` + `cv2.distanceTransform(DIST_L2, 5)` purely for width measurement and branch-split centerline extraction (`_trace_skeleton_lines_utm()`), preserving original GeoServer raster resolution (`0.7319–1.9096 m/px`, median **`1.0807 m/px`**).
  - Never snaps, buffers, shifts, or overwrites `RAW_BHUNAKSHA` (`SQLITE_GAT`).

---

## 2. GetMap BBox Calibration & Confidence Audit (`116` Available Villages)

Because cached WMS `.png` rasters omit `.pgw` worldfiles, `calibrate_wms_georef_readonly()` recovers each image's GetMap bounding box read-only against `RAW_BHUNAKSHA` parcel borders:

- **Calibration Hit-Rate (`wms_calibration_confidence`):** min **`0.2369`**, median **`0.9257`**, max **`1.0000`**.
- **Low-Confidence Calibration Quarantine (`< 0.55` -> `2` Villages):**
  - **`Karanjepul`** (`cal = 0.3786`, `69.9320 Ha` recovered -> **`21` polygons**)
  - **`Pandharwadi`** (`cal = 0.2369`, `17.8898 Ha` recovered -> **`16` polygons**)
  - Both automatically triggered `LOW_GEOREF_CONFIDENCE_FLAGGED_UNCERTAIN`, downgrading ALL `37` extracted polygons to `parcel_kind = 'PUBLIC_UNNUMBERED'` / `evidence_class = 'WMS_UNCERTAIN_CORRIDOR'` (`confidence = 0.35`) so poorly calibrated WMS PNGs cannot masquerade as reliable road/canal anchors!

---

## 3. Non-Dilated `WMS_RECOVERED` Polygon & Centerline Counts (`5,878` Polygons, `13,189.50 Ha`)

| Parcel Kind (`parcels.parcel_kind`) | Polygon Count (`WMS_RECOVERED`) | Vectorized Centerlines (`boundary_evidence`) | Classification Basis |
|---|---:|---:|---|
| **`RIVER`** | `2,866` | `28,100` (`WMS_RIVER_CORRIDOR`) | Wide channels (`mean_width_m > 24 m` or `max_width_m > 42 m`) & riparian/drainage voids |
| **`ROAD`** | `1,582` | `8,917` (`WMS_ROAD_CORRIDOR`) | Narrow linear corridors (`mean_width_m <= 22 m`, `max_width_m <= 38 m`) supported by `road_cue` or uniform width |
| **`PUBLIC_UNNUMBERED`** | `1,010` | `1,852` (`WMS_VEGETATION_CORRIDOR`) + `4,060` (`WMS_UNCERTAIN_CORRIDOR`) | Compact unnumbered tracts, dense vegetated corridors (`veg_frac >= 0.50`), and quarantined low-cal/ambiguous voids |
| **`CANAL`** | `304` | `1,460` (`WMS_CANAL_CORRIDOR`) | Uniform-width linear corridors (`width_cv <= 0.42`) with `water_cue >= 0.08` |
| **`SPLIT_GAT`** | `116` | Reflected in `WMS_UNCERTAIN_CORRIDOR` until text matched | Compact parcels carrying white `PLOT_LIST` label pixels (`plot_label_px >= 14`) |
| **Total Non-Dilated `WMS_RECOVERED`** | **`5,878`** | **`44,389`** | Total area across `116` villages: **`13,189.50 Ha`** |

---

## 4. Critical Engineering Finding on Wide Exterior Voids (`13,189.50 Ha`)

Why does `WMS_RECOVERED` cover `13,189.50 Ha` across `116` villages vs `1,255.73 Ha` of *enclosed internal gaps* identified in Phase 4.9?
1. Major rural villages (`Vadhane` `599.98 Ha`, `Shirsuphal` `593.49 Ha`, `Parwadi` `294.68 Ha`, `Morgaon` `293.22 Ha`) hold huge unnumbered **exterior public/forest/reservoir/riverbed tracts** present in WMS `tan` masks outside numbered cultivated `SQLITE_GAT` holdings.
2. When branching narrow `8–12 m` rural tracks connect directly into a wide riverbed, hill void, or gaothan enclosure without topological junction splitting in raster space, the unified connected component's `max_width_m > 42 m` causes **`RIVER`** (`2,866` polygons) to absorb attached road spurs.
- **Required Phase 5.4 Action:** Before snapping any vertex to `WMS_RIVER_CORRIDOR` polygons, Phase 5.4 must filter/validate corridor centerlines against individual skeleton widths (`width <= 22 m` locally via distance transform along skeleton points) rather than relying solely on whole-component `max_width_m`!
