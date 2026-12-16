# ACIS V6 Subphase 6.6 — Architecture & Design

## 1. Survey / RTK-GNSS Control Design (`app/services/survey_control.py`)
- **Strict Source Separation:** `RTK_GNSS` and `SURVEY_RECORD` are survey-grade eligible; `BENCHMARK_KMZ`, `QGIS_PIN`, `OSM_INTERSECTION`, `IMAGERY_REFERENCE`, and `OTHER` are strictly non-survey visual/reference sources.
- **Strict Role Separation:** `FIT` / `VALIDATE` / `AUDIT` cannot share the same point ID or coordinate (`< 0.5 m`) across roles within a batch.
- **Dry-Run Import Validation:** Validates CSV/JSON structure, CRS (`EPSG:4326` or `EPSG:32643`), finite coordinates within Maharashtra bounds (`lon 72.0..81.5`, `lat 15.5..22.5`), village association, duplicate IDs, suspiciously close coordinates, and required metadata — quarantining invalid rows with explicit reasons and never modifying geometries or auto-approving GCPs.

## 2. Redis & Celery Async Diagnostic Design (`app/core/celery_app.py`, `app/tasks/diagnostics.py`)
- **Allowlisted Read-Only Job Types Only:**
  1. `GEOMETRY_VALIDITY_AUDIT`
  2. `TOPOLOGY_AND_ADJACENCY_AUDIT`
  3. `VILLAGE_SEAM_AUDIT`
  4. `GCP_DISTRIBUTION_AUDIT`
- **Permitted Writes:** Only `processing_jobs` (`QUEUED -> RUNNING -> SUCCEEDED | FAILED | CANCELLED`) and `audit_logs` (`JOB_SUBMITTED`, `JOB_SUCCEEDED`, `JOB_FAILED`, `JOB_CANCELLED`). Zero writes to `parcel_geometry_versions`, `parcels`, `human_reviews`, or `parcel_owners`.
- **Security & Idempotency:** Rejects duplicate active (`QUEUED`/`RUNNING`) jobs for the same `(job_type, scope_type, scope_id)` with `409 Conflict`; sanitizes `error_log` (no stack traces/credentials/PII); enforces RBAC (`gis_engineer`, `qa_approver`, `admin` for submit/cancel/validate-import; `ALL_ROLES` for read/list own or admin all).
