# Phase 5.3 Readiness Report — Multi-Date Boundary Evidence, Canopy Masking & Non-Dilated WMS Corridor Recovery

**Date:** 2026-12-15  
**Prerequisite Stage:** Phase 5.2 Complete (`51 / 51` pytest passing; `243` `imagery_sources` rows verified across `117 / 117` villages; `51,922` `RAW_BHUNAKSHA` & `139` `BENCHMARK_KMZ` preserved)

---

## 1. Key Phase 5.2 Inputs Shaping Phase 5.3 Design

Phase 5.2's georeferencing audit uncovered three quantitative facts that Phase 5.3 MUST account for before writing to `boundary_evidence` or `WMS_RECOVERED`:

1. **ESRI Imagery Coverage Is Sparse Across the Taluka (`16 / 117` villages overlap, only `2` at `100%`):**
   - Google Satellite `z18` covers **`117 / 117`** villages (`100%`), whereas ESRI World Imagery is cached only around `Malegaon_Khurd` (`100%` `z18`), `Pinglewasti` (`100%` `z18/z19`), and `14` partial neighbors (`101` villages have `0` ESRI tiles).
   - **Design Consequence:** Multi-provider temporal persistence (`Google` × `ESRI`) can run natively on `Malegaon_Khurd`, `Pinglewasti`, and overlapping portions of border villages, while single-provider villages must rely cleanly on multi-scale structural coherence + ExG/HSV canopy masking + road/WMS evidence — **never hallucinating multi-date scores or allocating black NoData tiles where ESRI is absent**.
2. **Systematic `~2.1–3.1 m` Google–ESRI `z18` Offset:**
   - Because `Google z18` and `ESRI z18` differ horizontally by **`2.312 m`** on `Malegaon_Khurd` and **`3.117 m`** on `Pinglewasti` (`dx` ~`2.2–3.0 m` East), blindly taking pixel-wise `min(p_google, p_esri)` shifts or attenuates true bund ridges by 4–6 pixels!
   - **Design Consequence:** Phase 5.3 should apply Phase 5.2's locally measured `(dx_m, dy_m)` translation only in memory when registering `ESRI` onto the village's Google frame before multi-date edge fusion (on `z18`, where phase response is strong `>= 0.14`, avoiding noisy `z19` ESRI alignment!).
3. **`467` Cached BhuNaksha WMS Tiles Ready (`data_cache/wms/`):**
   - Cached WMS tiles are present and unused (`0` `WMS_RECOVERED` geometries in PostgreSQL yet). Phase 5.3 will extract road/canal centerlines via morphological thinning + `cv2.distanceTransform` width recovery (**zero `3×3` dilation**) to address the `682` `LARGE_UNCOVERED_GAP` (`1,255.73 Ha`) baseline voids recorded in Phase 4.9 without modifying `RAW_BHUNAKSHA`.

---

## 2. Proposed Phase 5.3 Scope (Zero Cadastral Warping Yet)

1. **Implement `acis_v6/backend/app/alignment/boundary_evidence.py`:**
   - Compute ExG (`2G - R - B`) + HSV low-luminance shadow masks to down-weight tree-row canopy overhang shadows along roads and canals.
   - Generate calibrated structural evidence polylines (`FIELD_BUND`, `ROAD_CORRIDOR`, `CANAL_BANK`, `WALL_CURB`) with explicit `model_version`, `persistence_score`, `imagery_id` FK linkage to `imagery_sources`, and periodic crop-row suppression.
   - Persist idempotently into `acis_v6.boundary_evidence` without creating duplicate `ROAD_CORRIDOR` rows or disturbing Phase 5.1 `Pinglewasti` segments (`685`).
2. **Implement Non-Dilated WMS Corridor Recovery (`WMS_RECOVERED` stage):**
   - Port skeleton thinning (`cv2.ximgproc` or morphological Zhang-Suen in `scipy`/`cv2`/`numpy`) + distance-transform polygon width reconstruction strictly into `parcel_geometry_versions` with `stage = 'WMS_RECOVERED'` and `source_authority = 'RASTER_RECOVERED'`, strictly separated from `RAW_BHUNAKSHA` and `HUMAN_APPROVED`.
3. **Verification & Tests (`tests/test_phase5_3_boundary_evidence.py`):**
   - Synthetic ExG canopy-shadow suppression test (tree-row shadow offset removed vs true bund ridge).
   - Periodic parallel crop-row suppression vs enclosed bund polygon test.
   - Non-dilated vs legacy-dilated WMS corridor width preservation test.
   - Real read-only / persisted tests on `Malegaon_Khurd` & `Pinglewasti` + full regression suite.

---

## 3. Protection Guarantees

- **Zero Schema Migration:** Reuses existing `boundary_evidence` (`evidence_id`, `village_id`, `imagery_id`, `evidence_class`, `geom_utm`, `persistence_score`, `model_version`, `confidence`) and `parcel_geometry_versions` (`WMS_RECOVERED` stage).
- **Zero Deformation / Zero Alignment:** Cadastral `RAW_BHUNAKSHA` (`51,922`), `PLANAR_RAW` (`99,875` vertices), `ground_control_points` (`139`), and `HUMAN_APPROVED` (`0`) stay strictly protected; no GitHub push or legacy V4/V5 changes.

---

## 4. Approval Request

Phase 5.2 is complete (`51 / 51` tests passed; `243` `imagery_sources` registered cleanly with verified pre-Phase-5.2 backup). **Do you approve proceeding with ACIS V6 Phase 5.3 (`Multi-Date Boundary Evidence Extraction, Canopy Shadow Masking & Non-Dilated WMS Recovery`)?**
