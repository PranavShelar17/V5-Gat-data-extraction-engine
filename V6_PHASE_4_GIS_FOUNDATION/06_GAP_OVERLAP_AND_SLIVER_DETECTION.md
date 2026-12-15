# 06 — Modules 5 & 6: Gap, Overlap & Sliver Detection Design

**Target Packages:** `acis_v6/backend/app/gis/topology_issues.py`, `acis_v6/backend/app/gis/sliver_detector.py`  
**Implementation Stage:** **Phase 4.6**

---

## 1. Strict Rule: Detection $\ne$ Correction

Phase 4 **detects, measures, classifies, and persists** every gap, overlap, and sliver with exact PostGIS geometry and full parcel/village provenance. **Zero clipping (`difference()`), zero deletion, and zero auto-merging are permitted.**

---

## 2. Module 5 — Independent Gap & Overlap Detection (`topology_issues.py`)

### A. Gap Detection (`INTERNAL_GAP`, `GAP_SLIVER`, `LARGE_UNCOVERED_GAP`, `VILLAGE_BORDER_GAP`)
1. **Planar-Face Enclosed Gaps:** Every elementary face from `polygonize` with `len(covering_parcel_ids) == 0` (`ENCLOSED_GAP_FACE`) is verified against `village_union.interiors` holes.
2. **Tiered Classification (Configurable Thresholds):**
   - `GAP_SLIVER`: Enclosed interior gap with `0.05 m² <= area < 250 m²` or high thinness (`< 0.15`), e.g., un-noded digitization cracks along Gat boundaries (`v5_validation` logged `17,222` gaps after V4/V5 alignment!).
   - `LARGE_UNCOVERED_GAP`: Enclosed gap `>= 250 m²` (e.g. missing unnumbered road/canal parcel, unimported WMS split Gat, or `Karanje <-> Waghalwadi`'s `130 m` gap!).
   - `VILLAGE_BORDER_GAP`: Narrow gap (`0.1 m` to `25 m` wide) between outer boundaries of neighboring villages (handled jointly with Module 7).

### B. Overlap Detection (`PARCEL_OVERLAP`, `DUPLICATE_COVERAGE`, `CROSS_VILLAGE_OVERLAP`, `BOUNDARY_CROSSING`)
1. **Indexed Pairwise Sweep (`STRtree` in UTM) Cross-Checked Against Planar `OVERLAP_FACE`s:**
   - Queries every intra-village pair `(parcel_a < parcel_b)` whose envelopes intersect, filtering `inter = geom_a.intersection(geom_b)` where `area > MIN_OVERLAP_SQM` (`0.05 m²` exact noise floor; also logs micro-touch line/area separately).
   - **Severity Classification:**
     - `DUPLICATE_COVERAGE` (`CRITICAL`): Intersection area `>= 85%` of `min(area_a, area_b)`.
     - `PARCEL_OVERLAP` (`HIGH` if `>= 100 m²`, `MEDIUM` if `1–100 m²`, `LOW` if `0.05–1 m²`). Confirmed baseline: `Malegaon_Khurd` (`1,891.41 m²`), `Jalgaon_KP` (`4,495.09 m²`), `Sayambachiwadi` (`4,718.87 m²`).
     - `CROSS_VILLAGE_OVERLAP`: Audited by Module 7 (`9` raw Baramati village pairs totaling `66.5003 Ha`).

---

## 3. Module 6 — Configurable Sliver Detection (`sliver_detector.py`)

**Core Rule:** *Small cadastral parcels (wells, house sites, narrow approach strips, split parts) can be 100% legitimate. Never delete automatically!*

Computes a rich multi-metric morphometric profile per parcel & gap polygon:
1. **`area_sqm`** (`< 10 m²`, `< 100 m²`, `< 500 m²` tiers)
2. **Length & Minimum Bounding Width:** From `minimum_rotated_rectangle` (`major_len_m`, `minor_width_m`) and max inscribed width proxy (`2 * area_sqm / perimeter_m`)
3. **Perimeter-to-Area Ratio:** `perimeter_m / area_sqm`
4. **Polsby-Popper Compactness (Thinness):** $C = \frac{4\pi A}{P^2} \in (0, 1]$ (circle = `1.0`; razor sliver $\ll 0.05$)
5. **Lineage & 7/12 Cross-Check (`Critical Baramati Signal`):** `area_discrepancy_pct = (measured_area_sqm / (recorded_area_ha * 10000) - 1) * 100`, plus `owner_count` and `neighbor_overlap_ratio`.

| Candidate Classification | Trigger Rule (Default Configurable Preset) | Action |
|---|---|---|
| `DEGENERATE_SHARD_CANDIDATE` | `area_sqm < 10.0` AND (`compactness < 0.12` OR `minor_width_m < 1.5`) — catches `Ambi_Khurd 801` (`0.026 m²`, `C=0.00008`) & `Chandgudewadi 369` (`8.37 m²`, `C=0.0011`, `-99.9%` vs `0.80 Ha` 7/12!) | Flag for human QGIS check |
| `ELONGATED_STRIP_OR_SLIVER` | `area_sqm < 250.0` AND `compactness < 0.08` AND `minor_width_m < 3.0` | Check if road/canal strip vs digitizer sliver |
| `LEGITIMATE_SMALL_PARCEL` | `area_sqm < 500.0` AND `compactness >= 0.12` (or matches `recorded_area_ha` within `±25%`) | Retain intact; zero sliver flag |
