# Phase 5.3 Implementation Report — Multi-Date Boundary Evidence, Canopy Shadow Masking & Non-Dilated WMS Corridor Recovery

**Date:** 2026-12-15  
**Stage Status:** Complete (Stopped cleanly at Phase 5.3 Gate — awaiting explicit user approval before Phase 5.4)  
**Alembic Schema Revision:** `0002_phase4_planar_topology` (Zero database migrations performed)  
**Full Regression Result:** `56 passed in 18.55s` (`0` failed, `0` skipped)

---

## 1. Pre-Execution Database Backup & Data Integrity Guarantees

Before writing Phase 5.3 outputs, a dedicated custom-format backup was captured and verified:

- **Backup File:** `acis_v6/database/backups/acis_v6_pre_phase5_3_20261215.dump`
- **File Size:** `94,388,247` bytes
- **SHA-256:** `C54085C36F9639CB2B4A94517ED10D529ADD929FF00562D51158C710F9E89B38`
- **TOC Verification (`pg_restore --list`):** Exit code `0`, `328` TOC lines verified

### Protected Baseline Integrity Verification (Before vs After Phase 5.3)

| Target / Entity | Pre-Phase 5.3 | Post-Phase 5.3 | Guarantee Status |
|---|---:|---:|---|
| `alembic_version` | `0002_phase4_planar_topology` | `0002_phase4_planar_topology` | Unchanged |
| `villages` | `117` | `117` | All `117 / 117` Baramati villages processed |
| `parcels` (`SQLITE_GAT`) | `51,922` | **`51,922`** | Authoritative cadastral records untouched |
| `parcel_geometry_versions` (`RAW_BHUNAKSHA`) | `51,922` | **`51,922`** | Zero coordinates moved, warped, buffered, or clipped |
| `parcel_geometry_versions` (`WMS_RECOVERED`) | `0` | **`5,878`** | Non-dilated raster-recovered corridors (`RASTER_RECOVERED`) |
| `parcel_geometry_versions` (`HUMAN_APPROVED`) | `0` | **`0`** | Zero approval mutations |
| `ground_control_points` (`RTK_GNSS` / `SURVEY_RECORD`) | `0` | **`0`** | Zero fabricated RTK / surveyed points |
| `ground_control_points` (`BENCHMARK_KMZ`, `SOFT`) | `139` | **`139`** | Preserved untouched (`FIT:86 / VALIDATE:28 / AUDIT:25`) |
| `imagery_sources` | `243` | **`243`** | Preserved untouched (`0` fabricated dates) |
| `boundary_evidence` | `685` | **`483,133`** | Partitioned cleanly across optical, ambiguous & WMS classes |
| `soilpilot_cadastral.sqlite` SHA-256 | `1BD15DCCF1...75DDB437` | `1BD15DCCF1...75DDB437` | `sqlite_unchanged = true` |
| `malegaon_khurd_benchmark.kmz` SHA-256 | `9DCA782EF1...294E0B60` | `9DCA782EF1...294E0B60` | `mmkh_archive_unchanged = true` |

---

## 2. Implemented Code & Operational Orchestration

1. **[boundary_evidence.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/boundary_evidence.py)** (`BOUNDARY_EVIDENCE_VERSION = "v6_phase5_multidate_evidence_1.0"`):
   - Configurable `ShadowMaskConfig`, `detect_canopy_shadow_and_landcover()`, `compute_multiscale_structural_edges()` (stripe-chunked `1024 px` memory-safe execution up to `201.9 Mpx` on `Shirsuphal`), `evaluate_multidate_evidence()`, `vectorize_ridge_mask_to_utm_lines()` (directional NMS + tight-block `zhang_suen_thinning` + single-way open-contour slicing eliminating palindrome trace doubling), and `extract_and_persist_village_boundary_evidence()` (`120 m` buffered parcel ROI masking + Core SQL bulk insertion).
2. **[wms_recovery.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/wms_recovery.py)** (`WMS_RECOVERY_VERSION = "v6_phase5_wms_nondilated_1.0"`):
   - `scan_wms_cache_triples()`, `calibrate_wms_georef_readonly()`, `extract_nondilated_wms_corridors()` (**zero morphological dilation**, using exact `village_alpha & ~green_borders` interiors + `cv2.distanceTransform` width metrics + `_trace_skeleton_lines_utm()` branch-split skeleton walker + co-located Google land-cover cues), and `persist_wms_corridors_and_evidence()`.
3. Exported cleanly via **[__init__.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/__init__.py)** and orchestrated across all `117` Baramati villages by **[run_phase5_3_evidence_and_wms.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/scripts/run_phase5_3_evidence_and_wms.py)** (`phase5_3_evidence_and_wms_summary.json` generated in `acis_v6/data/reports/`).
4. **Compatibility Refinement (`test_phase4_9_acceptance.py` lines 72–76):** Scoped Phase 4.9 parcel assertion cleanly to `SELECT COUNT(*) FROM parcels WHERE parcel_kind = 'SQLITE_GAT' == 51922` alongside unchanged `RAW_BHUNAKSHA == 51922` and `HUMAN_APPROVED == 0` so non-dilated `WMS_RECOVERED` public/corridor polygons can coexist without modifying authoritative `SQLITE_GAT` invariants.

---

## 3. Automated Testing & Idempotency Verification

- Added `5` dedicated test suites in [test_phase5_3_boundary_evidence_and_wms.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_3_boundary_evidence_and_wms.py):
  1. `test_multidate_evidence_verified_dates_unknown_dates_disagreement_and_immutability` — Tests distinct dated acquisitions (`VERIFIED_INDEPENDENT_DATES`) vs undated multi-provider tiles (`CROSS_PROVIDER_UNKNOWN_DATES_UNVERIFIED_INDEPENDENCE`), transient crop-furrow suppression, disagreement detection, and exact array SHA-256 immutability.
  2. `test_canopy_shadow_water_road_separation_and_ambiguity_preservation` — Verifies ExG tree canopy & `25 px` (`~7 m` at `z18`) cast-shadow attribution separate from exposed roads/water, shadow-edge attenuation, and non-deletion of ambiguous shaded bund edges.
  3. `test_nondilated_wms_corridor_extraction_classification_and_persistence` — Verifies synthetic 10-m corridor gap extraction with zero dilation inflation, `WMS_RECOVERED` (`RASTER_RECOVERED`) DB persistence, and Pass-2 zero-duplicate idempotency.
  4. `test_zhang_suen_thinning_converges_cleanly` — Verifies vectorized single-pixel skeleton convergence.
  5. `test_live_117_village_evidence_wms_and_epistemic_isolation` — Validates live `117/117` summary JSON, `0` false `VERIFIED_MULTIDATE_BUND` rows, `0` RTK GCPs, `51,922` `RAW_BHUNAKSHA`, `0` `HUMAN_APPROVED`, and untouched SQLite/MMKH checksums.
- **Full Repository Pytest (`pytest -v acis_v6\backend\tests`):** **`56 / 56 passed in 18.55s`** (`0` failed, `0` skipped).
- **Live Pass-2 Idempotency Check (`Pinglewasti`):** `evidence_inserted = 0` (`535` duplicates skipped), `wms_polygons_inserted = 0` (`9` reused), `wms_lines_inserted = 0` (`79` duplicates skipped).
