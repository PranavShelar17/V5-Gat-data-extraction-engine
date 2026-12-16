# ACIS V6 Subphase 6.5 — Review Workflow & RBAC Report

- **Production Action Guard (`_enforce_review_decisions_allowed` in `app/api/review.py`):**
  - `ACIS_REVIEW_DECISIONS_ENABLED` defaults to `False`.
  - Any `POST /api/v1/review/items/{id}/action` or `/rollback` against live Baramati records (or any `ENVIRONMENT != 'local_dev'`) returns **`403 Forbidden`** with: `"Review decisions are disabled in this environment. Implementation and validation are permitted only using isolated test data until separate production authorization is granted."`
- **Role Matrix Preserved:** `viewer` (read-only), `operator` (`REJECT` / `REQUEST_INVESTIGATION` in isolated tests), `gis_engineer` / `qa_approver` / `admin` (`APPROVE` / `PIN_GCP` / `ROLLBACK` in isolated tests), all backend-enforced and disabled in production UI.
