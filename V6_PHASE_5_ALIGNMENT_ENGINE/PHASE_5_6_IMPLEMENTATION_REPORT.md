# ACIS V6 Phase 5.6 Implementation Report
## Controlled P0/P1 Issue Investigation & Non-Destructive Candidate Remediation

**System:** ACIS V6 (Autonomous Cadastral Intelligence System)  
**Phase:** 5.6 (`v6_phase5_6_remediation_1.0`)  
**Date (UTC):** `2026-12-15T09:41:44Z`  
**Database & Revision:** PostgreSQL 16 + PostGIS 3.4 (`acis_v6`, `127.0.0.1:5436`, Alembic revision `0002_phase4_planar_topology`, DB size `832 MB`)  
**Pre-Phase-5.6 Backup:** `acis_v6/database/backups/acis_v6_pre_phase5_6_20261215.dump` (`218,969,752` bytes; `328` `pg_restore --list` TOC lines; SHA-256: `4ee6e0fc6d73b98908b00769137265193fe891c60ebdb5520ae950fd8cacdfdf`)

---

## 1. Executive Summary

Phase 5.6 executed a controlled, read-first investigation of all **`222` `P0_CRITICAL`**, **`710` `P1_HIGH`**, **`6` `WGS84_REPROJECTION_DEGENERACY`**, **`145` overlap-expansion**, and **`75` `CONFLICT_FLAGGED` seam** issues across all **117 Baramati villages** (`51,922` `SQLITE_GAT` parcels), and implemented a non-destructive shared-vertex remediation engine.

Two root findings reshaped the diagnostic baseline honestly:
1. **`0 / 77` overlap pairs (`0` newly collided disjoint parcels):** Every single one of the `77` overlap pairs (`145` parcels in Phase 5.5, `148` after `v2` shared-vertex nudges) already had `raw_intersection_area > 0` (`DUPLICATE_COVERAGE`) in `RAW_BHUNAKSHA`. `validator.py` was updated to classify these accurately as `PRE_EXISTING_OVERLAP_EXPANSION` rather than mislabeling them as solver-induced collisions (`NEW_OVERLAP_INDUCED = 0`).
2. **All `6` `WGS84_REPROJECTION_DEGENERACY` polygons + `525` additional `< 5 cm` boundary-pinch / shared-neighbor parcels (`531` total across `101` villages) were remediated into `CANDIDATE_ALIGNED` `version_no = 2`:** Using local shared-vertex clearance nudges (`<= 0.50 m`, `0.10 m` on all 6 WGS84-invalid Gats), every `version_no = 2` polygon is valid in both `EPSG:32643` and `EPSG:4326` (`CANDIDATE_ALIGNED_v2_invalid_any_crs = 0`), reducing Baramati `UNRESOLVED` parcels from **`6` -> `0`** and GeoJSON read-back invalidities from **`6` -> `0`** across all `117 / 117` comparison export bundles.

All `RAW_BHUNAKSHA` (`51,922`) and `CANDIDATE_ALIGNED` `version_no = 1` (`51,922`) geometries remain untouched, `HUMAN_APPROVED = 0`, `VERIFIED = 0`, and `74 / 74` pytest checks pass.

---

## 2. Implemented & Updated Modules

| Component | Path | Version / Role |
|---|---|---|
| **Remediation Engine** | [remediation.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/remediation.py) | `REMEDIATION_VERSION = "v6_phase5_6_remediation_1.0"`; `remediate_wgs84_degeneracies_for_village` & idempotent `persist_remediated_candidate_versions` (`version_no = 2`). |
| **Per-Parcel Validator** | [validator.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/validator.py) | Added `version_no: int \| None` filter to `load_candidate_parcels_for_village` and separated `NEW_OVERLAP_INDUCED` (`r_ov <= 0.01`) from `PRE_EXISTING_OVERLAP_EXPANSION` (`r_ov > 0.01`). |
| **Package Exports** | [__init__.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/__init__.py) | Exports all Phase 5.6 remediation classes and persistence functions. |
| **Batch Orchestrator** | [run_phase5_6_remediation.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/scripts/run_phase5_6_remediation.py) | Scans all 117 villages (`50.79s`), persists `version_no = 2` (`531` rows), writes [phase5_6_remediation_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_6_remediation_summary.json). |
| **Verification Suite** | [test_phase5_6_remediation.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_6_remediation.py) | `4` tests covering synthetic shared-vertex remediation, overlap classification, DB version isolation/idempotency, and live 117-village acceptance. |

---

## 3. Data Protection & Immutability Verification

| Protection Invariant | Post-Phase-5.6 Verified State |
|---|---|
| **`RAW_BHUNAKSHA` (`version_no = 1`, `is_current = True`)** | **`51,922`** rows (unchanged) |
| **`CANDIDATE_ALIGNED` `version_no = 1` (`is_current = False`)** | **`51,922`** rows (unchanged; original Phase 5.4 geometry preserved) |
| **`CANDIDATE_ALIGNED` `version_no = 2` (`is_current = False`, `review_status = 'PENDING'`)** | **`531`** rows (`0` invalid in `EPSG:32643` or `EPSG:4326`) |
| **`HUMAN_APPROVED` Geometries / `APPROVED` Reviews** | **`0`** `HUMAN_APPROVED`; **`0`** `APPROVED` (`6,438` `PENDING` in `human_reviews`) |
| **`VERIFIED` Status / Survey Error Rows** | **`0`** `VERIFIED`; **`0`** rows with `mean_error_m IS NOT NULL` or `indep_check_count > 0` |
| **Schema / Alembic Revision** | `0002_phase4_planar_topology` (zero schema migrations) |
| **Source SQLite & MMKH Archive SHA-256** | `sqlite_unchanged = True` (`1bd15dcc...f437`), `mmkh_archive_unchanged = True` (`9dca782e...0b60`) |
| **Full Repository Regression Suite** | **`74 / 74` passed in `18.14s`** (`0` failed, `0` skipped) |
