# ACIS V6 Phase 6 — Master Repository & System Audit Report

**Audit Date:** `2026-12-16`  
**Scope:** Complete read-only audit of `acis_v6/` codebase, PostgreSQL/PostGIS (`acis_v6` at `127.0.0.1:5436`), APIs, UI, tests, and Phase 1–5.9 reports.  
**Status:** Planning & Audit Only (zero source edits, zero DB mutations, zero GitHub pushes).

---

## 1. Verified Baseline State

| Component | Verified State | Evidence / Notes |
|---|---|---|
| **Database Engine** | PostgreSQL `16.4` + PostGIS `3.4.3` | Docker `acis_v6_postgis`, port `127.0.0.1:5436`, Alembic `0002_phase4_planar_topology` |
| **Domain Tables** | `27` domain tables + `alembic_version` | `villages: 117`, `parcels: 57,800` (`51,922` `SQLITE_GAT`), `parcel_owners: 247,866` |
| **Geometry Versions** | `110,253` total rows | `RAW_BHUNAKSHA`: `51,922`, `CANDIDATE_ALIGNED v1`: `51,922`, `CANDIDATE_ALIGNED v2`: `531`, `HUMAN_APPROVED`: `0` |
| **Topology & Evidence** | Phase 4 + 5 persisted | `planar_vertices: 99,875`, `planar_edges: 151,460`, `parcel_adjacencies: 116,335`, `boundary_evidence: 483,133`, `ground_control_points: 139`, `imagery_sources: 243` |
| **Review Queue** | `6,829` `PENDING` items | `6,754` parcel reviews + `75` seam reviews; `0` `APPROVED`/`REJECTED` |
| **Users & Auth** | `0` rows in `users` table | `app/core/auth.py` implements `scrypt` + HMAC-SHA256 bearer tokens; `_DEFAULT_DEV_SECRET` fallback exists if `ACIS_AUTH_SECRET` is unset |
| **Backend API** | FastAPI `0.168.0` (`app/main.py` v0.5.8) | `8` routes: `/health/db`, `/review`, `/api/v1/auth/login`, `/auth/me`, `/review/dashboard`, `/review/queue`, `/review/parcels/{id}`, `/review/items/{id}/action`, `/review/items/{id}/rollback` |
| **Frontend UI** | `acis_v6/frontend` **MISSING** | Only `app/static/review_ui.html` (`209` lines, HTML5 `<canvas>` 3-way overlay; no Next.js, no MapLibre GL JS, no tile basemap) |
| **Background Jobs** | Redis/Celery **MISSING** | `processing_jobs` (`1,150` rows) has `celery_task_id` column, but `database/docker-compose.yml` only runs `postgis/postgis:16-3.4` |
| **Test Suite** | `79 / 79` pytest tests pass | Verified in Phase 5.9 (`20.15s`, `0` skipped, `0` failed) |

---

## 2. Feature Inventory Matrix

| Feature | Existing Status | Missing Work | Recommendation |
|---|---|---|---|
| **Cadastral Database** | **Existing & Verified** (`27` tables, PostGIS `3.4.3`, GiST indexes) | `users` has `0` rows; no MVT helper views; no dedicated `survey_checkpoints`/`export_jobs` tables if needed | **Preserve** core schema; add targeted additive migrations only where justified |
| **GIS Map Viewer** | **Partial** (`review_ui.html` 209-line `<canvas>` viewer) | Next.js + MapLibre GL JS workspace, MVT vector tiles, raster basemaps, layer controls, identify/measure | **Propose** new `acis_v6/frontend` + PostGIS `ST_AsMVT` tile endpoint |
| **Village Management** | **Partial** (`villages` table + dashboard summary) | State→District→Taluka→Village API endpoints, search/filter, village status detail pages | **Propose** read/admin geography APIs & Explorer UI |
| **Gat / Parcel Management** | **Partial** (`parcels`, `parcel_geometry_versions`, `/review/parcels/{id}`) | Global Gat search, full version history timeline, neighbor links, restricted owner workflow | **Propose** dedicated Parcel Explorer API & UI (strictly PII-gated) |
| **Imagery Management** | **Existing Backend / Missing UI** (`imagery_registry.py`, `243` rows) | Imagery catalog API, footprint map overlay, provider/date filter, registration audit UI | **Preserve** backend engine; expose read-only API & MapLibre layer |
| **Geometry Analysis** | **Existing & Verified** (`app/gis/*`, `app/alignment/*`, 117 villages run) | On-demand async job trigger API, job queue (Redis/Celery or worker), progress UI | **Preserve** Phase 4/5 algorithms untouched; wrap in job orchestration |
| **Human Review** | **Existing & Partially Verified** (`/api/v1/review/*`, `6,829` pending) | Live authenticated multi-role E2E test, seam-specific UI view, evidence/neighbor overlay | **Improve** UI & add live RBAC tests; keep workflow rules intact |
| **Survey Control (GCP)** | **Existing Backend / Missing UI** (`gcp_ingestion.py`, `139` visual rows, `0` RTK) | RTK/GNSS CSV/GeoJSON upload API, `FIT`/`VALIDATE`/`AUDIT` split enforcement UI, accuracy dashboard | **Propose** Survey Control module; strictly separate visual vs RTK |
| **Reports & Exports** | **Existing CLI / Missing API** (`exporters.py`, `comparison_exporter.py`) | Async export API (GPKG, GeoJSON, KML/KMZ, CSV, PDF), download history, PII-filter enforcement | **Improve** via async export service & role-gated endpoints |
| **User Management** | **Partial** (`users` table + `auth.py` `scrypt`/HMAC; `0` rows) | Admin user CRUD/activation/role API, password reset, token revocation, fail-closed `ACIS_AUTH_SECRET` | **Securely Complete** before any live deployment |
| **Audit Monitoring** | **Existing Table / Missing UI** (`audit_logs`: `1,150` rows) | Filterable Audit Log API & UI viewer, export audit trail, immutable append-only trigger | **Propose** Audit Explorer API & UI |
| **Executive Dashboard** | **Partial** (`DashboardSummaryResponse` for review only) | Taluka/District KPIs, epistemic separation banner, quality/GCP coverage charts | **Propose** full Executive Dashboard API & Next.js view |
