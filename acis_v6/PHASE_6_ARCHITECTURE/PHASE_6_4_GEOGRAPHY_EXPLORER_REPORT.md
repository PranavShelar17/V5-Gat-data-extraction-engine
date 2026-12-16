# ACIS V6 Subphase 6.4 — Geography Explorer Report

- **Endpoint:** `GET /api/v1/geography/tree` (`district_id`, `taluka_id`, `village_search`, `limit<=200`, `offset`) and `GET /api/v1/villages/{village_id}`.
- **UI Pages:** `/geography` (`src/app/geography/page.tsx`) and `/villages/[id]` (`src/app/villages/[id]/page.tsx`).
- **Features:** Live PostgreSQL District → Taluka → Village cascading filters, village search, pagination (`25`/page), quality category breakdown, and direct "Open in Map" (`/map?village_id=...`) navigation.
