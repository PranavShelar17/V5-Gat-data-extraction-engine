# Phase 4.3 Implementation Report — Module 2: Geometry Quality Engine

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`21 / 21` pytest passed)** — Stopped cleanly before Phase 4.4  
**Schema & Database Impact:** Zero schema changes (`alembic = 89a5bd3ca9f4`); zero modifications to `RAW_BHUNAKSHA` (`51,922` unchanged); zero edits to V4/V5/V6 alignment code; zero GitHub pushes

---

## 1. Module Implemented

- **`acis_v6/backend/app/gis/geometry_quality.py`** (`GEOMETRY_QUALITY_ALGORITHM_VERSION = "v6_geom_quality_1.0"`):
  - **Immutable data models:**
    - `QualityParcelInput` — lightweight container for synthetic or candidate parcel validation alongside live `RawParcelContext` records.
    - `GeometryQualityConfig` — explicit configurable thresholds (`small_polygon_high_sqm = 10.0`, `small_polygon_medium_sqm = 100.0`, `area_mismatch_medium_pct = 25.0`, `area_mismatch_critical_pct = 75.0`, `min_segment_length_m = 0.01`, `min_spike_angle_deg = 1.0`, `max_village_outlier_dist_m = 15000.0`, `small_hole_area_sqm = 250.0`, plus UTM Easting/Northing plausibility bounds).
    - `GeometryQualityIssue` — structured classification record containing `(village_code, parcel_id, gat_no, issue_category, severity, source_geom_version_id, metric_value, diagnostic_msg, recommended_action, source_stage)`.
    - `VillageQualityReport` — deterministic village-level summary with category and severity counts (`issues_by_category`, `issues_by_severity`, `clean_parcel_count`, `issue_count`).
  - **Public API:**
    - `evaluate_parcel_geometries(...)` — runs all **13** non-destructive checks plus surfaces rejected source rows (`RejectedRawRecord` -> `source_stage = "INGESTION_REJECTION"`):
      1. `INVALID_POLYGON`
      2. `SELF_INTERSECTION`
      3. `EMPTY_GEOMETRY`
      4. `DUPLICATE_GEOMETRY` (canonical normalized WKB SHA-256 comparison without altering coordinates)
      5. `DUPLICATE_GAT_ID`
      6. `UNEXPECTED_GEOM_TYPE`
      7. `ZERO_AREA_GEOMETRY`
      8. `EXTREMELY_SMALL_POLYGON` (`< 10.0 m²` -> `HIGH`, `< 100.0 m²` -> `MEDIUM`)
      9. `UNEXPECTED_MULTIPART`
      10. `COORDINATE_OUTLIER` (UTM zone corridor bounds and `> 15,000 m` displacement from village median centroid)
      11. `SUSPICIOUS_AREA_CHANGE` (UTM measured area vs `recorded_area_ha * 10,000`)
      12. `INVALID_OR_SPIKE_RING` (`< 0.01 m` consecutive segment length or `< 1.0°` interior ring spike angle across exteriors and interiors)
      13. `UNUSUAL_INTERNAL_HOLES` (interior ring presence and smallest hole area)
    - `evaluate_village_geometry_quality(dataset: RawVillageDataset, config=None)` — executes the full suite directly against a loaded read-only PostGIS `RawVillageDataset`.

---

## 2. Automated Verification (`pytest -v`)

