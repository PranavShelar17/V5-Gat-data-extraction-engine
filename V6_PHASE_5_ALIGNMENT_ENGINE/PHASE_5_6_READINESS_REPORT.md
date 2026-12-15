# ACIS V6 Phase 5.6 Readiness Report
## Gate Assessment Before FastAPI Service / MapLibre UI / Human Review Workflow

**Prepared At:** `2026-12-15`  
**Completed Milestones:** Phases 3, 4 (4.1–4.9), and Phase 5 (5.1–5.5) across `117 / 117` Baramati villages (`51,922` `SQLITE_GAT` parcels).  
**Test Suite Status:** **`70 / 70` pytest tests passing** (`17.76s`), `0` skipped, `0` failures.

---

## 1. Phase 5.5 Completion & Database Readiness State

| Readiness Gate Criterion | Verified Evidence | Status |
|---|---|---|
| **Pre-Phase-5.5 Verified Backup** | `acis_v6_pre_phase5_5_20261215.dump` (`217,986,347` bytes, verified via `pg_restore --list` & SHA-256) | **READY** |
| **Immutable Source Data Preserved** | `soilpilot_cadastral.sqlite` (`1bd15dcc...f437`) & `malegaon_khurd_benchmark.kmz` (`9dca782e...0b60`) unchanged; `RAW_BHUNAKSHA = 51,922` | **READY** |
| **Per-Parcel Validation Persistence** | `51,922 / 51,922` per-parcel `ValidationResult` rows persisted idempotently (`114` unchanged reused, `3` updated cleanly) | **READY** |
| **Human Review Queue Seeded Strictly `PENDING`** | `6,442` `human_reviews` (`6,367` parcel rows: `222` `P0_CRITICAL`, `710` `P1_HIGH`, `5,435` `P2_MEDIUM` + `75` `CONFLICT_FLAGGED` seams); **`0` `APPROVED`**; **`0` `HUMAN_APPROVED`** | **READY** |
| **Honest Epistemic Accuracy Isolation** | **`0` `VERIFIED`** rows; **`0`** `survey_error` / `indep_check_count` rows; visual KMZ checks flagged `UNVERIFIED_VISUAL_BASEMAP_ONLY` | **READY** |
| **Comparison Bundles Verified & PII-Free** | `117 / 117` villages (`1,287` files, `~487.5 MB`); `1,872 / 1,872` read-back checks passing; `0` PII key hits in CSV/exports/DB notes | **READY** |

---

## 2. Unresolved Findings & Recommendations Entering Phase 5.6

Before enabling interactive human sign-off (`HUMAN_APPROVED` promotion) or survey-grade certification in Phase 5.6 / Phase 6, the following **four real limitations discovered during Phase 5.4–5.5** must remain visible in the review UI and planning queue:

1. **Zero Survey-Grade RTK/GNSS Ground Control (`0 / 51,922` `VERIFIED`):**
   - Baramati currently has `0` `RTK_GNSS` or `SURVEY_RECORD` checkpoints. Until independent survey measurements are ingested via `gcp_ingestion.py`, **no parcel can transition to `VERIFIED`**, and `CANDIDATE_ALIGNED` geometries remain visually guided alignment proposals only.
2. **`145` Parcels with Solver-Induced Overlap Increase (`> 0.25 m²`, Top of `P0_CRITICAL`):**
   - Even with diffeomorphic safeguards, `145` narrow/slivered parcels gained `> 0.25 m²` overlap (led by `Dandwadi Gat 478`, `Pansarewadi Gat 265`, `Sayambachiwadi Gat 110`). These are isolated at ranks `1..145` in `Priority_Review_Queue_Baramati_117.csv` and require interactive vertex review or local solver step tightening.
3. **`6` Candidate Polygons with Dual-CRS `WGS84_REPROJECTION_DEGENERACY` (`UNRESOLVED`, `P0_CRITICAL`):**
   - `Palshiwadi` (`307`, `308`), `Waghalwadi` (`1`, `2`), and `Sangvi` (`1`, `3`) are valid in `EPSG:32643` (`3.97e-11 m` to `4.55e-12 m` minimum clearance), yet self-intersect upon `EPSG:4326` reprojection. **Action for next solver iteration:** enforce a minimum UTM vertex/edge clearance floor (`>= 0.01 m`) and assert `geom_wgs84.is_valid` inside Phase 5.4's solver before accepting candidate steps.
4. **`75` Unarbitrated Cross-Village Seam Conflicts (`CONFLICT_FLAGGED`):**
   - `858` border parcels touch `75` raw BhuNaksha seam overlaps between adjacent villages. All `75` seams are queued as `P1_HIGH` (`seam_id IS NOT NULL`) inside `human_reviews` (`PENDING`) pending 7/12 revenue-record arbitration.

---

## 3. Approval Gate

Phase 5.5 (`Per-Parcel Validation, Priority Review Queueing & Candidate Comparison Exporter Suite`) is complete, tested (`70 / 70` passing), and verified across all `117` Baramati villages.

**Awaiting explicit user approval before starting ACIS V6 Phase 5.6 (or next designated phase).** No `HUMAN_APPROVED` promotion, schema migration, V4/V5 edit, or GitHub push will occur without separate explicit authorization.
