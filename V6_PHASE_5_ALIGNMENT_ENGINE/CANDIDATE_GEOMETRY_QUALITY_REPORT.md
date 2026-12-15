# Candidate Geometry Quality Report — 51,922 Parcels (Phase 5.4)

**Date:** 2026-12-15  
**Scope:** `CANDIDATE_ALIGNED` (`51,922` rows) compared against immutable `RAW_BHUNAKSHA` (`51,922` rows) in `acis_v6`

---

## 1. Aggregate Quality & Topology Preservation Totals

| Quality / Topology Criterion | Raw Baseline (`RAW_BHUNAKSHA`) | Candidate (`CANDIDATE_ALIGNED`) | Delta / Quality Gate Result |
|---|---:|---:|---|
| **Valid Polygonal Geometries** | `51,922 / 51,922` | **`51,922 / 51,922`** | **`0`** invalid, **`0`** foldovers, **`0`** empty geometries |
| **Canonical Shared-Vertex Seam Mismatch** | `0.000000 m` | **`0.000000 m`** (`117/117` villages) | Exact vertex sharing preserved on every interior arc |
| **Adjacency Preservation (`SHARED_EDGE`)** | `100.0%` baseline | **`100.0%`** (`0` lost pairs) | Complete parcel-to-parcel neighborhood graph intact |
| **Newly Induced Pairwise Overlaps** | — | **`0`** across all `117` villages | Pre-existing Phase 4 duplicate pairs kept cleanly unclipped |
| **Newly Induced Enclosed Gaps** | — | **`0`** across all `117` villages | Zero boundary tearing between neighboring parcels |
| **Newly Created Degenerate Shards / Slivers** | — | **`0` degenerate** / **`1` sliver** | Only `1` borderline parcel (`Gadarwadi`) shifted slightly across elongated sliver compactness threshold |
| **Village Area Preservation Range (`%`)** | `0.0000%` | **`-0.2474%` to `+0.7500%`** (`med +0.1464%`) | All `117 / 117` villages well inside `±1.5%` legal aggregate tolerance |
| **Median Parcel `|Area Change|` Range (%)** | `0.0000%` | **`0.0000%` to `5.5366%`** (`med 1.3416%`) | Tight shape rigidity across rural Baramati farmland |
| **Total Parcels Exceeding `±5%` Area Delta** | — | **`1,512 / 51,922` (`2.91%`)** | Concentrates in `NEEDS_REVIEW` (`Morgaon`, `Malegaon_Khurd`, `Sherewadi`) & raw sheet warps |
| **Cross-Village Seam Artificial Merges** | — | **`0`** | Quarantined `75` `CONFLICT_FLAGGED` seams never merged |

---

## 2. Classification Distribution & Triggered Reviews (`117` Villages)

| `validation_status` | Village Count | Mean `evidence_conf` | Mean `positional_conf` | Mean `area_change_pct` | Epistemic Status (`survey_indep = 0`) |
|---|---:|---:|---:|---:|---|
| **`VISUALLY_ALIGNED`** | **`114`** | `0.4527` | `0.2571` | `+0.1521%` | Clean topology (`<= 10%` parcels >5% area, `0` new overlaps/gaps) — **`UNVERIFIED_NO_GCP`** |
| **`NEEDS_REVIEW`** | **`3`** | `0.3373` | `0.3932` | `+0.3064%` | Triggered `HIGH_AREA_DISTORTION` (>10% parcels >5% area delta; zero invalid polygons!) |
| **`VERIFIED`** | **`0`** | — | — | — | Strictly blocked without `RTK_GNSS`/`SURVEY_RECORD` `AUDIT` checkpoints |
| **`UNRESOLVED`** | **`0`** | — | — | — | No village lacked sufficient directionally consistent evidence |

### Detail on `NEEDS_REVIEW` Villages (`3`) & Top Area-Delta Parcels

| Village Name | Total Gats | Parcels > `±5%` Area (`%`) | Max Parcel `|Area Delta|` | Village Area Delta | Reason & Root Cause Diagnosis |
|---|---:|---:|---:|---:|---|
| **`Malegaon_Khurd`** | `222` | `120` (`54.05%`) | `42.33%` (`Gat 183`) | `+0.750%` | Non-uniform `DELAUNAY_PIECEWISE_AFFINE` sheet correction across `13–125 m` survey-sheet warps |
| **`Morgaon`** | `1,124` | `237` (`21.09%`) | `44.17%` (`Gat 562`) | `+0.109%` | Complex multi-sheet/urbanized core + `896` wide-void rejections generating heterogeneous local bund pull |
| **`Sherewadi`** | `331` | `55` (`16.62%`) | `24.62%` | `+0.060%` | Narrow strip parcels shifting differentially near `ROAD`/`GOOGLE` bund corridors |

### Investigation of Single Extreme Percentage Outlier (`Ambi_Khurd` Gat `801`)

Inspecting top extreme relative `%` deltas across all `51,922` `CANDIDATE_ALIGNED` rows identified the #1–#10 extremes:
1. **`Ambi_Khurd` Gat `801` (`+651.3117%`):** Pre-existing raw sub-square-meter digitizer shard (`raw_area_sqm = 0.0260 m²` -> `cand_area_sqm = 0.1952 m²`, absolute change = **`+0.169 m²`**!). Because `evaluate_mesh_diffeomorphism` intentionally excludes `< 10.0 m²` shards from division-by-near-zero area clamping so neighboring valid fields remain unblocked, tiny pre-existing shards show large relative percentages while keeping `< 0.2 m²` footprint.
2. **All Normal Parcels (`raw_area >= 10 m²`):** Maximum distortion across the remaining `51,921` parcels never exceeded **`44.96%`** (`Bhondvewadi` Gat `310`: `441.65 m² -> 243.08 m²`), and `97.09%` of all `51,922` parcels remained strictly within `±5.0%`.

---

## 3. Villages with Rigid-Only Local Fine Snap (`0.00%` Median Area Change)

Three villages (`Chandgudewadi` `355` Gats, `Jalgaon_Supe` `569` Gats, `Dorlewadi` `754` Gats) applied clean coarse translations (`10.82 m`, `10.82 m`, `22.50 m`) where initial local fine snapping encountered tight multi-face overlap/junction proximity in Stage B (`evaluate_mesh_diffeomorphism` attenuated colliding cluster steps back toward `V_macro` cleanly, giving `0.00%` area distortion and `0` invalid geometries). Notice all three remain candidates (`CANDIDATE_ALIGNED`, `review_status = 'PENDING'`) alongside full lineage pointers (`parent_raw_geom_version_id`, `parent_raw_source_hash`).