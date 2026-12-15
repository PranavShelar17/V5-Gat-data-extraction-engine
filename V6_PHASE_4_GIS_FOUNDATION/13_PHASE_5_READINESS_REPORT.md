# 13 — Phase 5 Readiness Report (Planar Baseline to Future Ground Alignment)

Once Phases `4.1` through `4.9` are executed and signed off, Phase 4 supplies five indispensable inputs required before **Phase 5 (Constrained Alignment & Ground Matching)** can safely move a single coordinate:

1. **Verified `RAW_BHUNAKSHA` Baseline + Exclusion List:** Distinguishes clean parcels (`51,922`) from broken source geometries (`9` SQLite self-intersections) and collapsed 7/12 mismatches (`Chandgudewadi 369/370`), ensuring alignment algorithms never amplify pre-existing digitization errors.
2. **Pre-Alignment Raw Planar Graph (`PLANAR_RAW`):** Guarantees future vertex-displacement solvers operate on unique canonical vertices and shared edges rather than corrupting shared neighbor borders via polygon-by-polygon clipping.
3. **Baseline Internal Overlap & Gap Inventory (`RAW` vs `FUTURE_ALIGNED`):** Establishes the exact raw starting counts (including `Malegaon_Khurd` `1,891.41 m²`, `Sayambachiwadi` `4,718.87 m²`) so Phase 5 proves zero *new* overlaps/slivers were introduced during ground warping.
4. **Separated Seam Conflict Catalogue (`RAW` vs `V5` vs `TARGET`):** Separates the `9` raw SQLite source-overlap pairs (`66.50 Ha`, led by `Sayambachiwadi` & `Jalgaon_KP`) from the `~253` clean border seams and `~130 m` wide missing corridors (`Karanje <-> Waghalwadi`), preventing simultaneous global `lsqr` seam optimization from merging conflicting village tax claims blindly.
5. **Visual Review Layers Ready for QGIS & MapLibre:** Delivers indexed `.gpkg`, `.geojson`, and `.kmz` overlays for human QA verification and GCP pinning before any alignment transformation is approved.
