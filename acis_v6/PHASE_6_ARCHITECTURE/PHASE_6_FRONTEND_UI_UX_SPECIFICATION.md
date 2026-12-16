# ACIS V6 Phase 6 — Frontend & UI/UX Specification

**Recommended Stack:** Next.js (App Router) + React 18 + TypeScript + Tailwind CSS + MapLibre GL JS.  
**Current State:** **Missing** (`acis_v6/frontend` does not exist; only `app/static/review_ui.html` 209-line `<canvas>` prototype exists).

---

## 1. Design System & Global Chrome

- **Layout:** Left collapsible navigation rail (`240px`), top context bar (Breadcrumb + Epistemic Status Pill `UNVERIFIED_NO_GCP` / `RTK_VERIFIED` + Authenticated User/Role badge + Logout), main workspace.
- **Accessibility & Responsiveness:** WCAG 2.1 AA contrast, keyboard-accessible table/map controls, desktop-first (`>=1280px`) split-pane GIS layouts collapsing gracefully to stacked panels on tablet/mobile.

---

## 2. Complete 14-Page Inventory

| # | Page / Route | Purpose | Allowed Roles | Key Components & APIs | States & Security |
|---|---|---|---|---|---|
| 1 | `/login` | Sign in & session start | Public | Username/password form -> `POST /api/v1/auth/login` | Loading spinner, 401 inline error, no default credentials in UI |
| 2 | `/dashboard` | Executive KPIs & epistemic status | `ALL_ROLES` | KPI cards, village progress chart, P0/P1/P2 & seam breakdown -> `GET /api/v1/dashboard/summary` | Empty/error banners; never shows fake accuracy % when `RTK=0` |
| 3 | `/geography` | State→District→Taluka→Village tree | `ALL_ROLES` | Searchable hierarchy table, status badges -> `GET /api/v1/geography/*` | Loading skeleton, empty search state |
| 4 | `/villages/[id]` | Village overview & quality metrics | `ALL_ROLES` | Village stats, seam list, pending review link -> `GET /api/v1/villages/{id}` | Shows `CONFLICT_FLAGGED` seams clearly |
| 5 | `/parcels` & `/parcels/[id]` | Gat search & parcel lineage detail | `ALL_ROLES` | Gat search, `RAW`/`v1`/`v2` timeline, neighbors -> `GET /api/v1/parcels/*` | **PII excluded** (`parcel_owners` never fetched here) |
| 6 | `/map` | Full-screen GIS Map Workspace | `ALL_ROLES` | MapLibre GL JS, MVT layers (Raw, v1, v2, Seams, GCPs), WMS/Sat toggle, opacity, identify, measure -> `/api/v1/tiles/{layer}/{z}/{x}/{y}.pbf` | Viewport-only loading; layer error fallback |
| 7 | `/imagery` | Imagery registry & registration audit | `ALL_ROLES` | Provider/date table, footprint map, Google–ESRI disagreement flags -> `GET /api/v1/imagery` | Explicitly marks unknown acquisition dates |
| 8 | `/analysis` | Automated GIS analysis jobs | `gis_engineer`, `qa_approver`, `admin` | Job trigger modal (village/scope), Celery status table, logs -> `GET/POST /api/v1/analysis/jobs` | Read-only for `viewer`/`operator`; disables duplicate runs |
| 9 | `/review` | Human Review & Adjudication Workbench | `ALL_ROLES` (actions role-gated) | P0/P1/P2 queue, MapLibre 3-way compare, neighbor/evidence panel, Approve/Reject/Investigate/Pin GCP/Rollback -> `/api/v1/review/*` | Disables Approve/Rollback for `viewer`/`operator`; no bulk approve |
| 10 | `/survey-gcp` | RTK/GNSS & Survey Control Manager | `ALL_ROLES` (upload `gis_engineer`+) | `FIT`/`VALIDATE`/`AUDIT` tabs, CSV/GeoJSON upload, RMSE/P95 metrics -> `/api/v1/gcp/*` | Strict visual vs RTK separation badge |
| 11 | `/exports` | Reports & GIS Exports | `ALL_ROLES` (generate `operator`+) | Format selector (`GPKG`, `GeoJSON`, `KML/KMZ`, `CSV`, `PDF`), job history, download -> `/api/v1/exports/*` | PII-free export attestation badge |
| 12 | `/admin/users` | User & Role Management | `admin` | User table, create user, role dropdown, activate/deactivate, reset password -> `/api/v1/admin/users/*` | `403` for non-admin; password never returned |
| 13 | `/admin/audit` | Immutable Audit Log Viewer | `qa_approver`, `admin` | Filterable `audit_logs` table (user, action, entity, before/after hash) -> `/api/v1/admin/audit-logs` | Read-only append-only display |
| 14 | `/admin/settings` | System Health & Backup Monitor | `admin` | DB/PostGIS/Redis health, Alembic rev, latest `pg_dump` status -> `/api/v1/admin/health` | Never exposes raw secrets or `.env` values |
