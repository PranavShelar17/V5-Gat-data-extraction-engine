# Phase 4.7 Implementation Report — Module 7: Village Seam Analysis & Historical Baseline

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`34 / 34` pytest passed; `117 / 117` Baramati villages & `307` seams benchmarked cleanly)** — Stopped cleanly before Phase 4.8  
**Schema & Database Impact:** Zero schema changes (`alembic = 89a5bd3ca9f4`); zero modifications to `RAW_BHUNAKSHA` (`51,922` unchanged); zero edits to V4/V5/V6 alignment code; zero GitHub pushes

---

## 1. Module Implemented

- **`acis_v6/backend/app/gis/village_seams.py`** (`VILLAGE_SEAMS_ALGORITHM_VERSION = "v6_village_seams_1.0"`):
  - **Border & Seam Extraction (`build_village_border_bundle`, `analyze_village_seam`, `analyze_taluka_seams`):**
    - Consumes Phase 4.2 `RawVillageDataset`, Phase 4.4 `VillagePlanarGraph` (`VILLAGE_PERIMETER` outer edges), and Phase 4.5 `VillageAdjacencyReport` strictly in metric UTM (`EPSG:32643`) without snapping, clipping, merging, or arbitrating boundary ownership (`ownership_arbitration_status = "NOT_ARBITRATED_RAW_PRESERVED"`).
    - Discovers neighboring and near-corridor village pairs within `max_seam_probe_m = 150.0 m` (`SeamAnalysisConfig`), extracting typed `SeamSegmentRecord` objects (`SHARED_EDGE`, `BORDER_OVERLAP`, `BORDER_GAP`, `ENDPOINT_MISMATCH`, `DISCONNECTED_SEGMENT`, `DUPLICATE_SEGMENT`) and conflicting `CrossVillageOverlapPair` records with full `(village_id, village_code, parcel_id, gat_no, geom_version_id, source_hash, planar_edge_id)` lineage.
    - Symmetric facing-subsegment analysis filters out perpendicular corner/interior edges diverging `> ~45 deg` away from a neighbor seam (`abs(d0 - d1) > 0.707 * slen`), isolating true seam cracks and road-crossing gaps.
  - **Read-Only Historical V5 Overlay (`load_v5_seam_baselines`, `load_v5_village_audits`):**
    - Reads `Baramati_V5_Seam_Validation_Report.csv`, `Baramati_V5_Village_Accuracy_Audit.csv`, and `Baramati_117_AI_Alignment_Audit.csv` strictly read-only (`utf-8-sig`) and diagnoses raw source errors vs V4/V5 alignment/clipping artifacts.
  - **Epistemic Verification Guard:** Explicitly decouples `geometric_consistency_status` (BhuNaksha vector consistency) from `positional_accuracy_status` (`UNVERIFIED_NO_GCP` / `VISUAL_REFERENCE_ONLY_ONE_SIDE` / `GCP_VERIFIED`), adding `FLAG_NO_GROUND_CONTROL_REFERENCE` wherever independent GCP survey control is absent.

---

## 2. Automated Verification (`tests/test_phase4_7_village_seams.py`)

| Test Case | Verified Scope | Result |
|---|---|---|
| `test_synthetic_seams_shared_overlap_gap_corridor_and_gcp_verification` | Clean `100 m` `SHARED_EDGE` with `UNVERIFIED_NO_GCP`, `500 m²` `BORDER_OVERLAP` + `DUPLICATE_SEGMENT` + `V5_CLIPPING_MASKED_RAW_CONFLICT`, `4 m` `BORDER_GAP`, `130 m` `WIDE_CORRIDOR_SEPARATION`, and `GCP_VERIFIED` handling | **PASSED** |
| `test_real_baramati_historical_seam_benchmarks_read_only` | Live read-only verification of `Jalgaon_KP <-> Sayambachiwadi` (`RAW_SOURCE_CONFLICT`), `Karhati <-> Jalgaon_Supe` (`V5_CLIPPING_MASKED_RAW_CONFLICT`), `Late <-> Malwadi_Late` (`2,711.87 m` clean raw -> `PURE_V5_ALIGNMENT_ARTIFACT`), `Karanje <-> Waghalwadi` (`~130 m` `WIDE_CORRIDOR_SEPARATION`), and `Malegaon_Khurd <-> Baramati_Rural` (`VISUAL_REFERENCE_ONLY_ONE_SIDE`) | **PASSED** |
| Complete `pytest -v` regression suite | Phase 3 (`9`), Phase 4.1 (`7`), Phase 4.2 (`2`), Phase 4.3 (`3`), Phase 4.4 (`5`), Phase 4.5 (`3`), Phase 4.6 (`3`), Phase 4.7 (`2`) | **`34 / 34 PASSED in 26.38 s`** |

