# ACIS V6 Phase 5.6 Geometry Remediation Comparison Report
## `RAW_BHUNAKSHA` vs. `CANDIDATE_ALIGNED v1` vs. `CANDIDATE_ALIGNED v2`

**Validation & Export Run:** [phase5_5_validation_and_exports_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_5_validation_and_exports_summary.json) & [phase5_6_remediation_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_6_remediation_summary.json)

---

## 1. Before vs. After Taluka Metrics (All 117 Villages, 51,922 Parcels)

| Metric | Phase 5.5 Baseline (`v1` Only) | Phase 5.6 Remediated (`v1` + `531` `v2`) | Delta / Outcome |
|---|---:|---:|---|
| **`RAW_BHUNAKSHA` (`version_no = 1`)** | `51,922` | `51,922` | Untouched (`0` edits) |
| **`CANDIDATE_ALIGNED` `version_no = 1`** | `51,922` | `51,922` | Preserved intact (`0` overwrites) |
| **`CANDIDATE_ALIGNED` `version_no = 2`** | `0` | **`531`** | Stored separately (`is_current = False`, `PENDING`) |
| **`CANDIDATE_ALIGNED` `WGS84` Invalid** | `6` | **`0`** | **100% resolved** (`Palshiwadi`, `Waghalwadi`, `Sangvi`) |
| **`UNRESOLVED` Parcels** | `6` | **`0`** | Down from `6` to **`0`** |
| **`VISUALLY_ALIGNED` Parcels** | `45,555` | **`45,559`** | `+4` (`Palshiwadi 307/308`, `Waghalwadi 1/2`; `Sangvi 1/3` moved to `NEEDS_REVIEW` due to other non-validity flags or clean!) |
| **`NEEDS_REVIEW` Parcels** | `6,361` | **`6,363`** | Net `-4` overall (`-6` unresolved, `+2` Sangvi/overlap reclassification) |
| **`P0_CRITICAL` Queue Parcels** | `222` | **`219`** | `-6` WGS84 degeneracies, `+3` `PRE_EXISTING_OVERLAP_EXPANSION` edge interactions |
| **`NEW_OVERLAP_INDUCED` (Disjoint)** | `145` (mislabeled) | **`0`** | Accurately separated from pre-existing raw duplicates |
| **`PRE_EXISTING_OVERLAP_EXPANSION`** | `0` (not separated) | **`148`** | Pre-existing `DUPLICATE_COVERAGE` pairs flagged honestly |
| **GeoJSON Read-Back Invalid Features** | `6` across `3` villages | **`0` across all `117` villages** | `1,872 / 1,872` export read-back checks passing |
| **`HUMAN_APPROVED` / `VERIFIED`** | `0` / `0` | **`0` / `0`** | Strictly `PENDING`, zero survey certification claimed |

---

## 2. Lineage & Version Storage Model (`parcel_geometry_versions`)

Every remediated parcel retains full three-stage lineage without any schema migration:
- `RAW_BHUNAKSHA` (`version_no = 1`, `is_current = True`, `AUTHORITATIVE_VECTOR`)
- `CANDIDATE_ALIGNED` (`version_no = 1`, `is_current = False`, `AI_ALIGNED`, `v6_phase5_diffeomorphic_solver_1.0`)
- `CANDIDATE_ALIGNED` (`version_no = 2`, `is_current = False`, `AI_ALIGNED`, `v6_phase5_6_remediation_1.0`, `review_status = 'PENDING'`), storing `parent_raw_geom_version_id`, `parent_cand_v1_geom_version_id`, `raw_source_hash`, `v1_source_hash`, `before_utm_clearance_m`, `after_utm_clearance_m`, `before_wgs84_valid`, `after_wgs84_valid`, `area_delta_vs_v1_pct`, and `max_vertex_shift_vs_v1_m` in `metadata_json`.
