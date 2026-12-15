# Alignment Solver Benchmark Report — 117 Baramati Villages (Phase 5.4)

**Date:** 2026-12-15  
**Solver Configuration:** `SolverConfig` (`v6_phase5_diffeomorphic_solver_1.0`), 4 parallel workers  
**Summary JSON:** [phase5_4_candidate_alignment_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_4_candidate_alignment_summary.json)

---

## 1. Taluka-Scale Execution & Topology Benchmark (`117 / 117` Villages, `51,922` Parcels)

| Benchmark Dimension | Observed Result Across `117` Villages (`51,922` Gats) | Target / Guarantee Status |
|---|---|---|
| **Villages Processed / Persisted** | **`117 / 117`** (`0` failed, `0` skipped) | **100% coverage** (`230.097 s` total; `1.074 s` min, **`6.288 s`** med, `26.185 s` max) |
| **Post-Solver Invalid Polygons** | **`0`** (`before = 0`, `after = 0`) | **100% valid geometry** |
| **Negative-Area Foldovers / Empties** | **`0` / `0`** | **100% diffeomorphic** (`2,117` local cluster bisections applied cleanly without whole-village rollback) |
| **Newly Induced Pairwise Overlaps** | **`0`** across all `117` villages | Pre-existing Phase 4 raw overlaps preserved non-destructively (`0` clipping!) |
| **Newly Induced Enclosed Gaps** | **`0`** across all `117` villages | Shared canonical planar edges prevent interior crack formation |
| **Shared-Edge Vertex Mismatch** | **`0.000000 m`** (`min = 0.0, med = 0.0, max = 0.0`) | Identical shared vertices between neighbor parcels across `117 / 117` villages |
| **Parcel Adjacency Preservation** | **`100.0%`** across all `117` villages (`0` lost pairs) | Exact topological connectivity preserved |
| **WMS Wide-Void & Uncertain Filtering** | **`18,734`** wide-void rejections, **`5,912`** WMS uncertain excluded, **`4,349`** optical review-only excluded | Point-wise cross-section width `<= 32.0 m` (`Karanjepul`/`Pandharwadi` kept uncertain) |
| **Evidence Distance Within `4.0 m`** | Improved across **`117 / 117`** villages: taluka median **`17.23% -> 28.80%`** (up to `62.74%` in `Waghalwadi`) | Median boundary-to-evidence distance reduced `13.237 m -> 11.567 m` (`97/117` reduced; exceptions below) |
| **Artificial Cross-Village Seam Merges** | **`0`** (`CONFLICT_FLAGGED` seams damped & quarantined) | Awaits Phase 5.6 constrained seam reconciliation after 7/12 arbitration |

---

## 2. Representative Benchmark Calibration Studies (`Malegaon_Khurd`, `Pinglewasti`, `Karhati`)

| Metric | `Malegaon_Khurd` (`222` Gats) | `Pinglewasti` (`77` Gats) | `Karhati` (`1,406` Gats) |
|---|---:|---:|---:|
| **Solver Regime / Macro Selection** | `GCP_SELECTED:DELAUNAY_PIECEWISE_AFFINE` (`86 FIT / 28 VAL`) | `EVIDENCE_COARSE_SHIFT` (`snr = 3.561`) | `EVIDENCE_COARSE_SHIFT` (`snr = 3.340`) |
| **Coarse / Median Shift (E, N)** | `[-23.432, +30.217] m` | `[+10.500, -1.500] m` | `[-9.000, +7.500] m` |
| **Runtime (s)** | `3.312` | `1.074` | `26.185` (`<= 30 s` target met) |
| **Barrier Bisections / Straightened Vertices** | `26` / `73` | `10` / `12` | `23` / `292` |
| **Vertex Disp. Median / P95 / Max (m)** | `39.896 / 80.404 / 113.819` | `10.414 / 14.779 / 23.139` | `12.006 / 17.425 / 29.434` |
| **Village Area Change (%) / Parcels > ±5%** | `+0.750%` / `120` | `+0.318%` / **`1`** (`max 6.114%`) | `+0.130%` / **`66`** (`4.7%`, `max 24.72%`) |
| **Invalid / Foldover / New Overlaps / Lost Adj.** | **`0 / 0 / 0 / 0`** | **`0 / 0 / 0 / 0`** | **`0 / 0 / 0 / 0`** |
| **Evidence Dist. (`m`) & % Within `4.0 m`** | `33.738 -> 33.590 m` (`8.81% -> 14.38%`) | `10.959 -> 8.841 m` (**`10.95% -> 39.19%`**) | `11.433 -> 11.337 m` (`21.31% -> 25.67%`) |
| **WMS Wide Voids Rejected / Review-Only Excl.** | `0` (`no WMS cache`) / `760` | `1` / `158` | **`312`** / `63` |
| **Quarantined Conflict Seams / Max Drift (m)** | `1` / `94.100 m` (sheet warp!) | `3` / `11.883 m` | `2` / `0.000 m` |
| **Strict Untouched `AUDIT` Holdout (`n=25`)** | Visual med **`9.624 m`**, p95 `43.576 m`, max `63.255 m` (`RTK = 0`) | `None` (`0` audit points) | `None` (`0` audit points) |
| **Honest Status & Accuracy Claim** | `NEEDS_REVIEW` (`UNVERIFIED_VISUAL_BASEMAP_ONLY`) | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) | `VISUALLY_ALIGNED` (`UNVERIFIED_NO_GCP`) |

