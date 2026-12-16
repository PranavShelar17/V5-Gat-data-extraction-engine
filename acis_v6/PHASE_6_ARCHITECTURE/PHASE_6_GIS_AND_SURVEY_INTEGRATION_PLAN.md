# ACIS V6 Phase 6 — GIS & Survey Integration Plan

## 1. Epistemic Accuracy Framework (Strict 7-Level Separation)

ACIS V6 never collapses distinct technical and legal concepts into one accuracy score:
1. **Geometric Validity:** `ST_IsValid` in `EPSG:32643` and `EPSG:4326` (`51,922/51,922` RAW, `531/531` `v2` valid).
2. **Topological Consistency:** Shared-vertex planar graph (`0.0000 m` shared-edge gap, `0` induced overlaps in `v2`).
3. **Visual Correspondence:** `139` `BENCHMARK_KMZ` correspondences + multi-date imagery/WMS corridors (`UNVERIFIED_VISUAL_BASEMAP_ONLY`).
4. **Relative Alignment Quality:** Displacement/area/perimeter deltas between `RAW_BHUNAKSHA` and `CANDIDATE_ALIGNED`.
5. **Independent Positional Accuracy (`VERIFIED`):** Measured exclusively against held-out `VALIDATE` checkpoints from `RTK_GNSS`, `SURVEY_RECORD`, or Total Station (`0 / 51,922` currently verified).
6. **Human Approval (`HUMAN_APPROVED`):** Authenticated `gis_engineer`/`qa_approver`/`admin` sign-off (`0 / 51,922` currently approved).
7. **Survey Verification:** Formal survey-grade certification only after independent checkpoint thresholds (defined by authorized domain/survey authorities, not invented by software) are met.

---

## 2. Independent Survey Control & Accuracy Metrics

- **Strict Role Separation:** `FIT` (used by alignment), `VALIDATE` (held-out independent accuracy), `AUDIT` (long-term verification). `ground_control_points` enforces `source IN ('RTK_GNSS', 'SURVEY_RECORD', 'OSM_INTERSECTION', 'QGIS_PIN', 'BENCHMARK_KMZ')`.
- **Prohibited Promotion:** Visual basemap pins (`QGIS_PIN`, `OSM_INTERSECTION`, `BENCHMARK_KMZ`) must **never** be upgraded to `RTK_GNSS` or `SURVEY_RECORD`.
- **Reported Metrics (per village & taluka on `VALIDATE` checkpoints only):**
  - Horizontal radial residuals ($\Delta E_i, \Delta N_i, r_i = \sqrt{\Delta E_i^2 + \Delta N_i^2}$)
  - RMSE, Mean error, Median error, P95 error, Maximum error (meters)
  - Sample size ($n$), spatial distribution / convex-hull coverage ratio, and explicit `UNVERIFIED_NO_GCP` flag when $n = 0$.

---

## 3. Preserving Phase 4 & 5 Engines & Unresolved Issues

- **Zero Rewrites:** Existing `app/gis/*` and `app/alignment/*` modules remain intact.
- **Preserved Adjudication Workload:** Retain the `148` `PRE_EXISTING_OVERLAP_EXPANSION` cases and `75` `CONFLICT_FLAGGED` village seams (`858` border Gats) as explicit `PENDING` items for human revenue-record arbitration.
