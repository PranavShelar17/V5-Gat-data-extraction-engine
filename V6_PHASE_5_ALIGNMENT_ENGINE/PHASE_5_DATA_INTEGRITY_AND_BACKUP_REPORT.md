# ACIS V6 Phase 5 Data Integrity & Backup Verification Report

**Verification Date:** `2026-12-16T06:51:26Z`  
**Database Container:** `acis_v6_postgis` (`127.0.0.1:5436`, Alembic `0002_phase4_planar_topology`)

---

## 1. Source Files & Archive Immutability

| Asset | Size (Bytes) | Verified SHA-256 | Baseline Match |
|---|---:|---|---|
| `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` | `126,197,760` | `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437` | **UNCHANGED** |
| `acis_v6/data/reference/malegaon_khurd_benchmark.kmz` | `66,055` | `9dca782ef1d29046c0851f597f45e0997f231a31bd31926fe610de3b294e0b60` | **UNCHANGED** |

---

## 2. Phase 5.9 Backup & Isolated Restore Verification

- **Backup File:** `acis_v6/database/backups/acis_v6_pre_phase5_9_20261216.dump`
- **Size / TOC Lines:** `219,829,784` bytes / `328` `pg_restore --list` lines
- **SHA-256:** `3bc3b7bdad177d645993c20c3ea0cf1fb6030b250284362a24aeec956792283c`
- **Isolated Restore Verification (`acis_v6_restore_verify`):**
  - Created temporary DB `acis_v6_restore_verify`, restored via `pg_restore --no-owner --no-privileges`, queried `alembic_version|villages|RAW_BHUNAKSHA|CANDIDATE_v1|CANDIDATE_v2|HUMAN_APPROVED|PENDING_reviews` -> **`0002_phase4_planar_topology|117|51922|51922|531|0|6829`** (100% parity with live `acis_v6`), then dropped `acis_v6_restore_verify`.

---

## 3. Lineage, AuditLog & Privacy Verification

- **Orphaned `v1` without `RAW_BHUNAKSHA`:** `0`
- **Broken `v2` parent lineage (`parent_raw_geom_version_id` / `parent_cand_v1_geom_version_id`):** `0`
- **`v2` proposals missing `PENDING` `human_reviews`:** `0`
- **PII Scan (`holder_name` / `khata_no`):** `0` hits in `human_reviews.reviewer_notes`, `0` hits in `Priority_Review_Queue_Baramati_117.csv` (`1,954,502` bytes) and `Multi_Version_Comparison_531_V2.csv` (`329,764` bytes), `0` hits in API tests.
- **Export Bundles Verified on Disk:** `117` folders in `acis_v6/data/outputs/phase5_comparison/` and `98` folders in `acis_v6/data/outputs/phase5_7_review/`.
