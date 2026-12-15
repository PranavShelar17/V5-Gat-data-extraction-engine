# ACIS V6 Phase 5.5 Per-Parcel Validation Report
## Raw-vs-Candidate Assessment Across 117 Baramati Villages (51,922 Parcels)

**Report Source:** [phase5_5_validation_and_exports_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_5_validation_and_exports_summary.json) & live PostgreSQL `validation_results` (`n = 51,922` parcel rows + `117` village summary rows = `52,039` total rows)  
**Validator:** `v6_phase5_validator_1.0`  
**Important Epistemic Disclaimer:** `VISUALLY_ALIGNED` indicates only that geometry validity, area preservation, shared topology, and proximity to non-survey imagery/corridor evidence passed internal geometric thresholds. **It is NOT proof of legal cadastral boundaries or survey-grade positional accuracy.** Currently **`0` parcels** in Baramati are `VERIFIED` (`indep_check_count = 0`, `mean_error_m = NULL`).

---

## 1. Global Per-Parcel Validation Distribution (51,922 Parcels)

| Validation Status | Count | Share (%) | Meaning & Release Constraint |
|---|---:|---:|---|
| **`VERIFIED`** | **`0`** | `0.00%` | Requires independent `RTK_GNSS` / `SURVEY_RECORD` `AUDIT` checkpoints within `5.0 m` (`survey_pass_p95_m`). |
| **`VISUALLY_ALIGNED`** | `45,555` | `87.74%` | Valid in both `EPSG:32643` and `EPSG:4326`, no induced overlap, zero lost shared neighbors, area delta within `±5%` (or digitizer shard within `±25%`), supported by unambiguous evidence within `45.0 m`. Still unverified by survey (`UNVERIFIED_NO_GCP` / `UNVERIFIED_VISUAL_BASEMAP_ONLY`). |
| **`NEEDS_REVIEW`** | `6,361` | `12.25%` | Valid geometry, but triggered one or more review reasons (canopy/provider ambiguity, visual audit/displacement outlier, area change `> 5%`, conflict seam adjacency, distant/missing evidence, low WMS calibration, shape distortion, new overlap, rigid fallback, or shard extreme `%`). |
| **`UNRESOLVED`** | **`6`** | `0.01%` | Failed dual-CRS validity: valid in `EPSG:32643` (`min_clearance < 5e-11 m`), but self-intersects when reprojected to `EPSG:4326` (`WGS84_REPROJECTION_DEGENERACY`). |
| **Total Evaluated** | **`51,922`** | **`100.00%`** | All active `SQLITE_GAT` parcels reconciled against Stage C baseline. |

### Database `validation_results` Summary (`52,039` Rows Total)
- Village-level rows (`parcel_id IS NULL`): `114` `VISUALLY_ALIGNED` + `3` `NEEDS_REVIEW` (`117` total, preserved from Phase 5.4).
- Per-parcel rows (`parcel_id IS NOT NULL`): `45,555` `VISUALLY_ALIGNED` + `6,361` `NEEDS_REVIEW` + `6` `UNRESOLVED` (`51,922` total).
- Parcel-level diagnostic counters in `validation_results`:
  - `invalid_count` (`EPSG:32643` invalid): `0`
  - `foldover_count` (`area <= 0.05 m²`): `0`
  - `overlap_count` (`overlap_delta > 0.25 m²`): `145`
  - `gap_count` (`cand_evidence_dist_m > 45.0 m`): `489`
  - `mean_error_m IS NOT NULL` or `indep_check_count > 0`: **`0`**

---

## 2. Geometry Morphometrics, Small Parcels & Digitizer Shards

Across all 117 villages:
- **Village-median absolute area change:** min `0.0000%`, median of village medians `1.3416%`.
- **Village-median centroid displacement:** min `7.545 m` (`Palshiwadi`), median of village medians `14.548 m`, village max centroid shift up to `102.671 m`.

### Small Parcels vs. Pre-Existing Digitizer Shards (Strict Preservation)
`validator.py` separates legitimate small parcels (`< 500 m²` and `>= 10 m²`) from pre-existing BhuNaksha digitizer shards (`< 10 m²` or `DEGENERATE_SHARD_CANDIDATE`) using a `±25%` shard threshold instead of firing normal `±5%` area alerts blindly:

- **Legitimate Small Parcels Preserved:** **`936`** (all preserved as valid non-zero parcels).
- **Pre-Existing Digitizer Shards Preserved (`< 10 m²` in `RAW_BHUNAKSHA`):** **`4`** total across Baramati:

| Village | Gat No | Raw Area (`m²`) | Validation Status | Area Change (`%`) | Handling / Note |
|---|---:|---:|---|---:|---|
| `Ambi_Khurd` | `801` | `0.0260` | `NEEDS_REVIEW` | `+651.31%` (`0.026 -> 0.1952 m²`) | Flagged `DIGITIZER_SHARD_EXTREME_PCT` (`P2_MEDIUM`, `score = 19.0`); shard preserved, never deleted. |
| `Bhondvewadi` | `289` | `5.0741` | `NEEDS_REVIEW` | `-32.90%` | Flagged `DIGITIZER_SHARD_EXTREME_PCT` (+ shard preserved). |
| `Chandgudewadi` | `369` | `8.3742` | `NEEDS_REVIEW` | `0.00%` | Pre-existing shard preserved (`area_change_pct = 0.0`). |
| `Chandgudewadi` | `370` | `9.4751` | `NEEDS_REVIEW` | `0.00%` | Pre-existing shard preserved (`area_change_pct = 0.0`). |

