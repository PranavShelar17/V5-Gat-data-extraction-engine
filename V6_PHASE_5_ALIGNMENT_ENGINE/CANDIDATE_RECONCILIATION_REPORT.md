# ACIS V6 Phase 5.7 Candidate Reconciliation Report
## Technical Selection Recommendations, Shared-Topology Checks & Seam Diagnostics

**Scope:** `531` `CANDIDATE_ALIGNED` `version_no = 2` proposals across `98` villages + `51,391` clean/flagged `version_no = 1` parcels (`51,922` total).  
**Important Policy:** Recommendations guide human GIS reviewers and **never** auto-promote geometry to `HUMAN_APPROVED` or claim survey-grade accuracy.

---

## 1. Technical Recommendation Distribution (`531` `v2` Proposals)

| Technical Recommendation | Count | Confidence | Rationale & Evidence Basis |
|---|---:|---:|---|
| **`RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY`** | **`6`** | `0.92` | `v2` eliminates `EPSG:4326` self-intersection in `v1` via `0.10 m` shared-vertex nudge; `0.0 m` gap, `0` lost neighbors, `0.0 m²` overlap change (`Palshiwadi 307/308`, `Waghalwadi 1/2`, `Sangvi 1/3`). |
| **`RECOMMEND_V2_PENDING_REVIEW`** | **`437`** | `0.88` | `v2` raises sub-5cm UTM clearance to `>= 0.05 m` with `<= 0.3319%` area delta vs `v1`, `0.0 m` shared-edge gap, `0` lost neighbors, and no area/seam warning. |
| **`RECOMMEND_V2_WITH_REVIEW_WARNINGS`** | **`87`** | `0.72` | `v2` resolves `< 5 cm` clearance cleanly (`0.0 m` gap), but retains an inherited `v1` `> 5%` raw-area-change or `CONFLICT_SEAM_BORDER` warning for human review. |
| **`HOLD_FOR_MANUAL_ADJUDICATION`** | **`1`** | `0.40` | `v2` clearance nudge added `+0.7221 m²` (> `0.25 m²` threshold) to a pre-existing `DUPLICATE_COVERAGE` overlap; automatically held for human 7/12 adjudication instead of recommending `v2`. |
| **Total Reconciled `v2` Proposals** | **`531`** | `—` | **`100%` remain `decision = 'PENDING'` in `human_reviews`.** |

---

## 2. Village Seam & Shared-Boundary Consistency

- **Shared-Edge Gap Across All `531` `v2` Proposals:** `0.0000 m` maximum gap across every shared-edge neighbor pair.
- **Neighbor Preservation:** `0` lost shared-edge neighbors vs `RAW_BHUNAKSHA` and `0` lost vs `CANDIDATE_ALIGNED v1`.
- **Village Seam Quarantine Preserved:** All `75` `CONFLICT_FLAGGED` cross-village seams (`overlap_ha` up to `15.8225 Ha`) remain untouched (`reconciliation_status = 'CONFLICT_FLAGGED'`) and queued as `PENDING` inside `human_reviews` (`seam_id IS NOT NULL`), never clipped or auto-arbitrated.
