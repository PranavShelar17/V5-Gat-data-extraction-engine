# 05 — Independent Validation, Honest Quality Gating & Calibration Design

**Database Targets:** `acis_v6.validation_results`, `acis_v6.algorithm_configs`, `acis_v6.human_reviews`, `acis_v6.audit_logs`

---

## 1. Strict Split Separation (`FIT` -> `VALIDATE` -> `AUDIT`)

1. **`FIT` Split (~60% of village GCPs):** Exclusively visible to the solver (`delaunay_piecewise_affine`, `Huber` anchor energy).
2. **`VALIDATE` Split (~20%):** Used strictly by the adaptive selector to pick between `Translation`, `Similarity`, `Affine`, and `Delaunay + Huber` without overfit leakage.
3. **`AUDIT` Split (~20%):** Completely unseen by solver and model selector; evaluated only once inside `validate_ground_alignment()` to populate `validation_results`.

---

## 2. Eight-Dimensional Evaluation Engine (`app/alignment/validator.py`)

Persists independent metrics per village and per parcel without aggregating into a misleading single score:
1. **Positional Accuracy (`NULL` when absent):** `mean_error_m`, `median_error_m`, `p95_error_m`, `max_error_m`, `indep_check_count` (from `AUDIT` split only).
2. **Geometry Validity:** `invalid_count`, `foldover_count` (`signed_area <= 0`).
3. **Topological Consistency:** `overlap_count`, `gap_count` compared strictly against Phase 4 `PLANAR_RAW` baseline (proving zero *newly induced* overlaps/gaps).
4. **Shared-Edge Ratio:** Verified canonical shared vertex retention (`max_seam_gap_m`).
5. **Area Preservation:** Per-Gat `area_change_pct` (`<= ±5%`) and village aggregate drift (`<= ±1.5%`).
6. **Evidence Confidence (`evidence_conf`):** Multi-date persistence & road/corridor overlap (`[0, 1]`).
7. **Positional Confidence (`positional_conf`):** Spatial spread (`convex_hull_ratio`, `perimeter_coverage`) & accuracy weighting of GCPs.
8. **Validation Status Classification:**
   - **`VERIFIED`:** Strictly requires `indep_check_count >= 5` (village) / `>= 1` (Gat) from survey-grade `AUDIT` checkpoints (`RTK_GNSS`/`SURVEY_RECORD`), `p95_error_m <= 5.0 m`, `0` invalid/foldover/new overlaps, `|area_change_pct| <= 5.0%` Gat / `<= 1.5%` village.
   - **`VISUALLY_ALIGNED`:** Clean topology & area bounds + `evidence_conf >= 0.55` (or `BENCHMARK_KMZ` visual reference only) without survey-grade independent checkpoints.
   - **`NEEDS_REVIEW`:** Triggers risk triage (`|area_change_pct| > 5%`, high shear, seam conflict, low persistence).
   - **`UNRESOLVED`:** Invalid/foldover geometry, unexplained `>= 250 m²` void, or zero evidence.

---

## 3. Holdout Calibration Benchmark Plan (`Malegaon_Khurd`, `Pinglewasti`, `Karhati`)

Before any broad taluka run, Phase 5 calibrates strictly on three benchmark regimes:
- **`Malegaon_Khurd` (`222` parcels):** Only village with independent visual KMZ (`final_gat_mmkh.kmz`); tests adaptive strategy selection across `FIT` / `VALIDATE` / `AUDIT` holdout experiments (comparing `6–8` macro anchors vs `16+` perimeter+interior pins; target engineering gate `median <= 5.0 m`, `p95 <= 12–15 m`).
- **`Pinglewasti` (`77` parcels):** Tests barrier-guarded Huber elastic snap (resolving V6 `27fae0a` `mean_snap = 0.0 m` collapse) and non-dilated WMS corridor integration cleanly (`overlaps == 0`, `all_valid == True`).
- **`Karhati` (`1,406` parcels, largest/slowest village in Baramati):** Stress-tests vector/solver runtime & memory (`<= 30 s` target) and `CONFLICT_FLAGGED` isolation along `Karhati <-> Jalgaon_Supe` (`15.8225 Ha` raw border conflict).
