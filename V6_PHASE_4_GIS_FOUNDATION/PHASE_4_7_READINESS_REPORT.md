# Phase 4.7 Readiness Report — Module 7: Village Seam Analysis & Historical Baseline

**Date:** 2026-12-14  
**Prerequisites:** Phases 4.1–4.6 complete and verified (`32 / 32` pytest passed; `117 / 117` Baramati villages validated with `0` unindexed overlaps and `0.0 m` raw vertex shift)  
**Target Module:** `acis_v6/backend/app/gis/village_seams.py` (`Module 7` per `07_VILLAGE_SEAM_ANALYSIS_DESIGN.md`)  
**Schema Impact:** Zero PostgreSQL schema changes in Phase 4.7 (Alembic migration waits for approved Stage 4.8)

---

## 1. Readiness Context for Phase 4.7

Phase 4.5 profiled **`30,148` outer village-border parcels** across `34,690` `VILLAGE_PERIMETER` planar edges, ready for cross-village seam extraction against neighboring Baramati villages in metric UTM (`EPSG:32643`) alongside read-only overlay comparison with preserved V5 seam audit findings (`Baramati_V5_Seam_Validation_Report.csv`).

---

## 2. Proposed Implementation Plan for Phase 4.7 (`village_seams.py`)

1. **Candidate Cross-Village Pair Discovery (`ST_DWithin` / `STRtree` `<= 150.0 m` on Village Unions):**
   - Inspect adjacent and near-adjacent village pairs `(village_a < village_b)` strictly from `RAW_BHUNAKSHA` UTM processing copies (`0.0 m` vertex shift), preserving `Karanje <-> Waghalwadi`'s `~130 m` wide Nira canal/river belt alongside touching borders.
2. **Segment & Conflict Classification (`analyze_village_seam`, `analyze_taluka_seams`):**
   - `SHARED_EDGE` — coincident/tight shared border segments (`<= 0.5 m` tolerance) with length, border parcel IDs, and endpoint mismatch metrics (e.g., `Late <-> Malwadi_Late` clean `~2,711.87 m` raw border).
   - `BORDER_OVERLAP` — exact 2D overlap polygon intersection (`area_sqm`, `area_ha`, intersecting `Gat` lists & lineage on both villages — capturing pre-existing raw sheet conflicts such as `Jalgaon_KP <-> Sayambachiwadi`, `Karhati <-> Jalgaon_Supe`, `Sayambachiwadi <-> Lonibhapkar`).
   - `BORDER_GAP` — uncovered gap zones between facing outer borders (`0.5–25 m` border gaps vs `25–150 m` wide canal/river corridor separations).
   - `ENDPOINT_MISMATCH`, `DUPLICATE_SEGMENT`, and `DISCONNECTED_SEGMENT` metrics using Hausdorff / endpoint separation along facing border segments.
3. **Read-Only V5 Audit Comparison:**
   - Locate and parse `Baramati_V5_Seam_Validation_Report.csv` strictly read-only (if present on disk, with full graceful fallback on synthetic inputs) to contrast *Raw BhuNaksha Seam State* vs *V5 Post-Alignment Audit* cleanly without modifying V5 CSVs (`RAW_SOURCE_CONFLICT` vs `V5_ALIGNMENT_ARTIFACT` vs `MISSING_CORRIDOR_OR_DRIFT`).
4. **Automated Tests (`tests/test_phase4_7_village_seams.py`):**
   - Synthetic pairs covering clean shared seam, border overlap + intersected Gat provenance, border crack gap, `130 m` river corridor separation, and V5 audit reconciliation mapping.
   - Live read-only checks covering `Jalgaon_KP <-> Sayambachiwadi`, `Karhati <-> Jalgaon_Supe`, `Late <-> Malwadi_Late`, `Karanje <-> Waghalwadi`, and full `117`-village Baramati seam scan + complete `pytest -v` regression.
5. **Protection Compliance:** Zero clipping, zero auto-alignment, zero PostGIS/Alembic modifications, zero V5/V6 algorithm edits, zero GitHub pushes.

---

## 3. Approval Request

Phase 4.6 is complete and verified. **Do you explicitly approve proceeding with Phase 4.7 (`Village Seam Analysis` in `acis_v6/backend/app/gis/village_seams.py`)?**
