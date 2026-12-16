# ACIS V6 Phase 6 — Implementation Roadmap

Phase 6 is divided into **7 sequential, independently testable subphases**, each gated by automated tests and explicit user approval.

| Subphase | Name & Objective | Dependencies | Key Deliverables / Scope | Complexity | Approval Gate |
|---|---|---|---|---|---|
| **6.1** | **Security Hardening, User Admin & Live RBAC Verification** | Phase 5.9 | Fail-closed `ACIS_AUTH_SECRET`, migration `0003` (`token_revocations`, `export_jobs`), `/api/v1/admin/users`, `/auth/logout`, `/admin/audit-logs`, `/admin/health`, live multi-role HTTP verification | Medium | **Recommended First Subphase** — Required before any live multi-user UI |
| **6.2** | **Next.js Frontend Foundation & Executive Dashboard** | 6.1 | Scaffold `acis_v6/frontend` (Next.js, TS, Tailwind), `/login`, `/dashboard` (Modules A & H admin pages), epistemic status banner | Medium | User sign-off on UI & auth flow |
| **6.3** | **PostGIS MVT Vector Tiles & GIS Map Workspace** | 6.2 | `/api/v1/tiles/{layer}/{z}/{x}/{y}.pbf`, MapLibre GL JS `/map` workspace, layer toggles, opacity, identify, measure | High | Tile latency & viewport tests pass |
| **6.4** | **Administrative Geography & Parcel Explorer** | 6.1, 6.2 | `/api/v1/geography/*`, `/api/v1/parcels/*`, `/geography`, `/villages/[id]`, `/parcels/[id]` (version timeline, PII-free) | Medium | Zero-PII & search pagination tests |
| **6.5** | **Upgraded Human Review Workbench (MapLibre)** | 6.3 | Upgrade `/review` inside Next.js with MapLibre 3-way swipe/overlay, neighbor context, `CONFLICT_FLAGGED` seam inspector | Medium | All Phase 5.8 + 6.5 review tests pass |
| **6.6** | **Survey / RTK-GNSS Control & Async Analysis (Redis/Celery)** | 6.1, 6.3 | Redis + Celery in `docker-compose.yml`, `/api/v1/gcp/*`, `/api/v1/analysis/jobs`, `/survey-gcp`, `/analysis`, `/imagery` | High | `FIT`/`VALIDATE`/`AUDIT` isolation tests |
| **6.7** | **Reports, Async GIS Exports & Phase 6 Acceptance** | 6.6 | `/api/v1/exports/*` (`GPKG`, `GeoJSON`, `KML/KMZ`, `CSV`, `PDF`), `/exports`, full E2E + load + security acceptance | Medium | Final Phase 6 acceptance gate |
