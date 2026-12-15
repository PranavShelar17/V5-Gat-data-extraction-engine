# ACIS V6 Phase 5.5 Implementation Report
## Per-Parcel Validation, Priority Review Queueing & Candidate Comparison Exporter Suite

**System:** ACIS V6 (Autonomous Cadastral Intelligence System)  
**Phase:** 5.5 (`v6_phase5_validator_1.0` / `v6_phase5_comparison_exporter_1.0`)  
**Date (UTC):** `2026-12-15T07:15:02Z`  
**Database & Revision:** PostgreSQL 16 + PostGIS 3.4 (`acis_v6`, `127.0.0.1:5436`, Alembic revision `0002_phase4_planar_topology`, DB size `820 MB`)  
**Pre-Phase-5.5 Backup:** `acis_v6/database/backups/acis_v6_pre_phase5_5_20261215.dump` (`217,986,347` bytes; `328` `pg_restore --list` TOC items; SHA-256: `358b165bccb13c2714ba5aace6849514ec09214657b12e0f8643b766f668f42a`)

---

## 1. Executive Summary

Phase 5.5 implemented and executed an automated **Per-Parcel Raw-vs-Candidate Validation Engine**, **Explainable Priority Review Queueing Engine**, and **PII-Free 6-Layer Candidate Comparison Exporter Suite** across all **117 Baramati villages** (`51,922` `SQLITE_GAT` parcels) while keeping `RAW_BHUNAKSHA`, `CANDIDATE_ALIGNED`, legacy V4/V5 scripts, source SQLite, and GitHub completely unmodified.

Every flagged parcel enters `human_reviews` strictly with `decision = 'PENDING'` (`0` `HUMAN_APPROVED` rows), and zero parcel rows are marked `VERIFIED` (`0` rows with `mean_error_m IS NOT NULL` or `indep_check_count > 0`) because `0` independent RTK/GNSS or surveyed land-record control points currently exist in `acis_v6`.

During full 117-village verification, strict GeoJSON read-back checks exposed a genuine cross-CRS defect that UTM-only checking missed: **6 `CANDIDATE_ALIGNED` polygons** across 3 villages (`Palshiwadi` Gats `307`/`308`, `Waghalwadi` Gats `1`/`2`, `Sangvi` Gats `1`/`3`) are valid in `EPSG:32643` (`min_clearance` between `4.55e-12 m` and `4.96e-11 m`), yet self-intersect when reprojected to `EPSG:4326`. Rather than suppressing read-back assertions or silently mutating candidate geometry, `validator.py` was upgraded to detect `WGS84_REPROJECTION_DEGENERACY`, flag all 6 parcels `UNRESOLVED` (`P0_CRITICAL`, `score = 54.0`), and queue them into `human_reviews`, while `comparison_exporter.py` explicitly records documented upstream WGS84 degeneracies without masking `invalid_feature_count`.

---

## 2. Implemented & Updated Modules

| Component | Path | Version / Symbol | Responsibility |
|---|---|---|---|
| **Per-Parcel Validation & Queue Engine** | [validator.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/validator.py) | `VALIDATOR_VERSION = "v6_phase5_validator_1.0"` | Evaluates each `CANDIDATE_ALIGNED` vs `RAW_BHUNAKSHA` parcel; detects `WGS84_REPROJECTION_DEGENERACY`; persists idempotent per-parcel `ValidationResult` + `PENDING` `HumanReview` rows + conflict seam review rows. |
| **Comparison Exporter Suite** | [comparison_exporter.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/comparison_exporter.py) | `COMPARISON_EXPORTER_VERSION = "v6_phase5_comparison_exporter_1.0"` | Reuses `app.gis.exporters` helpers to export 6 PII-free layers per village (`GPKG`, `GeoJSON`, `KML`, `KMZ`, `CSV`, `JSON`) and runs strict round-trip read-back checks (`1,872` checks across `117` villages). |
| **Package Exports** | [__init__.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/__init__.py) | Public Phase 5.5 API | Re-exports `ValidatorConfig`, `evaluate_village_per_parcel_validation`, `persist_village_per_parcel_validation_and_queue`, `build_taluka_priority_review_queue`, `export_village_comparison_bundle`, `validate_comparison_export`. |
| **117-Village Batch Orchestrator** | [run_phase5_5_validation_and_exports.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/scripts/run_phase5_5_validation_and_exports.py) | CLI entry point | Runs 4-worker parallel validation, DB persistence, master CSV queue generation (`Priority_Review_Queue_Baramati_117.csv`), comparison exports, and SHA-256 source/archive integrity verification. |
| **Phase 5.5 Verification Suite** | [test_phase5_5_validation_and_exports.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_5_validation_and_exports.py) | 7 pytest tests | Synthetic + isolated PostgreSQL DB + PII exclusion + idempotency + WGS84 degeneracy + live 117-village acceptance tests. |

