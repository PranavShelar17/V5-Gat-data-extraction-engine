# ACIS V6 Subphase 6.3 — Map Workspace UI/UX Report

## 1. MapLibre GL JS Workspace (`src/components/MapWorkspace.tsx`)
- **Navigation & Controls:** Centered on Baramati (`[74.5768, 18.1516]`), `z8–z20`, `NavigationControl`, `ScaleControl` (metric), live cursor lon/lat + zoom readout, loading indicator, and dismissible error banner.
- **Authenticated Tile Fetching:** `transformRequest` injects `Authorization: Bearer <token>` for all `/api/v1/tiles/` requests.
- **Cartography & Layer Differentiation:**
  - `villages`: dashed `#cbd5e1`
  - `raw` (`RAW_BHUNAKSHA`): `#f59e0b` (amber) + Gat labels at `minzoom: 14`
  - `v1` (`CANDIDATE_ALIGNED v1`): `#06b6d4` (cyan)
  - `v2` (`CANDIDATE_ALIGNED v2`): `#a855f7` (violet)
  - `approved` (`HUMAN_APPROVED`): `#10b981` (emerald, hidden when count = `0`)
  - `seams`: `#ef4444` (red)
- **Feature Selection & Epistemic Notice:** Clicking any parcel highlights it in white and opens the inspector (`gat_no`, `village_name_en`, `stage`, `version_no`, `parcel_kind`, `area_sqm`, `review_status`, `source_authority`, zero PII) with explicit notice that geometry is read-only and not survey-verified.
- **Limitation:** Headless browser screenshot capture was not run during this build; compilation and bundle checks passed via `tsc --noEmit` and `next build`.
