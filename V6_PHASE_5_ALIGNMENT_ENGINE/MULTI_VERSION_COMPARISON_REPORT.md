# ACIS V6 Phase 5.7 Multi-Version Comparison Report
## `RAW_BHUNAKSHA` vs. `CANDIDATE_ALIGNED v1` vs. `CANDIDATE_ALIGNED v2`

**Source Table:** [Multi_Version_Comparison_531_V2.csv](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/Multi_Version_Comparison_531_V2.csv) (`329,764` bytes; `531` rows across `98` villages; **zero PII**)

---

## 1. Aggregate Three-Way Comparison (`531` Remediated Parcels)

| Metric | `RAW_BHUNAKSHA` (`v1`) | `CANDIDATE_ALIGNED v1` | `CANDIDATE_ALIGNED v2` |
|---|---:|---:|---:|
| **Valid in `EPSG:32643` (UTM)** | `531 / 531` | `531 / 531` | **`531 / 531`** |
| **Valid in `EPSG:4326` (WGS84)** | `531 / 531` | `525 / 531` (`6` invalid) | **`531 / 531`** (`0` invalid) |
| **Min `minimum_clearance` (`m`)** | `—` | `4.554e-12 m` | **`0.0500 m`** (`>= 5.0 cm`) |
| **Max Vertex Shift (`v2` vs `v1`)** | `—` | `—` | **`0.1000 m`** |
| **Max `\|Area Δ%\|` (`v2` vs `v1`)** | `—` | `—` | **`0.3319%`** |
| **Lost Shared Neighbors (`v2` vs `RAW`)** | `—` | `—` | **`0`** across all `531` parcels |
| **Max Shared-Edge Gap (`v2`)** | `—` | `—` | **`0.0000 m`** across all `531` parcels |
| **Max Overlap Delta (`v2` vs `v1`)** | `—` | `—` | `+0.7221 m²` (`1` parcel held for adjudication; `530 / 531` `<= 0.25 m²`) |

---

## 2. Six Previously `WGS84`-Unresolved Parcels & Shared-Edge Neighbor Checks

| Village | Gat No | Shared Neighbors | `v1` Clr (`m`) | `v2` Clr (`m`) | `v1 -> v2` WGS84 Valid | Shared-Edge Gap (`m`) | Overlap Δ (`m²`) | Recommendation & Confidence |
|---|---|---:|---:|---:|---|---:|---:|---|
| `Palshiwadi` | `307` | `10` | `3.967e-11` | `0.0977` | `False -> True` | `0.0` | `0.0` | `RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY` (`0.92`) |
| `Palshiwadi` | `308` | `2` | `3.967e-11` | `0.0977` | `False -> True` | `0.0` | `0.0` | `RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY` (`0.92`) |
| `Waghalwadi` | `1` | `4` | `4.554e-12` | `0.1000` | `False -> True` | `0.0` | `0.0` | `RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY` (`0.92`) |
| `Waghalwadi` | `2` | `4` | `4.555e-12` | `0.1000` | `False -> True` | `0.0` | `0.0` | `RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY` (`0.92`) |
| `Sangvi` | `1` | `3` | `4.961e-11` | `0.0977` | `False -> True` | `0.0` | `0.0` | `RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY` (`0.92`) |
| `Sangvi` | `3` | `5` | `4.961e-11` | `0.0977` | `False -> True` | `0.0` | `0.0` | `RECOMMEND_V2_REPAIRS_WGS84_DEGENERACY` (`0.92`) |

All neighboring parcels touching these `6` Gats (`10` neighbors on `Palshiwadi 307`, `4` each on `Waghalwadi 1/2`, `3`/`5` on `Sangvi 1/3`) preserved `100%` of their shared edges (`0.0 m` gap, `0` lost neighbors, `0.0 m²` overlap change).