---

## 3. Read-Only 117-Village Seam Benchmark & Raw-vs-V5 Reconciliation

Executed across all **117** live PostGIS villages (`96.801 s` total including loading/planar graphs; **`10.463 s`** for seam network extraction across `307` candidate pairs within `150.0 m`):

### A. Taluka-Wide Seam Inventory (`307` Candidate Pairs)

| Metric | Observed Result |
|---|---|
| Villages evaluated | `117` |
| Candidate village pairs (`<= 150.0 m` probe) | `307` (covering **`13 / 13`** V5 failed seams + all `307` touching/corridor pairs) |
| `CONSISTENT_SHARED_EDGE` | `200` (`499,019.41 m` total exact raw shared border length across taluka) |
| `OVERLAP_CONFLICT` | `13` (`9` > `0.01 Ha`, `4` micro `< 0.0001 Ha`; total **`66.500343 Ha`** raw overlap) |
| `BORDER_GAP_DETECTED` | `21` |
| `WIDE_CORRIDOR_SEPARATION` (`25–150 m`) | `32` |
| `MISMATCHED_SEGMENTS` | `41` |
| **Positional Ground Accuracy (`ground_control_points = 0`)** | **`302` `UNVERIFIED_NO_GCP`**, **`5` `VISUAL_REFERENCE_ONLY_ONE_SIDE`** (`Malegaon_Khurd`), **`0` `GCP_VERIFIED`** |
| Root-cause diagnosis vs V5 (`307` matched pairs) | `CONSISTENT_WITH_V5_PASS`: `236`, `RAW_GAP_WITH_V5_PASS`: `50`, `PURE_V5_ALIGNMENT_ARTIFACT`: `9`, `V5_CLIPPING_MASKED_RAW_CONFLICT`: `7`, `MISSING_CORRIDOR_OR_BFS_DRIFT`: `3`, `RAW_SOURCE_CONFLICT`: `2` |

*(Note: `170` additional pairs in `Baramati_V5_Seam_Validation_Report.csv` sit `> 150 m` apart in raw `SQLITE_GAT`, all passing in V5 with `shared_len_m = 0.0, overlap_ha = 0.0, seam_mismatch_m = 0.0`.)*

### B. All `9` Major Pre-Existing Raw Overlaps (`> 0.01 Ha`)

| Seam Pair | Raw Overlap (`Ha`) | Conflicting Parcel Pairs | V5 Reported Overlap (`Ha`) | V5 `seam_ok` | Diagnosis |
|---|---:|---:|---:|---|---|
| `Karhati <-> Jalgaon_Supe` | `15.8225` | `39` | `0.0001` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |
| `Lonibhapkar <-> Sayambachiwadi` | `15.5557` | `40` | `0.0002` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |
| `Sayambachiwadi <-> Bhilarwadi` | `13.9020` | `21` | `0.0001` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |
| `Sayambachiwadi <-> Jalgaon_KP` | `12.9034` | `22` | `7.0298` | `False` | `RAW_SOURCE_CONFLICT` |
| `Deulgaon_Rasal <-> Jalgaon_Supe` | `3.7478` | `17` | `0.0000` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |
| `Sayambachiwadi <-> Mudhale` | `1.5740` | `11` | `0.0000` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |
| `Jalgaon_Supe <-> Jalgaon_KP` | `1.5501` | `9` | `0.0153` | `True` | `RAW_SOURCE_CONFLICT` |
| `Sayambachiwadi <-> Jalkewadi` | `0.8380` | `4` | `0.0000` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |
| `Sayambachiwadi <-> Malwadi` | `0.6068` | `7` | `0.0001` | `True` | `V5_CLIPPING_MASKED_RAW_CONFLICT` |

### C. All `13` Failed V5 Seams Reconciled Against `RAW_BHUNAKSHA`

