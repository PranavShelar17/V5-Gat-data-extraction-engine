# ACIS V6 Subphase 6.4 — Parcel Search & Details Report

- **Endpoints:** `GET /api/v1/parcels/search` (`gat_no`, `village_id`, `parcel_kind`, `limit<=100`, `offset`) and `GET /api/v1/parcels/{parcel_id}/detail`.
- **UI Pages:** `/parcels` (`src/app/parcels/page.tsx`), `/parcels/[id]` (`src/app/parcels/[id]/page.tsx`), and live Gat Search inside `MapWorkspace.tsx`.
- **Ambiguity Protection:** Sets `ambiguous_across_villages: true` when matching Gat numbers span multiple villages, displaying village name & code on every result.
- **Area Clarity:** Explicitly labels `recorded_area_ha` as raw source attribute distinct from computed polygon `area_sqm`.