| Test Module & Case | Verified Scope | Result |
|---|---|---|
| `tests/test_phase4_3_geometry_quality.py::test_clean_parcel_has_zero_issues_and_zero_mutation` | Clean 1.00 Ha synthetic box reports `0` issues and identical WKB SHA-256 before/after check | **PASSED** |
| `tests/test_phase4_3_geometry_quality.py::test_all_13_synthetic_quality_categories_detected_without_repair` | Synthetic suite triggers all `13` categories cleanly while leaving invalid bowtie/hole geometries un-repaired (`not bowtie.is_valid`, `not bad_hole_poly.is_valid`) | **PASSED** |
| `tests/test_phase4_3_geometry_quality.py::test_real_baramati_quality_benchmarks_read_only` | Live read-only check of `Ambi_Khurd` (`Gat 801`), `Chandgudewadi` (`Gat 369/370`), `Naroli` (`Gat 113` rejection), and `Malegaon_Khurd` (`222` parcels) | **PASSED** |
| Complete regression suite (`tests/test_*.py`) | Phase 3 (`9`), Phase 4.1 (`7`), Phase 4.2 (`2`), Phase 4.3 (`3`) | **`21 / 21 PASSED in 2.00 s`** |

---

## 3. Read-Only Real Baramati 117-Village Benchmark

Executed non-destructively across all **117** live PostGIS villages in **`4.605 s`** total runtime:

### A. Taluka-Wide Baseline Summary (`RAW_BHUNAKSHA` + `ingestion_rejections`)

| Metric | Observed Value |
|---|---|
| Villages evaluated | `117` |
| Accepted `RAW_BHUNAKSHA` parcels checked | `51,922` |
| Rejected inputs surfaced (`INGESTION_REJECTION`) | `9` |
| Clean parcels (zero raw quality flags) | `11,807` |
| Total diagnostic issue records emitted | `40,176` |
| `SUSPICIOUS_AREA_CHANGE` | `40,096` (`33,179` `CRITICAL` >= 75% diff, `6,917` `MEDIUM` 25–75% diff) |
| `EXTREMELY_SMALL_POLYGON` | `52` (`4` `HIGH` `< 10 m²`, `48` `MEDIUM` `10–100 m²`) |
| `INVALID_OR_SPIKE_RING` | `19` (`7` `MEDIUM` spikes `< 1.0°`, `12` `LOW` short/duplicate segments `< 0.01 m`) |
| `SELF_INTERSECTION` | `9` (all `CRITICAL`, from `ingestion_rejections`) |
| `DUPLICATE_GEOMETRY` / `DUPLICATE_GAT_ID` / `UNEXPECTED_MULTIPART` / `UNUSUAL_INTERNAL_HOLES` / `INVALID_POLYGON` / `EMPTY_GEOMETRY` / `ZERO_AREA_GEOMETRY` / `COORDINATE_OUTLIER` | `0` across accepted `RAW_BHUNAKSHA` rows |

Severity totals across all `40,176` emitted issue records:
- `CRITICAL`: `33,188` (`33,179` `SUSPICIOUS_AREA_CHANGE` + `9` `SELF_INTERSECTION`)
- `MEDIUM`: `6,972` (`6,917` `SUSPICIOUS_AREA_CHANGE` + `48` `EXTREMELY_SMALL_POLYGON` + `7` `INVALID_OR_SPIKE_RING`)
- `HIGH`: `4` (`Ambi_Khurd` Gat `801` = `0.0260 m²`, `Bhondvewadi` Gat `289` = `5.0741 m²`, `Chandgudewadi` Gat `369` = `8.3742 m²`, `Chandgudewadi` Gat `370` = `9.4751 m²`)
- `LOW`: `12` (`12` `INVALID_OR_SPIKE_RING` short/duplicate segment rings)

### B. Representative Benchmark Villages

