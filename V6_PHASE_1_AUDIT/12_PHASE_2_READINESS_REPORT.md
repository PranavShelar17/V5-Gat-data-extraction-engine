# 12 — Phase 2 Readiness Report

## 1. Missing Information & Data Prerequisites

1. **Independent Survey / RTK GCPs (`CRITICAL`):** `116 / 117` Baramati villages lack independent ground truth (`07_GCP_AVAILABILITY_AUDIT.md`). Even `Malegaon_Khurd` relies on a manual visual KMZ (`final_gat_mmkh.kmz`) rather than RTK/DGPS coordinates.
2. **Offline OSM / PMGSY Road & Canal Extract:** Live Overpass API mirrors timed out (`502` / `20s` timeout) during audit testing. An offline Maharashtra `.osm.pbf` extract + official irrigation canal shapefile is needed for reliable macro-infrastructure anchoring.
3. **Imagery Acquisition Dates:** Current tile caches (`data_cache/`) do not record capture timestamps, preventing true seasonal phenology verification.
4. **7/12 Border-Claim Resolution for Duplicate Seams:** Official taluka/village boundary confirmation is needed for `Jalgaon_KP <-> Sayambachiwadi` (`7.03 Ha` overlap) and `Late <-> Malwadi_Late` (`0.51 Ha` overlap).
5. **Remaining Pune Talukas:** SQLite currently holds `0` fields for 10/13 Pune talukas (`51.1%` complete in Indapur, `1` village in Junnar).

---

## 2. Critical Architectural Decisions Required Before Phase 2

1. **PostgreSQL + PostGIS Provisioning:** Confirm target PostgreSQL/PostGIS host, `GDAL`/`osgeo` availability in V6 runtime (not installed in current `.venv`), and migration strategy from `03_Processed_GIS/soilpilot_cadastral.sqlite`.
2. **GCP Collection Workflow:** Decide between rapid manual pinning (`6–8` perimeter + interior landmarks per village in QGIS/MapLibre, `~4 hrs` for 116 villages) vs. automated offline OSM PBF + partial manual review.
3. **Accuracy Acceptance Gate:** Confirm numeric thresholds for `VERIFIED` status (e.g., `median <= 5 m`, `p95 <= 12–15 m`, `overlaps = 0`, `gaps = 0`, `|area_change| <= 1.5%`).
4. **Compute & GPU Availability:** Decide whether Release 1 runs CPU-only multi-date persistence (`ESRI + Google`) or provisions a PyTorch GPU environment (`torch` is not installed in `.venv`) for U-Net/DeepLabV3+ training.

---

## 3. Technical Dependencies & Unresolved Risks

- **Micro-Sliver Folding Under Vertex Snapping:** Early V6 prototype tests on `Pinglewasti` showed that raw SQLite/WMS overlaps produce thin slivers that can fold when vertices move, forcing global snap damping back to `0 m`. Absorbing slivers cleanly into neighbor faces in Stage 1 (`PostGIS Topology`) is mandatory.
- **Noisy Single-Date Bund Model:** `bund_detector_v4_numpy.npz` (`0.727` gold AUC) will continue mis-aligning crop rows until multi-date edge persistence and/or a spatial U-Net is validated on `>= 10` separated villages.
- **External Upload Dependency:** `final_gat_mmkh.kmz` currently resides outside the project workspace (`C:\Users\Admin\.gemini\antigravity\brain\7ed02b22...`). It must be archived inside the V6 canonical reference store.

---

## 4. Recommended Phase 2 Activities (Execution Sequence)

1. **Provision PostGIS & Migrate Canonical Data:** Deploy extended `postgis_schema_soilpilot.sql` with geometry versioning; ingest `03_Processed_GIS/soilpilot_cadastral.sqlite` (`85,386` fields) and archive `final_gat_mmkh.kmz`.
2. **Audit & Resolve Border Duplicates:** Cross-check `Jalgaon_KP <-> Sayambachiwadi` (`7.03 Ha`) and the `5` overlap seams against 7/12 village codes.
3. **Build Raw-Space Shared-Arc Topology (`Stage 1`):** Replace `cv2.dilate` WMS recovery with thinning + distance transform; node all 117 villages into shared vertices/edges/faces and absorb `< 150 m²` micro-slivers cleanly.
4. **Load Offline OSM PBF + Collect Perimeter GCPs (`Stage 2`):** Pair automated road/canal matching with 6–8 spread-out GCPs for priority/high-error villages (`Malegaon_Khurd` holdout gate first!).
5. **Deploy Multi-Date Edge Persistence (`Stage 3`) + Global `lsqr` Seam Solver (`Stages 4–5`)** before running taluka-wide validation.
