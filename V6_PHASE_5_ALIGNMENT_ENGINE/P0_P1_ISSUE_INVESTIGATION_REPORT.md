# ACIS V6 Phase 5.6 P0 & P1 Issue Investigation Report
## Root-Cause Audit Across All Baramati Critical & High-Priority Review Items

**Baseline Audited:** [Priority_Review_Queue_Baramati_117.csv](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/Priority_Review_Queue_Baramati_117.csv) (`6,367` pre-remediation -> `6,363` post-remediation flagged parcels + `75` `CONFLICT_FLAGGED` village seams).

---

## 1. Summary of `P0_CRITICAL` (`222` Pre -> `219` Post) & `P1_HIGH` (`710` Parcels + `75` Seams)

| Category / Root Cause | Pre-Phase-5.6 Count | Post-Phase-5.6 Count | Investigation Finding & Action Taken |
|---|---:|---:|---|
| **`WGS84_REPROJECTION_DEGENERACY`** | **`6`** (`P0_CRITICAL`, `UNRESOLVED`) | **`0`** | Sub-nanometer hairline pinches (`4.55e-12 m` to `4.96e-11 m` in UTM) fixed via `0.10 m` shared-vertex planar clearance nudge (`version_no = 2`). |
| **Pre-Existing Raw Overlap Expansion (`77` pairs)** | `145` (`NEW_OVERLAP_INDUCED`) | **`148`** (`PRE_EXISTING_OVERLAP_EXPANSION`) | **`77 / 77` pairs (`100%`) already overlapped in `RAW_BHUNAKSHA`** (`DUPLICATE_COVERAGE`, e.g., `Parwadi 593/595/A` `3,646.9 -> 3,914.7 m²`, `Malegaon_Budruk 550/551` `41,742.1 -> 41,798.8 m²`, `Dandwadi 478/479` `269.4 -> 329.5 m²`). **`0`** disjoint parcels collided. Preserved without clipping for human 7/12 arbitration. |
| **Extreme Non-Overlap Stretch / Sliver (`P0_CRITICAL`)** | `71` | `71` | Severe local elastic area distortion (`\|Δ%\| > 25%` + compactness drop / outlier shift), e.g., `Gadarwadi 18` (`-39.09%`), `Malegaon_Khurd 138` (`+32.68%`), `Undawadi_Supe 93` (`-31.68%`). Kept `P0_CRITICAL` (`PENDING` human review) — requires GCP/manual boundary pinning rather than blind re-warping. |
| **Compound Area + Outlier / Ambiguity (`P1_HIGH` Parcels)** | `710` | `710` | Dominated by `HIGH_AREA_CHANGE` (`544`), `DISPLACEMENT_OR_VISUAL_AUDIT_OUTLIER` (`311`), `CANOPY_OR_DISAGREEMENT_AMBIGUITY` (`208`), `SHAPE_DISTORTION_OR_SLIVER` (`98`), `CONFLICT_SEAM_BORDER` (`92`), `LOW_WMS_CALIBRATION_CONFIDENCE` (`26`). |
| **Unarbitrated Village Seam Conflicts (`P1_HIGH` Seams)** | `75` | `75` | Cross-village raw BhuNaksha overlaps up to `15.8225 Ha` (`Karhati–Jalgaon_Supe`), `15.5557 Ha` (`Lonibhapkar–Sayambachiwadi`), `13.9020 Ha` (`Sayambachiwadi–Bhilarwadi`), `12.9034 Ha` (`Sayambachiwadi–Jalgaon_KP`). Quarantined as `PENDING` until 7/12 arbitration. |
| **Zero Independent RTK/GNSS Survey Control** | `51,922` (`0` `VERIFIED`) | `51,922` (`0` `VERIFIED`) | `ground_control_points` holds only `139` `BENCHMARK_KMZ` visual references (`86` `FIT`, `28` `VALIDATE`, `25` `AUDIT`). All `51,922` parcels remain `UNVERIFIED_NO_GCP` or `UNVERIFIED_VISUAL_BASEMAP_ONLY`. |

---

## 2. Detailed Audit of the `77` Overlap Pairs (`0` Disjoint Collisions)

Running `detect_topology_issues` across all `42` overlap-flagged villages (`task-2641`) proved:
- **Disjoint parcels colliding during alignment (`raw_overlap == 0` -> `cand_overlap > 0`):** **`0 / 77` (`0.0%`)**
- **Pre-existing `RAW_BHUNAKSHA` `DUPLICATE_COVERAGE` pairs whose overlap scaled during elastic warping:** **`77 / 77` (`100.0%`)**
- Representative pairs (raw overlap -> candidate overlap, delta):
  - `Parwadi` `593` & `595/A`: `3,646.935 -> 3,914.712 m²` (`+267.777 m²`)
  - `Parwadi` `593` & `597/A`: `3,566.430 -> 3,743.801 m²` (`+177.371 m²`)
  - `Lonibhapkar` `533` & `534`: `1,906.643 -> 2,053.913 m²` (`+147.271 m²`)
  - `Mudhale` `859` & `861`: `18,332.134 -> 18,446.960 m²` (`+114.827 m²`)
  - `Pansarewadi` `264` & `265`: `268.210 -> 329.602 m²` (`+61.392 m²`)
  - `Dandwadi` `478` & `479`: `269.391 -> 329.517 m²` (`+60.126 m²`)

Reclassifying these honestly from `NEW_OVERLAP_INDUCED` (`+55.0`) to `PRE_EXISTING_OVERLAP_EXPANSION` (`+45.0`) preserves `P0_CRITICAL` human review priority without falsely attributing legacy BhuNaksha stacked-parcel duplicates to solver collisions.