| Seam Pair | Raw Shared (`m`) | Raw Overlap (`Ha`) | Raw Min Sep (`m`) | V5 Fail Metrics | Diagnosis |
|---|---:|---:|---:|---|---|
| `Sayambachiwadi <-> Jalgaon_KP` | `0.00` | `12.9034` | `0.00` | `overlap=7.0298 Ha` | `RAW_SOURCE_CONFLICT` |
| `Malwadi_Late <-> Late` | `2,711.87` | `0.0000` | `0.00` | `overlap=0.5090 Ha` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Pahunewadi <-> Khandaj` | `2,605.66` | `0.0000` | `0.00` | `overlap=0.0528 Ha` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Malegaon_Budruk <-> Yelevasti` | `1,987.03` | `0.0000` | `0.00` | `overlap=0.0902 Ha` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Bhondvewadi <-> Chandgudewadi` | `257.86` | `0.0000` | `0.00` | `overlap=0.1496 Ha` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Khandobachiwadi <-> Waghalwadi` | `680.32` | `0.0000` | `0.00` | `mismatch=11.082 m` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Modhave <-> Magarwadi` | `383.97` | `0.0000` | `0.00` | `mismatch=10.440 m` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Gojubavi <-> Barhanpur` | `240.82` | `0.0000` | `0.00` | `mismatch=9.123 m` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Katphal <-> Sawantwadi` | `257.71` | `0.0000` | `0.00` | `mismatch=6.393 m` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Murti <-> Umbarwadi` | `0.00` | `0.0000` | `18.98` | `mismatch=9.233 m` | `PURE_V5_ALIGNMENT_ARTIFACT` |
| `Karanje <-> Waghalwadi` | `0.00` | `0.0000` | `130.03` | `mismatch=12.102 m` | `MISSING_CORRIDOR_OR_BFS_DRIFT` |
| `Baburdi <-> Tardoli` | `0.00` | `0.0000` | `61.84` | `mismatch=5.863 m` | `MISSING_CORRIDOR_OR_BFS_DRIFT` |
| `Gadikhel <-> Jaradwadi` | `0.00` | `0.0000` | `57.19` | `mismatch=9.329 m` | `MISSING_CORRIDOR_OR_BFS_DRIFT` |

---

## 4. Limitations, Unresolved Conflicts & Recommendations

1. **Zero Independent RTK/GNSS Survey Control (`0 / 307` GCP-Verified Seams):**
   - `acis_v6.ground_control_points` currently has **`0`** rows. `302 / 307` seams are `UNVERIFIED_NO_GCP`, and `5 / 307` (`Malegaon_Khurd` borders) carry only non-RTK Google Earth visual reference (`final_gat_mmkh.kmz` on one side). **Limitation:** Even a `CONSISTENT_SHARED_EDGE` seam (`200` pairs) proves vector sheet topology only—not true sub-meter ground coordinates.
2. **Systemic Raw Overlap Cluster Centered on `Sayambachiwadi` (`6 / 9` Overlaps) & `Karhati <-> Jalgaon_Supe`:**
   - **Limitation / Unresolved Conflict:** `66.50 Ha` of raw cross-village parcel overlap cannot be resolved geometrically (snapping/clipping destroys legal parcel area, as happened in V5 clipping!). Requires revenue 7/12 village-membership cross-checks and surveyor sign-off (Phase 5+ human-in-the-loop workflow).
3. **Unmapped River / Canal Belt Corridors (`32` Wide Corridors, e.g. `Karanje <-> Waghalwadi` `130.03 m`):**
   - **Limitation:** `SQLITE_GAT` excludes unnumbered river/canal/+P strips (`> 25 m`), creating physical separations (`32` pairs) that must never be forcibly pulled shut across rivers or canals during future seam reconciliation.
4. **Recommendations:**
   - Collect verified anchor GCPs (canal bridges, highway junctions, survey benchmarks) across all `117` villages before any Phase 5 alignment solver updates seams.
   - Replace sequential BFS seam propagation with joint constrained reconciliation only after resolving `Sayambachiwadi` / `Karhati` / `Jalgaon_Supe` raw overlap duplicates via 7/12 attribution.

---

## 5. Data-Protection & Environment Verification

- **`acis_v6` PostgreSQL unchanged:** `alembic = 89a5bd3ca9f4`; `villages = 117`, `parcels = 51,922`, `parcel_geometry_versions = 51,922`, `parcel_owners = 247,866`, `ingestion_rejections = 9`, `ingestion_batches = 121`, `planar_vertices = 0`, `planar_edges = 0`, `village_seams = 0`, `ground_control_points = 0`.
- **Original SQLite SHA-256 unchanged:** `1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437`.
- **Zero modifications** to V4/V5/V6 alignment code, V5 CSVs, schema, or GitHub remote.
