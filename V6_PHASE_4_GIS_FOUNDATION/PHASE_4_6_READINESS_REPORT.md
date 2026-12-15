# Phase 4.6 Readiness Report — Modules 5 & 6: Gap, Overlap & Sliver Detection

**Date:** 2026-12-14  
**Prerequisites:** Phase 4.1 (`precision.py`), Phase 4.2 (`raw_geometry.py`), Phase 4.3 (`geometry_quality.py`), Phase 4.4 (`planar_graph.py`), and Phase 4.5 (`adjacency.py`) verified (`29 / 29` pytest passed; `117 / 117` Baramati villages profiled)  
**Target Modules:** `acis_v6/backend/app/gis/topology_issues.py` (`Module 5`) & `acis_v6/backend/app/gis/sliver_detector.py` (`Module 6`) per `06_GAP_OVERLAP_AND_SLIVER_DETECTION.md`  
**Schema Impact:** Zero PostgreSQL schema changes in Phase 4.6 (Alembic migration remains gated for Stage 4.8)

---

## 1. Empirical Readiness Inputs from Phases 4.3–4.5

Phase 4.4 and 4.5 quantified the exact raw topology baseline across all `117` Baramati villages that Modules 5 and 6 will inspect cleanly without mutating geometry:
1. **`1,050` `ENCLOSED_GAP_FACE` regions** already isolated via planar noding (led by `Bhondvewadi` `35` gaps = `357,560.05 m²`, `Karhati` `32` = `240,683.68 m²`, `Dorlewadi` `31` = `228,596.34 m²`, `Morgaon` `29` = `314,716.97 m²`).
2. **`262` `OVERLAP_FACE` regions** (`247` pure `OVERLAP` + `11` `SHARED_EDGE_AND_OVERLAP` parcel pairs; led by `Dorlewadi` `12.65 Ha`, `Pandare` `10.75 Ha`, `Undawadi_KP` `9.27 Ha`, plus `Malegaon_Khurd` `1,891.41 m²`).
3. **`52` small parcels (`< 100 m²`, including `4` `< 10 m²`)** plus elongated thinness candidates ready for multi-metric morphometric classification without deleting legitimate small parcels.

---

## 2. Proposed Implementation Plan for Phase 4.6

### A. Module 5 — Independent Gap & Overlap Detection (`app/gis/topology_issues.py`)
1. **Enclosed Gap Detection & Classification:**
   - Consume `VillagePlanarGraph.faces` (`ENCLOSED_GAP_FACE`) cross-checked with incident parcel lineage from `VillageAdjacencyReport`:
     - `GAP_SLIVER` (`0.05 m² <= area < 250 m²` or Polsby-Popper compactness `< 0.15`)
     - `LARGE_UNCOVERED_GAP` (`area >= 250 m²`, e.g., unnumbered public road/canal corridors or missing Gats)
     - `MICRO_GAP_NOISE` (`area < 0.05 m²` retained for diagnostics, clearly below cadastral edit threshold)
2. **Independent `STRtree` Pairwise Overlap Detection + Cross-Validation Against Planar `OVERLAP_FACE`:**
   - Sweep candidate pairs `(parcel_a < parcel_b)` via `STRtree` intersection on UTM processing copies AND cross-check against `OVERLAP_FACE` totals, recording exact intersection geometry, `overlap_area_sqm`, perimeter, coverage ratio `area / min(area_a, area_b)`, severity, detection method (`PLANAR_AND_STRTREE`), and full `(parcel_id, gat_no, geom_version_id, source_hash)` provenance:
     - `DUPLICATE_COVERAGE` (`CRITICAL`, overlap ratio `>= 85%`)
     - `PARCEL_OVERLAP` (`HIGH >= 100 m²`, `MEDIUM 1–100 m²`, `LOW 0.05–1 m²`)
3. **Strict Non-Correction Guarantee:** Zero clipping (`difference()`), zero deletion, zero vertex snapping.

### B. Module 6 — Configurable Sliver Detection (`app/gis/sliver_detector.py`)
1. Compute multi-metric morphometrics in metric UTM over parcels and enclosed gap faces: `area_sqm`, `minimum_rotated_rectangle` `major_len_m` / `minor_width_m`, max inscribed proxy `2 * area / perimeter`, `perimeter_to_area_ratio`, Polsby-Popper compactness $C = 4\pi A / P^2$, plus lineage/owner/7-12 signals when supplied.
2. Classify transparently with configurable `SliverConfig` thresholds (never auto-delete):
   - `DEGENERATE_SHARD_CANDIDATE` (`area < 10.0 m²` AND (`compactness < 0.12` OR `minor_width_m < 1.5 m`)) — targets genuine collapsed artifacts like `Ambi_Khurd 801` and `Chandgudewadi 369/370`.
   - `ELONGATED_STRIP_OR_SLIVER` (`area < 250.0 m²` AND `compactness < 0.08` AND `minor_width_m < 3.0 m`).
   - `LEGITIMATE_SMALL_PARCEL` (`area < 500.0 m²` with `compactness >= 0.12` or compact shape).

### C. Testing & Protection (`tests/test_phase4_6_topology_and_slivers.py`)
- Synthetic cases: enclosed micro/medium/large gaps, partial & duplicate overlaps (`>= 85%`), degenerate shard vs legitimate compact small square well/plot (`25 m²`, `5 m x 5 m`, `C = 0.785`), and WKB immutability verification.
- Live read-only Baramati checks: `Malegaon_Khurd` (`1,891.41 m²` overlap & `102,877.86 m²` gap), `Ambi_Khurd` (`Gat 801` shard), `Chandgudewadi` (`Gat 369/370` shards), `Dorlewadi`, `Karhati`, plus full `pytest -v` regression.
- Zero PostGIS writes, zero schema changes, zero V4–V6 algorithm edits, zero GitHub pushes.

---

## 3. Approval Request

Phase 4.5 is complete and verified. **Do you explicitly approve proceeding with Phase 4.6 (`Gap, Overlap & Sliver Detection` in `topology_issues.py` and `sliver_detector.py`)?**
