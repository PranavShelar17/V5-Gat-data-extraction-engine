# 11 — Module 11: Automated Testing & Quality Assurance Framework

**Target Location:** `acis_v6/backend/tests/` (extending existing `9/9` Phase 3 suite cleanly against isolated `acis_v6_test`)

---

## 1. Synthetic Computational Geometry Test Fixtures (100% Deterministic Ground Truth)

Before touching real Baramati villages, unit & integration tests must construct **exact mathematical synthetic parcel grids** with known expected topology outputs:
1. **`fixture_clean_grid` (2×2 regular squares):** Exact `9` vertices (`4` junctions deg=3/4, `4` deg=2 corners), `12` unique shared edges (`4` internal shared + `8` exterior), `4` faces, `0` gaps, `0` overlaps, symmetric adjacency degrees `[2, 2, 2, 2]`.
2. **`fixture_internal_gap_sliver`:** `1 m`-wide triangular & strip gap between adjacent parcels -> `gap_count == 1`, exact gap area match.
3. **`fixture_parcel_overlap_and_duplicate`:** Overlapping corner (`25 m²`) + duplicate copy (`100%` overlap) -> exact overlap count `== 2`, severity `'PARCEL_OVERLAP'` & `'DUPLICATE_COVERAGE'`.
4. **`fixture_tjunction_crossing_and_dangle`:** Un-noded T-junction, intersecting crossing line segments, and dangling stub (`degree == 1`) -> verifies `unary_union` nodes the crossing while zero-move vertex policy detects crossings & dangles.
5. **`fixture_sliver_and_small_valid`:** `5 m²` collapsed ribbon (`compactness < 0.02`, recorded `0.5 Ha`) vs `120 m²` square well parcel (`compactness > 0.70`) -> sliver detector flags ribbon only, preserves valid square!
6. **`fixture_village_seam_cases`:** Adjacent villages with (a) flush shared border, (b) `5 m` gap, (c) `0.5 Ha` overlap -> exact seam segment classification!

---

## 2. Complete Phase 4 Acceptance & Test Matrix (`16` Required Capabilities)

| # | Test Area | Verification Assertion |
|---|---|---|
| 1 | Raw geometry quality | Detects all 13 categories including `Chandgudewadi 369` area mismatch (`-99.9%`) without altering `RAW_BHUNAKSHA` |
| 2 | Shared vertex detection | Canonical unique vertices equal analytical fixture count; coordinates unmoved |
| 3 | Shared edge detection | Zero duplicate edges (`(min_u, max_u)` uniqueness) |
| 4 | Graph construction | Exact vertex, edge, face count reconciliation (`V - E + F` Euler sanity on planar subsets) |
| 5 | Face relationships | Separates `PARCEL_FACE`, `OVERLAP_FACE`, `ENCLOSED_GAP_FACE` cleanly |
| 6 | Parcel adjacency | Edge-derived vs vertex-touch vs overlap distinction + isolated/border queries |
| 7 | Gap detection | Exact `GAP_SLIVER` vs `LARGE_UNCOVERED_GAP` detection & area check |
| 8 | Overlap detection | Exact `PARCEL_OVERLAP` & `DUPLICATE_COVERAGE` without clipping |
| 9 | Sliver classification | Configurable thresholds keep legitimate small parcels untouched |
| 10 | Village seam detection | Reproduces `Jalgaon_KP <-> Sayambachiwadi` (`12.9034 Ha`), `Late <-> Malwadi_Late` (`0.0 Ha`), `Karanje <-> Waghalwadi` (`130.03 m`) |
| 11 | Dynamic CRS transform | `74°E` selects `EPSG:32643`; synthetic `79°E` selects `EPSG:32644` |
| 12 | Deterministic repeatability | Running twice on identical village produces identical canonical hashes, edge counts, and adjacency tables |
| 13 | Database persistence | Writes & queries all Phase 4 PostGIS tables (`GIST`-indexed) cleanly |
| 14 | Transaction rollback | Simulated failure mid-village rolls back 100% of graph run & issues without partial leakage |
| 15 | Processing restart | Re-running after partial failure skips/replaces failed run deterministically |
| 16 | Benchmark performance | Controlled real-village runs (`Pinglewasti`, `Malegaon_Khurd`, `Karhati`) pass runtime & memory budgets |
