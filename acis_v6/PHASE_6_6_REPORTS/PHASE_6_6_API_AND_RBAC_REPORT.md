# ACIS V6 Subphase 6.6 — API & RBAC Report

| Method | Endpoint | Role | Safeguards |
|---|---|---|---|
| `POST` | `/api/v1/survey/validate-import` | `gis_engineer`, `qa_approver`, `admin` | Dry-run only; quarantines invalid CRS/coords/role conflicts; logs `SURVEY_IMPORT_VALIDATED` |
| `POST` | `/api/v1/analysis/jobs` | `gis_engineer`, `qa_approver`, `admin` | Allowlisted `job_type` only; `409` on duplicate active job; sanitized errors |
| `GET` | `/api/v1/analysis/jobs` | `ALL_ROLES` | Admins/QA see all; others see own submitted jobs only |
| `GET` | `/api/v1/analysis/jobs/{job_id}` | `ALL_ROLES` | Owner or `qa_approver`/`admin` (`403` otherwise) |
| `POST` | `/api/v1/analysis/jobs/{job_id}/cancel` | `gis_engineer`, `qa_approver`, `admin` | Cancels `QUEUED`/`RUNNING` jobs cleanly |
