# Phase 5.4 Readiness Report — Constrained Ground Alignment Engine (`CANDIDATE_ALIGNED`)

**Date:** 2026-12-15  
**Prerequisites Verified (`Phases 5.1 – 5.3`):**
- **Tests:** `56 / 56 passed in 18.55s` (`0` failed, `0` skipped)
- **Raw Integrity:** `51,922` `SQLITE_GAT` / `RAW_BHUNAKSHA`, `99,875` `PLANAR_RAW` vertices (`Phase 4`), `0` `HUMAN_APPROVED`, untouched SQLite (`1BD15DCCF1...75DDB437`) and `Malegaon_Khurd` archive (`9DCA782EF1...294E0B60`)
- **Inputs Ready in PostGIS (`acis_v6`):**
  - `ground_control_points`: `139` `BENCHMARK_KMZ` (`SOFT`, `FIT:86 / VALIDATE:28 / AUDIT:25`, `0` RTK)
  - `imagery_sources`: `243` audited mosaics (`117/117` Google `z18`, `16` ESRI `z18` overlaps showing `+1.71` to `+3.15 m` cross-provider baseline shift)
  - `boundary_evidence`: `483,133` segments across explicit optical (`438,059`), cached road tile (`685`), and non-dilated WMS corridor (`44,389`) classes
  - `parcel_geometry_versions` (`WMS_RECOVERED`): `5,878` non-dilated polygons (`ROAD: 1,582`, `CANAL: 304`, `RIVER: 2,866`, `PUBLIC_UNNUMBERED: 1,010`, `SPLIT_GAT: 116`)

---

## 1. Critical Empirical Constraints Governing Phase 5.4 Solver Design

Phases 5.1–5.3 surfaced five non-negotiable constraints that `vertex_solver.py` MUST enforce by construction:

1. **Non-Uniform Warping Cannot Be Solved by Global Translation (`Malegaon_Khurd` Proof):** `139` clean correspondences span **`13.132 m` to `124.948 m`** (median `50.756 m`), so Phase 5.4 must compare rigid/similarity/affine/piecewise models honestly and never lock a `-24, +18 m` Baramati average prior.
2. **Diffeomorphic Shared-Vertex Protection:** The Phase 5 prototype `v6_alignment_solver.py` suffered `0.0 m` fine snap collapse from post-hoc rollback (`11` reverted overlap faces). Phase 5.4 must deform the Phase 4 **shared-edge planar graph (`PLANAR_RAW` vertex array)** incrementally with strict **per-step edge-flip / positive-Jacobian barrier constraints** so adjacent Gats move identically along shared arcs with **zero new overlaps or foldovers**.
3. **Strict Anti-Pinch Decoupling & Evidence Weight Hierarchy:**
   - Separate bulk rigid translation along narrow `ROAD`/`CANAL` corridors from differential width change (`<= 30%` width tolerance).
   - Weight evidence cleanly: **`FIT` `RTK_GNSS` (`when supplied`) > `WMS_ROAD`/`CANAL` + `ROAD_CORRIDOR` > `CROSS_PROVIDER_BUND` > `GOOGLE_SINGLE_EPOCH_BUND`**, keeping `AMBIGUOUS_CANOPY_EDGE`, `PROVIDER_DISAGREEMENT_EDGE`, and `WMS_UNCERTAIN_CORRIDOR` at `weight ~ 0` (review-only!), and filtering large merged `'RIVER'`/`'PUBLIC_UNNUMBERED'` components (`13,189.50 Ha`) cleanly to local narrow corridor branches before snapping!
4. **Honest Benchmark Holdout Discipline:** `VALIDATION_CHECK` (`28`) and `AUDIT_REFERENCE` (`25`) points in `Malegaon_Khurd` MUST remain completely invisible to fitting/tuning, and alignment accuracy metrics MUST still report **`UNVERIFIED_VISUAL_BASEMAP`** uncertainty whenever `survey_grade_count == 0`!
5. **Candidate Stage Isolation:** Persist results strictly in `parcel_geometry_versions` with **`stage = 'CANDIDATE_ALIGNED'`** and **`source_authority = 'AI_ALIGNED'`**, keeping `RAW_BHUNAKSHA` (`51,922`), `PLANAR_RAW`, and `HUMAN_APPROVED` (`0`) strictly untouched.

---

## 2. Proposed Phase 5.4 Pilot Scope (`Malegaon_Khurd`, `Pinglewasti` & Selected Benchmarks First)

1. Implement `acis_v6/backend/app/alignment/vertex_solver.py` supporting Transformation Ladder comparisons (`Global Translation`, `Similarity`, `Affine`, `Piecewise Affine / Delaunay` + Regularized TPS / Huber Spring-Mesh with junction boosting `1.35x` & `1.25 m` post-convergence straightening).
2. Test first on synthetic fold-free warps AND pilot benchmark villages (`Malegaon_Khurd` & `Pinglewasti`) BEFORE scaling to all 117 villages.
3. Verify zero overlaps, zero negative-area foldovers, zero vertex-sharing breaks, and exact `Validation` holdout isolation (`tests/test_phase5_4_vertex_solver.py`).

---

## 3. Approval Request

Phase 5.3 is complete and verified across all `117 / 117` Baramati villages (`56 / 56` tests passing, clean backups verified). **Do you approve proceeding with ACIS V6 Phase 5.4 (`Diffeomorphic Constrained Shared-Vertex Alignment Solver Engine — Candidate Stage`)?**