---

## 3. Architecture & Safeguards

1. **Non-Destructive Reuse of Phase 4/5 Foundations:**
   - Planar graph topology (`build_village_planar_graph`), parcel adjacency (`build_village_adjacency`), sliver/shard morphometry (`detect_slivers`), and gap/overlap analysis (`detect_topology_issues`) run identically on `RAW_BHUNAKSHA` and `CANDIDATE_ALIGNED` geometries in memory (`EPSG:32643`) without altering any source record.
   - Export helpers (`_reproject_geom`, `_geom_to_kml_xml`, `_records_to_arrays`, `_escape_xml`, `FORBIDDEN_PII_COLUMNS`) are imported directly from [exporters.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/gis/exporters.py) without duplication.
2. **Idempotent Database Persistence:**
   - Per-village persistence computes `bundle_hash` (SHA-256 of config hash, village code, planar graph hash, and every parcel validation tuple) and writes an `audit_logs` record (`action = 'PHASE_5_5_PER_PARCEL_VALIDATION'`).
   - Re-running unchanged villages returns `reused_existing = True` (`114` villages reused cleanly on Pass 2; only the `3` updated villages — `Palshiwadi`, `Waghalwadi`, `Sangvi` — refreshed their parcel rows cleanly without duplicating `validation_results` or `human_reviews`).
   - Village-border `CONFLICT_FLAGGED` seams (`75` seams) are joined canonically via `vs.village_a_id = :vid` and `NOT EXISTS (SELECT 1 FROM human_reviews hr WHERE hr.seam_id = vs.seam_id)` so adjacent villages never create duplicate seam reviews under parallel execution.
3. **Strict Epistemic & PII Guarantees:**
   - Visual correspondence checkpoints (`BENCHMARK_KMZ`) populate `visual_ref_count` / `visual_ref_error_m` in analytical CSV/JSON outputs and review notes only, setting `positional_accuracy_claim = 'UNVERIFIED_VISUAL_BASEMAP_ONLY'` — never `VERIFIED`.
   - `survey_indep_count` and `survey_error_m` remain `0` / `NULL` unless `source in SURVEY_GRADE_SOURCES` (`RTK_GNSS`, `SURVEY_RECORD`) with `split_role == 'AUDIT'`.
   - Landholder PII columns (`holder_name`, `khata_no`) are excluded from all queries, exports, CSV columns, and `human_reviews.reviewer_notes` (`DB_PII_KEY_HITS = 0`).

---

## 4. Verification, Immutability & Source Checksums

| Check | Expected / Pre-Run State | Post-Phase-5.5 Verified State | Status |
|---|---|---|---|
| **Complete pytest Suite** | `63` prior tests + `7` Phase 5.5 tests | **`70 / 70` passed in `17.76s`** (`0` failed, `0` skipped) | PASS |
| **117-Village Batch Runtime** | All `117` Baramati villages | **`61.63s`** (`4` workers, `51,922` parcels, `117/117` export bundles valid) | PASS |
| **Alembic Migration Revision** | `0002_phase4_planar_topology` | `0002_phase4_planar_topology` (no schema change) | PASS |
| **`RAW_BHUNAKSHA` Immutable Count** | `51,922` (`AUTHORITATIVE_VECTOR`) | `51,922` (`AUTHORITATIVE_VECTOR`) | PASS |
| **`CANDIDATE_ALIGNED` Count** | `51,922` (`AI_ALIGNED`) | `51,922` (`AI_ALIGNED`) | PASS |
| **`WMS_RECOVERED` Count** | `5,878` (`RASTER_RECOVERED`) | `5,878` (`RASTER_RECOVERED`) | PASS |
| **`HUMAN_APPROVED` Count** | `0` | **`0`** (`0` `APPROVED` rows in `human_reviews`) | PASS |
| **`VERIFIED` / `mean_error_m` Rows** | `0` | **`0`** `VERIFIED` rows; **`0`** rows with `survey_error_populated` | PASS |
| **Source SQLite SHA-256** | `soilpilot_cadastral.sqlite` (`126,197,760` bytes) | `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437` (`unchanged=True`) | PASS |
| **Malegaon_Khurd Archive SHA-256** | `malegaon_khurd_benchmark.kmz` (`66,055` bytes) | `9dca782ef1d29046c0851f597f45e0997f231a31bd31926fe610de3b294e0b60` (`unchanged=True`) | PASS |
