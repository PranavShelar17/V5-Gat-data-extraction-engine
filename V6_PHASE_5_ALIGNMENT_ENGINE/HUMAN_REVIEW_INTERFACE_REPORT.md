# ACIS V6 Phase 5.8 Human Review Interface Report
## Dashboard Metrics, Three-Way Parcel Comparison & Workbench UI

**UI Endpoint:** `GET /` and `GET /review` -> [review_ui.html](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/static/review_ui.html)  
**API Backing:** [review.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/api/review.py)

---

## 1. Review Dashboard (`/api/v1/review/dashboard`)

Live Baramati state served cleanly without PII (`get_review_dashboard_summary`):
- **Villages / Active `SQLITE_GAT` Parcels:** `117` villages / `51,922` parcels (`531` `v2` proposals).
- **Pending Reviews (`6,829` total):** `6,754` parcel reviews + `75` unarbitrated `CONFLICT_FLAGGED` village seams (`P0_CRITICAL`: `219`, `P1_HIGH`: `785`, `P2_MEDIUM`: `5,825` including enriched `v2` proposals).
- **Lifecycle Counts:** `approved_count = 0`, `rejected_count = 0`, `gcp_pinned_count = 0`, `human_approved_geom_count = 0`, `verified_survey_count = 0`, `unresolved_count = 0`.
- **Village-Wise Progress:** Per-village `total_parcels`, `v2_proposals`, `pending_reviews`, `approved_reviews`, `rejected_reviews`, `gcp_pinned_reviews`, `unresolved_parcels`, and `human_approved_geoms`.

---

## 2. Three-Way Parcel Comparison Interface (`/api/v1/review/parcels/{parcel_id}`)

1. **Interactive Canvas Overlay:** Draws `RAW_BHUNAKSHA` (dashed gold), `CANDIDATE_ALIGNED v1` (red), `CANDIDATE_ALIGNED v2` (emerald green), and immediate `Shared-Edge Neighbors` (`25 m` `ST_DWithin` context, slate) with layer toggles and basemap grid toggle.
2. **Comparison Table & Epistemic Banner:** Displays area (`m²`), UTM minimum clearance (`m`), geometry validity, `positional_accuracy_claim`, validation `reason_codes`, `explanation`, seam diagnostics, and immutable `AuditLog` history.
3. **Role-Aware Controls:** Action buttons (`Approve v2`, `Approve v1`, `Reject`, `Investigate`) enable/disable based on the authenticated user's RBAC role (`viewer` read-only, `operator` triage/reject only, `gis_engineer`/`qa_approver`/`admin` full approval/rollback).
