# ACIS V6 Phase 5.7 Human Review Preparation Report
## Pending Queue Coverage, Multi-Version Exports & Traceable Decision Workflow

**Queue State (`human_reviews`):** **`6,829` total `PENDING` rows** = `6,754` parcel reviews (including **`531 / 531` (`100%`)** of `v2` proposals) + `75` `CONFLICT_FLAGGED` village seams (`0` `APPROVED`, `0` `HUMAN_APPROVED`).  
**PII Check:** Regex scan across all `6,829` `human_reviews.reviewer_notes` rows returned **`0` matches** for `holder_name` or `khata_no`.

---

## 1. Multi-Version Human-Review Export Bundles (`98` Villages)

Exported under `acis_v6/data/outputs/phase5_7_review/` (`98` village folders, **`980` files**, **`47,021,770` bytes**, **`1,274 / 1,274` read-back checks passed**):
- **`{Village}_phase5_7_review.gpkg`** (`EPSG:32643`, 5 layers): `01_raw_bhunaksha`, `02_candidate_v1`, `03_candidate_v2`, `04_neighbor_context`, `05_village_seams`.
- **GeoJSON (`EPSG:4326`) & Styled KML/KMZ:** Displays `RAW` (gold), `v1` (red-orange), `v2` (emerald green), neighbor context (gray), and village seams (magenta) side-by-side in QGIS or Google Earth.
- **Tables:** Village `{Village}_multi_version_comparison.csv` + Taluka [Multi_Version_Comparison_531_V2.csv](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/Multi_Version_Comparison_531_V2.csv) (`531` rows, zero PII).

---

## 2. Traceable Human Review Decision Workflow (`record_human_review_decision`)

Implemented in [reconciliation.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/reconciliation.py):
1. **Role & Actor Validation:** Verifies active user (`users.is_active = True`) with role in `{'gis_engineer', 'qa_approver', 'admin'}` (rejects `viewer` / inactive users with `PermissionError`).
2. **Decision Validation:** Restricts transitions to `{'APPROVED', 'REJECTED', 'GCP_PINNED'}` and records `selected_version_no`, timestamp, reviewer ID/role, and rationale inside `reviewer_notes["decision_record"]`.
3. **Audit Trail:** Writes an immutable `AuditLog(action='PHASE_5_7_HUMAN_REVIEW_DECISION', entity_type='HUMAN_REVIEW', before_hash='PENDING', after_hash=decision)` row.
4. **Live Baramati Protection:** Tested strictly inside isolated rollback test transactions (`test_traceable_review_decision_workflow_roles_and_audit_log`); **`0`** decisions were applied to live Baramati rows.
