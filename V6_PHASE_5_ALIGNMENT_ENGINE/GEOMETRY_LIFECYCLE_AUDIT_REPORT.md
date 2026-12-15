# ACIS V6 Phase 5.8 Geometry Lifecycle Audit Report
## Non-Destructive Promotion, Rollback & AuditLog Traceability

**Lifecycle Service:** [review_workflow.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/services/review_workflow.py) & [geometry_versions.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/services/geometry_versions.py)

---

## 1. Non-Destructive Lifecycle Rules Enforced

1. **Immutable `RAW_BHUNAKSHA` (`51,922` rows):** Never updated, clipped, or overwritten during approval, rejection, pin creation, or rollback.
2. **Candidate Preservation (`51,922` `v1` + `531` `v2`):** Approving `v1` or `v2` appends a new row (`stage = 'HUMAN_APPROVED'`) via `create_geometry_version(..., approved_review_id=hr.review_id)`, preserving `CANDIDATE_ALIGNED` `v1` and `v2` untouched in `parcel_geometry_versions`.
3. **Epistemic Integrity:** Manual approvals set `source_authority = 'MANUAL_BENCHMARK'` and `validation_status = 'VISUALLY_ALIGNED'` (never `VERIFIED` or `RTK_SURVEY`), and manual `PIN_GCP` records `source = 'QGIS_PIN'` / `split_role = 'VALIDATE'` / `constraint_tier = 'SOFT'`.
4. **Traceable Rollback (`rollback_human_approval`):** Demotes active `HUMAN_APPROVED` (`is_current = False`, `review_status = 'REJECTED'`) without deleting historical rows, restores `RAW_BHUNAKSHA` `is_current = True`, resets `HumanReview.decision = 'PENDING'`, and writes `AuditLog(action='PHASE_5_8_ROLLBACK_APPROVAL')`.

---

## 2. Audit Trail Completeness (`audit_logs`)

Every action records `user_id`, `action` (`PHASE_5_8_APPROVE`, `PHASE_5_8_REJECT`, `PHASE_5_8_REQUEST_INVESTIGATION`, `PHASE_5_8_PIN_GCP`, `PHASE_5_8_ROLLBACK_APPROVAL`), `entity_type = 'HUMAN_REVIEW'`, `entity_id = review_id`, `before_hash`, `after_hash`, `metadata_json` (`parcel_id`, `promoted_geom_version_id`, `selected_version_no`, `reason`), and `created_at`.

Live Baramati DB remains **`100%` unpromoted (`0` `HUMAN_APPROVED`, `6,829` `PENDING`)** after all isolated rollback tests.
