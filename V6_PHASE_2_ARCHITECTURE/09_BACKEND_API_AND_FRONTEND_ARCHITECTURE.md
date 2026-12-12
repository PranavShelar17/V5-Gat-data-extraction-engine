# 09 — Backend API (FastAPI) & Frontend GIS Dashboard (Next.js + MapLibre)

> **Phase 2 Scope Note:** Architecture and contract specification only. No API endpoints or UI components are implemented in Phase 2.

---

## 1. FastAPI Backend Architecture (Layer 9)

### Modular Backend Package Layout
- `auth/` — JWT / OAuth2 authentication, password hashing, RBAC dependency guards (`require_role(...)`).
- `admin/` — States, Districts, Talukas, Villages CRUD and hierarchy navigation.
- `ingestion/` — Multipart upload (KML/KMZ/SHP/GPKG/SQLite/GeoTIFF), CRS detection, provenance registration.
- `parcels/` — Parcel search by `gat_no`, geometry version retrieval, PII-guarded 7/12 holder views (`qa_approver`/`admin` only).
- `gcps/` — GCP upload (RTK CSV / QGIS KML), `fit/validate/audit` split assignment, spatial spread diagnostics.
- `jobs/` — Celery task dispatch & WebSocket/SSE progress tracking for alignment, GeoAI, topology, and global seam runs.
- `tiles/` — Dynamic Mapbox Vector Tiles (`ST_AsMVT` directly from PostGIS `GIST`-indexed tables) for smooth 58k+ polygon rendering.
- `review/` — `NEEDS_REVIEW` / `UNRESOLVED` queue, seam conflict resolution, approve/reject endpoints writing `audit_logs`.
- `reports/` — Streaming CSV/JSON/PDF audits + Master KMZ / indexed GPKG / per-Gat KML export jobs.

### Representative API Endpoints

| Domain | Method & Path | Purpose | Role Required |
|---|---|---|---|
| **Auth** | `POST /api/v1/auth/login` | Issue JWT access & refresh tokens | Public |
| **Villages** | `GET /api/v1/villages?taluka_id=13&status=NEEDS_REVIEW` | List villages with validation & seam metrics | `viewer+` |
| **Parcels** | `GET /api/v1/parcels/{parcel_id}/versions` | Compare `RAW_BHUNAKSHA` vs `V6_ALIGNED` vs `HUMAN_APPROVED` GeoJSON | `viewer+` |
| **Tiles** | `GET /api/v1/tiles/{layer}/{z}/{x}/{y}.pbf` | Serve PostGIS MVT tiles (`raw`, `aligned`, `evidence`, `seams`, `gcps`) | `viewer+` |
| **Uploads** | `POST /api/v1/datasets/upload` | Ingest KML/KMZ/SHP/GPKG/RTK CSV with SHA-256 & CRS check | `gis_engineer+` |
| **GCPs** | `POST /api/v1/villages/{id}/gcps` | Add/pin GCP pairs (`orig_xy`, `target_xy`, `accuracy_m`, `source`) | `operator+` |
| **Alignment** | `POST /api/v1/jobs/align` | Trigger async Celery alignment (`{village_ids, config_id, use_multidate}`) | `gis_engineer+` |
| **Seams** | `POST /api/v1/jobs/reconcile-seams` | Launch global `lsqr` seam optimization across selected taluka/block | `gis_engineer+` |
| **Review** | `POST /api/v1/reviews/{review_id}/decision` | Approve/reject flagged Gat or seam (`APPROVED`, `REJECTED`, `REPIN`) | `qa_approver+` |
| **Exports** | `POST /api/v1/exports/deliverables` | Build Master KMZ, indexed GPKG, or Gat KML zip from PostGIS | `gis_engineer+` |
| **Audit** | `GET /api/v1/audit-logs?entity_type=village&entity_id=...` | Immutable chronological audit trail | `qa_approver+` |

---

## 2. Next.js + MapLibre GL JS Frontend Architecture (Layer 10)

Replaces the standalone static `view_cadastral_map.html` prototype with a role-aware web GIS workspace:

### Core MapLibre GIS Capabilities
- **Hierarchy Explorer & Search:** State → District → Taluka → Village drill-down + instant `gat_no` search.
- **Multi-Layer Toggle & Swipe Comparison:**
  - Base imagery switcher (`Google Satellite`, `ESRI World Imagery`, `Sentinel-2`)
  - Overlay toggles: `Original Raw (Red)`, `V6 Aligned (Green)`, `Roads & Canals (Cyan)`, `Multi-Date Bund Evidence Heatmap`, `Cross-Village Seams`, `GCP Pins & Displacement Vectors`, and `Overlap / Gap Error Highlights`.
- **Two Tailored User Workflows:**
  1. **Technical GIS Engineer Mode:** Inspect vertex residuals, view per-Gat area change & Jacobian distortion heatmaps, interactively pin/drag GCP pairs directly on satellite imagery, inspect `13` seam conflicts, and trigger re-alignment jobs.
  2. **Non-Technical Administrator / QA Mode:** Simplified triage queue showing ranked top `5–10%` `NEEDS_REVIEW` / `UNRESOLVED` Gats and village readiness cards (`VERIFIED` vs `VISUALLY_ALIGNED`), one-click **Approve / Reject / Request Survey** actions, and downloadable PDF/Excel/KMZ deliverables.
