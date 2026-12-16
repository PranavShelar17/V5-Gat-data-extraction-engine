# ACIS V6 Subphase 6.2 — Dashboard Validation Report

## 1. Live Database Data vs Static Reference Baseline Separation

- **Live Data Strip:** `src/app/dashboard/page.tsx` displays `data_source` (`"LIVE_POSTGRESQL"`) and `queried_at` timestamp returned directly by `GET /api/v1/dashboard/summary`.
- **Static Baseline Strip:** Separately displays `reference_baseline` (`Phase 5.9 Accepted Baseline (Static Reference): 117 villages · 51,922 RAW · 531 v2 · 6,829 PENDING`) so operators can compare live counts without confusing static reference values with live queries.
- **Epistemic Honesty:** Displays `UNVERIFIED_NO_GCP` whenever `rtk_survey_gcp_count === 0` and explicitly states *"No Independent Accuracy % Claimed"*.

---

## 2. Verified Live API Output (`test_phase6_2_dashboard_api.py`)

| Field | Verified Live Value |
|---|---|
| `data_source` | `LIVE_POSTGRESQL` |
| `epistemic_status` | `UNVERIFIED_NO_GCP` |
| `total_villages` | `117` |
| `raw_parcel_count` | `51,922` |
| `candidate_v1_count` | `51,922` |
| `candidate_v2_count` | `531` |
| `human_approved_count` | `0` |
| `verified_parcel_count` | `0` |
| `pending_reviews` | `6,829` |
| `seam_conflicts_count` | `75` |
| `rtk_survey_gcp_count` / `visual_gcp_count` | `0` / `139` |
| `pii_excluded` | `true` (`0` `holder_name`/`khata_no` fields) |
