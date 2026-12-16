# ACIS V6 Subphase 6.5 — Pre-Implementation Inspection Report

**Date:** `2026-12-16`  
**Status:** Ready for Subphase 6.5 Implementation (Production Decisions Disabled by Default)

## 1. Inspected Existing Review & GCP Infrastructure
- **Review API (`app/api/review.py`):** Already exposes `/api/v1/review/dashboard`, `/api/v1/review/queue`, `/api/v1/review/parcels/{parcel_id}`, `/api/v1/review/items/{review_id}/action`, and `/api/v1/review/items/{review_id}/rollback`.
- **Gap Identified for Subphase 6.5:**
  1. `Settings` (`app/core/config.py`) lacked an explicit `ACIS_REVIEW_DECISIONS_ENABLED` (`default=False`) guard to block live Baramati review mutations in production while keeping isolated test fixtures testable.
  2. No read-only endpoint existed for `ground_control_points` breakdown (`FIT`/`VALIDATE`/`AUDIT` & `RTK_GNSS` vs `BENCHMARK_KMZ` vs `QGIS_PIN`) or review-environment status (`/api/v1/review/config`, `/api/v1/review/gcp-summary`).
  3. Frontend `/review` route (`acis_v6/frontend/src/app/review/page.tsx`) did not exist yet (only legacy `app/static/review_ui.html` 209-line `<canvas>` existed on the backend).
- **Live GCP State Verified:** `ground_control_points` has `139` `BENCHMARK_KMZ` (`SOFT`) rows (`86 FIT`, `28 VALIDATE`, `25 AUDIT`) and **`0` `RTK_GNSS` / `SURVEY_RECORD` checkpoints**.