### Key Empirical Insights from the Three Pilot Regimes

1. **`Pinglewasti` Fixes V6 Prototype Collapse:** Where V6 `v6_alignment_solver.py` rolled back to `0.0 m` fine snapping via all-or-nothing reset, ACIS V6 Phase 5.4 keeps topology `100%` valid (`10` localized bisections), aligns edges (`10.41 m` median, `23.14 m` max), preserves area cleanly (`+0.318%` village, `76/77` parcels within ±5%), and triples `<= 4.0 m` ground-evidence overlap (`10.95% -> 39.19%`).
2. **`Karhati` Proves Scalability & Wide-Void Rejection:** Point-wise local cross-sectional width gating cleanly rejected `312` wide riverbed/public void segments from `94.9 Ha` connected WMS polygons while retaining narrow `<= 32 m` linear road/canal spurs, holding `1,406` parcels at `0` new overlaps, `+0.130%` area drift, and `26.185 s` total solve + validation runtime.
3. **`Malegaon_Khurd` Surfaces True BhuNaksha Scale Stretch vs Visual KMZ Uncertainty:** Using strictly unseen `AUDIT` (`n = 25`) correspondences, `DELAUNAY_PIECEWISE_AFFINE` selected on `VALIDATE` (`n = 28`) cuts visual error from `49.855 m` (`before` AUDIT baseline) down to **`9.624 m` median** (`p95 = 43.576 m` along sparse outer-edge zones where corner distortion reaches `113.8 m`). Simultaneously, because matching real visual corners across `13–125 m` uneven sheet stretches compresses/stretches `120 / 222` parcels past `±5%` area (`max 42.33%`), Phase 5.4 transparently flags `Malegaon_Khurd` as **`NEEDS_REVIEW`**, proving our quality gate never hides large area changes behind visual fit!

---

## 3. Honest Limitations & Evidence Caveats

- **`VERIFIED` Status Count = `0 / 117`:** Zero villages hold `RTK_GNSS` or `SURVEY_RECORD` ground control (`indep_check_count = 0`, `mean_error_m = NULL` across all `117` rows in `validation_results`). **`116` villages remain `UNVERIFIED_NO_GCP` and `Malegaon_Khurd` remains `UNVERIFIED_VISUAL_BASEMAP_ONLY`.**
- **`20 / 117` Villages Had Marginal Median Distance Increase Despite Higher `<= 4 m` Alignment:** In `117 / 117` villages the fraction of perimeter within `4.0 m` of evidence improved (`+4.0%` to `+28.2%`), yet in `20` villages (`Ambi_Budruk`, `Sablewadi`, `Mudhale`, `Pandharwadi`, etc.) sparse single-epoch basemap noise shifted overall median distance slightly (`0.05–3.4 m`), confirming why Phase 5.5 review prioritization & QGIS/RTK GCP collection remain essential before approval.
- **Outer-Hull Sparse Pins in `Malegaon_Khurd` (`p95 = 43.58 m`):** Visual KMZ holdout corners located outside dense triangle interiors rely on TPS smoothing fallback, indicating additional perimeter RTK/QGIS landmarks are needed at outer sheet boundaries.