# ACIS V6 Subphase 6.6 — Pre-Implementation Inspection Report

**Inspection Date:** `2026-12-16`  
**Status:** Stage A Complete (Zero source/DB edits during inspection)

## 1. Verified Baseline State
- **Database:** `acis_v6` (`127.0.0.1:5436`, PostgreSQL `16.4`, PostGIS `3.4.3`, Alembic `0002_phase4_planar_topology`)
- **Protected Counts:** `117` villages, `51,922` `RAW_BHUNAKSHA`, `51,922` `v1`, `531` `v2`, `0` `HUMAN_APPROVED`, `6,829` `PENDING` reviews, `247,866` `parcel_owners`, `1,150` `processing_jobs`, `139` `ground_control_points` (`86 FIT`, `28 VALIDATE`, `25 AUDIT` — all `BENCHMARK_KMZ` `SOFT`; `0` `RTK_GNSS`/`SURVEY_RECORD`).
- **Source Checksums:**
  - `soilpilot_cadastral.sqlite`: `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437`
  - `malegaon_khurd_benchmark.kmz`: `9dca782ef1d29046c0851f597f45e0997f231a31bd31926fe610de3b294e0b60`

## 2. Repository Gaps Found
1. `celery` and `redis` Python packages are not yet installed in `acis_v6/backend/.venv` or listed in `requirements.txt`.
2. `acis_v6/database/docker-compose.yml` runs `postgis` only; no local Redis service is configured yet.
3. `processing_jobs` has `job_id`, `scope_type` (`VILLAGE|BLOCK|TALUKA|INGESTION`), `scope_id`, `celery_task_id`, `status` (`QUEUED|RUNNING|SUCCEEDED|FAILED|CANCELLED`), `started_at`, `finished_at`, `runtime_sec`, `error_log`, `created_at` — no `job_type` or `user_id` column, so `scope_id` (`<job_type>:<target>`) + `audit_logs` (`entity_type='processing_job'`) will store ownership & summaries cleanly without any schema migration.
