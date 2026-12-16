# ACIS V6 Phase 6 — Backend API Specification

**Base URL:** `/api/v1` (FastAPI `0.168.0`, Pydantic v2)  
**Auth:** Bearer HMAC-SHA256 token (`Authorization: Bearer <token>`). Every non-login endpoint requires authentication.

---

## 1. Existing Endpoints (Verified in `app/api/health.py` & `app/api/review.py`)

| Method | Endpoint | Purpose | Auth / Role | Status |
|---|---|---|---|---|
| `GET` | `/health/db` | PostgreSQL + PostGIS connectivity check | Public | **Existing & Verified** |
| `GET` | `/review` | Serves static `review_ui.html` | Public HTML (API gated) | **Existing & Verified** |
| `POST` | `/api/v1/auth/login` | Verify `scrypt` password, return token | Public | **Existing** (needs live `users` test) |
| `GET` | `/api/v1/auth/me` | Current user identity & role | `ALL_ROLES` | **Existing** |
| `GET` | `/api/v1/review/dashboard` | Review progress summary | `ALL_ROLES` | **Existing & Verified** |
| `GET` | `/api/v1/review/queue` | Paginated P0/P1/P2 queue (`limit<=200`) | `ALL_ROLES` | **Existing & Verified** |
| `GET` | `/api/v1/review/parcels/{parcel_id}` | 3-way GeoJSON, neighbors, warnings, audit | `ALL_ROLES` | **Existing & Verified** |
| `POST` | `/api/v1/review/items/{review_id}/action` | `APPROVE`/`REJECT`/`REQUEST_INVESTIGATION`/`PIN_GCP` | `TRIAGE_ROLES` / `APPROVAL_ROLES` | **Existing** |
| `POST` | `/api/v1/review/items/{review_id}/rollback` | Rollback `APPROVED` to `RAW_BHUNAKSHA` | `APPROVAL_ROLES` | **Existing** |

---

## 2. Proposed Phase 6 Endpoints

| Method | Endpoint | Purpose | Required Role | Validation / Error Rules |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/logout` | Revoke current token (JTI denylist) | `ALL_ROLES` | `401` if invalid/expired |
| `GET` | `/api/v1/dashboard/summary` | Full executive KPIs (district/taluka/village filters) | `ALL_ROLES` | Returns `survey_verified_count=0` honestly |
| `GET` | `/api/v1/geography/tree` | State→District→Taluka→Village summary list | `ALL_ROLES` | Paginated (`limit<=200`) |
| `GET` | `/api/v1/villages/{village_id}` | Village detail, quality stats & seams | `ALL_ROLES` | `404` if unknown `village_id` |
| `GET` | `/api/v1/parcels/search` | Search by `gat_no`, `village_id`, `status` | `ALL_ROLES` | `limit<=100`; **zero `parcel_owners` fields** |
| `GET` | `/api/v1/parcels/{parcel_id}/versions` | Full geometry version history + lineage hashes | `ALL_ROLES` | `404` if missing |
| `GET` | `/api/v1/tiles/{layer}/{z}/{x}/{y}.pbf` | PostGIS `ST_AsMVT` vector tile stream | `ALL_ROLES` | `layer in {raw,v1,v2,approved,seams,gcps}`, `z in 8..20` |
| `GET` | `/api/v1/imagery` | Paginated `imagery_sources` & registration audit | `ALL_ROLES` | Filter by `provider`, `village_id` |
| `POST` | `/api/v1/analysis/jobs` | Enqueue Phase 4/5 analysis job (Celery) | `gis_engineer`, `qa_approver`, `admin` | Rejects duplicate active job (`409 Conflict`) |
| `GET` | `/api/v1/analysis/jobs` | List `processing_jobs` status & runtime | `ALL_ROLES` | Filter by `status`, `scope_type` |
| `GET` | `/api/v1/gcp` | List GCPs filtered by `split_role` & `source` | `ALL_ROLES` | Strictly separates `BENCHMARK_KMZ` vs `RTK_GNSS` |
| `POST` | `/api/v1/gcp/import` | Upload validated RTK/GNSS or Survey GCPs | `gis_engineer`, `qa_approver`, `admin` | Validates CRS, `split_role`, horizontal accuracy |
| `GET` | `/api/v1/gcp/accuracy-report` | RMSE, Mean, Median, P95, Max on `VALIDATE` pts | `ALL_ROLES` | Returns `UNVERIFIED_NO_GCP` if `n=0` |
| `POST` | `/api/v1/exports` | Enqueue async PII-free export (`GPKG`/`GeoJSON`/`KML`/`CSV`/`PDF`) | `operator`+ | `422` on invalid format/scope |
| `GET` | `/api/v1/exports/{export_id}/download` | Stream completed export artifact | `operator`+ | `404` if not ready; logged in `audit_logs` |
| `GET`/`POST`/`PATCH` | `/api/v1/admin/users` | Provision users, update roles, toggle `is_active`, reset password | `admin` | `403` non-admin; `scrypt` hash; writes `audit_logs` |
| `GET` | `/api/v1/admin/audit-logs` | Filterable immutable audit trail | `qa_approver`, `admin` | Paginated (`limit<=200`) |
| `GET` | `/api/v1/admin/health` | DB, PostGIS, Redis, Alembic rev & backup status | `admin` | Never returns secrets |