| Village | Parcels (`Rejected`) | Clean | Eval Time (`ms`) | Key Observed Issues |
|---|---|---|---|---|
| **Ambi_Khurd** (`272500130317140000`) | `289` (`0`) | `48` | `10.28` | `Gat 801`: `EXTREMELY_SMALL_POLYGON` (`HIGH`, `0.0260 m²`) + `INVALID_OR_SPIKE_RING` (`MEDIUM`, `0.0035°`, `2` spikes); `240` `SUSPICIOUS_AREA_CHANGE` (`222` `CRITICAL`, `19` `MEDIUM` total across village) |
| **Chandgudewadi** (`272500130317180000`) | `355` (`0`) | `70` | `14.13` | `Gat 369`: `8.3742 m²` (`HIGH`), `99.90%` area discrepancy (`8.37` vs `8000.00 m²`, `CRITICAL`), `0.0776°` spike (`MEDIUM`); `Gat 370`: `9.4751 m²` (`HIGH`), `99.94%` mismatch (`9.48` vs `16450.00 m²`, `CRITICAL`), `0.1769°` spike (`MEDIUM`); `4` total `INVALID_OR_SPIKE_RING` |
| **Naroli** (`272500130317080000`) | `191` (`1`) | `16` | `9.58` | `Gat 113`: `SELF_INTERSECTION` (`CRITICAL`, `source_stage = "INGESTION_REJECTION"`, `Ring Self-intersection[74.4338285 18.3263943]`); `175` `SUSPICIOUS_AREA_CHANGE` |
| **Malegaon_Khurd** (`272500130317870000`) | `222` (`0`) | `33` | `11.85` | `189` `SUSPICIOUS_AREA_CHANGE` (`166` `CRITICAL`, `23` `MEDIUM`); `0` invalid/small/spike polygons |

### C. Key Empirical Finding on `SUSPICIOUS_AREA_CHANGE` (`40,096` Flags)

Direct read-only comparison across PostgreSQL (`parcels`, `parcel_owners`) and original SQLite (`fields`, `field_owners`) verified why `SUSPICIOUS_AREA_CHANGE` triggers frequently when checking raw `parcels.recorded_area_ha`:
- In the legacy `soilpilot_cadastral.sqlite` extract, `fields.recorded_area_ha` frequently contains **only a single owner's or subdivision row's area** rather than the aggregate whole-Gat `7/12` area.
  - *Example (`Ambi_Khurd` Gat `100`):* `parcels.recorded_area_ha = 0.470000 Ha` (single-owner value), whereas `SUM(parcel_owners.recorded_area) = 2.37 Ha` (`23,700 m²`), closely matching measured geometry `23,271.44 m²` (`~1.8%` difference).
  - *Example (`Malegaon_Khurd` Gat `10`):* `parcels.recorded_area_ha = 0.400000 Ha`, `SUM(parcel_owners.recorded_area) = 0.60 Ha` (`6,000 m²`), measured `5,686.65 m²` (`~5.2%` difference).
  - *Genuine geometry collapse (`Chandgudewadi` Gat `369/370`):* Both `recorded_area_ha` (`0.80 / 1.645 Ha`) and `SUM(parcel_owners.recorded_area)` (`6.88 / 6.58 Ha`) vastly exceed the `8.3742 m²` and `9.4751 m²` polygons (`~99.9%` shrinkage).
- **Recommended Enhancement (Phase 4.9 calibration):** Enrich triage by comparing polygon area against **both** `parcels.recorded_area_ha` and `SUM(parcel_owners.recorded_area)` (plus Pot-Kharaba where applicable) so collapsed slivers remain `CRITICAL` while single-share 7/12 extraction artifacts are cleanly separated during QA triage. Note that pot-kharaba / multi-owner share rules in Maharashtra 7/12 records require careful domain verification before automated reclassification.

---

## 4. Data-Protection & Environment Verification

- **Database row counts (`acis_v6`):** `villages = 117`, `parcels = 51,922`, `parcel_geometry_versions = 51,922`, `parcel_owners = 247,866`, `ingestion_rejections = 9`, `ingestion_batches = 121`, `planar_vertices = 0`, `planar_edges = 0`, `village_seams = 0` (`alembic_version = 89a5bd3ca9f4`).
- **Original SQLite SHA-256 unchanged:** `1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437`.
- **No unnecessary packages installed**; **zero modifications** to `RAW_BHUNAKSHA`, schema, legacy alignment scripts, or GitHub remote.
