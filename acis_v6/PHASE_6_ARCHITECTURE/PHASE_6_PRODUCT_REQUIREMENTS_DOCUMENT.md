# ACIS V6 Phase 6 — Product Requirements Document (PRD)

**Product:** ACIS V6 — Autonomous Cadastral Intelligence System  
**Pilot Scope:** Baramati Taluka (`117` villages, `51,922` `SQLITE_GAT` parcels)  
**Target Scale:** Maharashtra-wide multi-district expansion (`500+` villages, `500,000+` parcels)

---

## 1. Product Vision & Epistemic Principles

ACIS V6 is an enterprise, auditable cadastral workflow platform—not a static map viewer or automatic boundary editor. Every product capability must enforce:
1. **Immutability of Source:** `RAW_BHUNAKSHA` (`51,922` rows) and legacy SQLite remain permanently read-only.
2. **Epistemic Honesty:** Never combine *Geometric Validity*, *Topological Consistency*, *Visual Correspondence*, *Relative Alignment Quality*, *Independent Positional Accuracy (`VERIFIED`)*, and *Human Approval (`HUMAN_APPROVED`)* into a single misleading accuracy percentage.
3. **Human Accountability:** AI/GeoAI produces candidate geometries only; human promotion requires authenticated RBAC approval with reason and audit trail.
4. **PII Isolation:** `parcel_owners` (`247,866` 7/12 holder records) must never appear in general map tiles, review queues, or public exports.

---

## 2. User Personas & Role Matrix

| Role | Primary Responsibilities | Restricted Actions |
|---|---|---|
| `viewer` | Read dashboards, browse geography/map, inspect parcel comparisons & audit status | Cannot edit, reject, approve, pin GCPs, or view 7/12 PII |
| `operator` | Triage review queue, flag/reject invalid candidates, request investigation, run read-only diagnostics | Cannot promote `HUMAN_APPROVED`, rollback, or manage users |
| `gis_engineer` | All `operator` actions + run analysis jobs, pin `QGIS_PIN`/GCPs, approve/promote, rollback, upload survey datasets | Cannot manage users or system secrets |
| `qa_approver` | Independent QA sign-off, approve/reject/rollback `P0_CRITICAL` & `CONFLICT_FLAGGED` seams, audit verification | Cannot modify system config or user roles |
| `admin` | Provision/deactivate users, assign roles, monitor system health/backups, view full audit logs | Operational/security admin; actions logged in `audit_logs` |

---

## 3. Core Platform Modules (A–H)

- **Module A — Executive Dashboard:** District/Taluka/Village KPIs (Raw, Candidate v1/v2, Pending, `HUMAN_APPROVED`, `VERIFIED`, P0/P1/P2 counts, 75 seam conflicts, RTK coverage). Explicitly displays `UNVERIFIED_NO_GCP` when `RTK_GNSS`/`SURVEY_RECORD` count is `0`.
- **Module B — Administrative Geography & Parcel Explorer:** Hierarchical drill-down `State → District → Taluka → Village → Gat Number` with version timeline (`RAW` → `v1` → `v2` → `HUMAN_APPROVED`), adjoining parcels, area/perimeter deltas, and evidence links.
- **Module C — Professional GIS Map Workspace:** MapLibre GL JS interactive workspace consuming PostGIS MVT vector tiles (`/api/v1/tiles/...`) + WMS/WMTS/satellite basemaps, layer toggles/opacity, identify tool, 3-way swipe/overlay comparison, distance/area measurement.
- **Module D — Automated GIS Analysis Orchestration:** Trigger and monitor existing Phase 4/5 engines (quality, planar graph, adjacency, gaps/overlaps/slivers, seams, evidence, alignment) via async background jobs (`processing_jobs`).
- **Module E — Human Review & Adjudication Workbench:** Enhanced P0/P1/P2 + village-seam queue, neighbor context, evidence display, `APPROVE` / `REJECT` / `REQUEST_INVESTIGATION` / `PIN_GCP` / `ROLLBACK` (no unapproved bulk approval).
- **Module F — Survey & Ground Control Management:** Dedicated RTK/GNSS, Total Station, and Survey Record ingestion with strict `FIT` / `VALIDATE` / `AUDIT` split enforcement, RMSE/Median/P95/Max accuracy reporting, and visual-vs-survey isolation.
- **Module G — Reports & GIS Exports:** Role-gated, PII-stripped async exports in `GPKG`, `GeoJSON`, `KML/KMZ`, `CSV`, and `PDF` village/taluka status reports.
- **Module H — User, Security & Administration:** User provisioning, `scrypt` password resets, RBAC management, `ACIS_AUTH_SECRET` enforcement, audit-log explorer, and backup/health monitoring.