---

## 3. Dual-CRS Finding: `WGS84_REPROJECTION_DEGENERACY` (6 Parcels)

Because Phase 5.4's solver enforced `geom_utm.is_valid == True` exclusively in `EPSG:32643`, 3 shared adjacent parcel pairs grazed to sub-nanometer boundary clearances (`4.55e-12 m` to `4.96e-11 m` in UTM), causing nonlinear `EPSG:32643 -> EPSG:4326` transformation and IEEE-754 float truncation to fold a single boundary point across its neighbor ring:

| Priority Rank | Village | Gat No | UTM Valid (`32643`) | UTM Min Clearance (`m`) | WGS84 Valid (`4326`) | PostGIS Reason (`geom_wgs84`) | Status / Tier / Score |
|---:|---|---|---|---:|---|---|---|
| `165` | `Palshiwadi` | `307` | `True` | `3.967e-11` | `False` | `Self-intersection[74.3225124525969 18.1938990975371]` | `UNRESOLVED` / `P0_CRITICAL` / `54.0` |
| `166` | `Palshiwadi` | `308` | `True` | `3.967e-11` | `False` | `Self-intersection[74.3225124525969 18.1938990975371]` | `UNRESOLVED` / `P0_CRITICAL` / `54.0` |
| `167` | `Waghalwadi` | `1` | `True` | `4.554e-12` | `False` | `Self-intersection[74.2674297597913 18.1136295603571]` | `UNRESOLVED` / `P0_CRITICAL` / `54.0` |
| `168` | `Waghalwadi` | `2` | `True` | `4.555e-12` | `False` | `Self-intersection[74.2674297597913 18.1136295603571]` | `UNRESOLVED` / `P0_CRITICAL` / `54.0` |
| `169` | `Sangvi` | `1` | `True` | `4.961e-11` | `False` | `Self-intersection[74.4842200132912 18.0562060783272]` | `UNRESOLVED` / `P0_CRITICAL` / `54.0` |
| `170` | `Sangvi` | `3` | `True` | `4.961e-11` | `False` | `Self-intersection[74.4842200132912 18.0562060783272]` | `UNRESOLVED` / `P0_CRITICAL` / `54.0` |

*All `51,922` `RAW_BHUNAKSHA` parcels had `0` invalid geometries in both `EPSG:32643` and `EPSG:4326`.*

---

## 4. Representative Village Validation Benchmarks

| Village | Parcels | `VISUALLY_ALIGNED` | `NEEDS_REVIEW` | `UNRESOLVED` | Queue Items | Med Area `\|Δ%\|` | Max Area `\|Δ%\|` | Med Shift (`m`) | Visual Ref Check (`75` Gats) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `Malegaon_Khurd` | `222` | `25` | `197` | `0` | `197` | `5.5366%` | `42.3274%` | `43.823` | `75` Gats, med `16.544 m` (visual KMZ only) |
| `Karhati` | `1,406` | `1,251` | `155` | `0` | `155` | `1.9381%` | `24.7165%` | `12.195` | `None` (`UNVERIFIED_NO_GCP`) |
| `Morgaon` | `1,124` | `725` | `399` | `0` | `399` | `2.8246%` | `44.1705%` | `25.317` | `None` (`UNVERIFIED_NO_GCP`) |
| `Anjangaon` | `300` | `288` | `12` | `0` | `12` | `1.0400%` | `20.3136%` | `13.070` | `None` (`UNVERIFIED_NO_GCP`) |
| `Pinglewasti` | `77` | `38` | `39` | `0` | `39` | `0.9955%` | `6.1139%` | `10.475` | `None` (`UNVERIFIED_NO_GCP`) |
| `Malwadi_Late` | `172` | `115` | `57` | `0` | `57` | `1.5090%` | `16.7751%` | `31.175` | `None` (`UNVERIFIED_NO_GCP`) |
| `Palshiwadi` | `701` | `638` | `61` | `2` | `63` | `1.5382%` | `20.9297%` | `7.545` | `None` (`UNVERIFIED_NO_GCP`) |
| `Waghalwadi` | `206` | `196` | `8` | `2` | `10` | `1.5516%` | `4.9570%` | `17.785` | `None` (`UNVERIFIED_NO_GCP`) |
| `Sangvi` | `681` | `600` | `79` | `2` | `81` | `1.7482%` | `25.0724%` | `12.329` | `None` (`UNVERIFIED_NO_GCP`) |
| `Ambi_Khurd` | `289` | `273` | `16` | `0` | `16` | `0.5782%` | `651.3117%` | `21.496` | `None` (`UNVERIFIED_NO_GCP`) |
