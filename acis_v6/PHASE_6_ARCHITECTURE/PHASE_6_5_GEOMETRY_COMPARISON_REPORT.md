# ACIS V6 Subphase 6.5 — Geometry Comparison Report

- **Comparison Modes (`ReviewMapCompare.tsx`):**
  - **Overlay Mode:** Single MapLibre canvas toggling `RAW SOURCE GEOMETRY` (`#f59e0b`), `V1 CANDIDATE` (`#06b6d4`), `V2 CANDIDATE` (`#a855f7`), `HUMAN APPROVED` (`#10b981`, shown only if genuine record exists), and `Neighbors` (`#94a3b8`) with opacity slider.
  - **Side-by-Side Mode:** Two pan/zoom-synchronized MapLibre canvases comparing `RAW SOURCE GEOMETRY` (left) vs `CANDIDATE V1 / V2` (right).
- **Difference Analysis:** Displays `area_sqm`, `area_change_pct`, `utm_clearance_m`, `is_valid_geom`, `source_authority`, neighbor count, seam diagnostics, and explicit `"Not available"` for unverified survey positional error.
