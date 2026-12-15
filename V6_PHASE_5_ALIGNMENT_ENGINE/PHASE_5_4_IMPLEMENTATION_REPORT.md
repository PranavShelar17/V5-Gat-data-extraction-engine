# Phase 5.4 Implementation Report — Diffeomorphic Constrained Shared-Vertex Alignment Solver Engine (Candidate Stage)

**Date:** 2026-12-15  
**Stage Status:** Complete across all **117 / 117** Baramati villages (`51,922` active `SQLITE_GAT` parcels) — **stopped cleanly at the Phase 5.4 gate awaiting separate approval for Phase 5.5**  
**Solver / Validator Versions:** `v6_phase5_diffeomorphic_solver_1.0` / `v6_phase5_candidate_val_1.0`  
**Alembic Schema Revision:** `0002_phase4_planar_topology` (**zero** database migrations or schema modifications)  
**Full Regression Result:** **`63 passed in 18.19s`** (`0` failed, `0` skipped)

---

## 1. Pre-Execution Backup & Data Protection Verification

Before writing any `CANDIDATE_ALIGNED` or `ValidationResult` records, a full PostgreSQL custom-format dump was captured and verified:

- **Backup Path:** `acis_v6/database/backups/acis_v6_pre_phase5_4_20261215.dump`
- **File Size:** `189,522,618` bytes
- **SHA-256:** `E48A8C0DBFA35693E803EEF41E6809B70BAA2E32A0773C9BB9087075FE479771`
- **TOC Verification (`pg_restore --list`):** Exit code `0`, `328` TOC lines verified

### Live Database Protection & Isolation State (`acis_v6`, Post-Phase 5.4)

| Entity / Check Target | Stage / Authority / Scope | Count / Hash | Protection & Lineage Verification |
|---|---|---:|---|
| `alembic_version` | Schema Revision | `0002_phase4_planar_topology` | Unchanged (zero DDL changes) |
| `parcel_geometry_versions` | `RAW_BHUNAKSHA` (`AUTHORITATIVE_VECTOR`) | **`51,922`** | `51,922` valid, `51,922` `is_current=TRUE` (0 updates/deletes) |
| `parcel_geometry_versions` | `WMS_RECOVERED` (`RASTER_RECOVERED`) | **`5,878`** | `5,878` valid, `5,878` `is_current=TRUE` (untouched) |
| `parcel_geometry_versions` | **`CANDIDATE_ALIGNED`** (`AI_ALIGNED`) | **`51,922`** | **`51,922` valid, `0` `is_current=TRUE`**, `review_status='PENDING'` |
| `parcel_geometry_versions` | `HUMAN_APPROVED` | **`0`** | Zero auto-promotion to approved legal state |
| `planar_graph_runs` | Phase 4 `RAW_BHUNAKSHA` Baseline | **`118`** | Unchanged (`117` villages + `1` taluka seams run) |
| `validation_results` | `117` Village Records | **`117`** | `VISUALLY_ALIGNED=114`, `NEEDS_REVIEW=3`, **`VERIFIED=0`** (`indep_check_count=0`, survey errors `NULL`) |
| `ground_control_points` | `BENCHMARK_KMZ` (`SOFT`) / RTK (`0`) | **`139` / `0`** | Strict `FIT:86 / VALIDATE:28 / AUDIT:25` untouched |
| `soilpilot_cadastral.sqlite` | SHA-256 Read-Only Source | `1bd15dccf1...75ddb437` | `sqlite_unchanged = true` |
| `malegaon_khurd_benchmark.kmz` | SHA-256 Immutable Archive | `9dca782ef1...294e0b60` | `mmkh_archive_unchanged = true` |

---

## 2. Implemented Architecture & Core Modules

1. **[vertex_solver.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/vertex_solver.py)** (`v6_phase5_diffeomorphic_solver_1.0`):
   - **Unified Shared-Vertex Mesh Extraction (`extract_shared_planar_mesh`):** Losslessly indexes all faces, holes, and edges from Phase 4.4 `VillagePlanarGraph` into canonical metric `(N_v, 2)` coordinates `(V0, key_to_vid)`, annotating Phase 4.5 adjacency tangents, Phase 4.6 `ELONGATED_CORRIDOR_PARCEL` + `LEGITIMATE_CORRIDOR_SEPARATION` opposite-wall pairs (`cp_va, cp_vb, cp_d0`), and Phase 4.7 `CONFLICT_FLAGGED` village perimeter quarantines.
   - **Adaptive Macro Stage (`_fit_and_select_gcp_macro_transform` / `_solve_coarse_evidence_shift`):**
     - When `len(fit_gcps) >= 3`: fits `TRANSLATION`, `SIMILARITY`, `AFFINE`, and C0-continuous TPS-blended Jacobian-guarded `DELAUNAY_PIECEWISE_AFFINE` strictly on `FIT` points, selecting the winner strictly on `VALIDATE` points with **zero `AUDIT` leakage**.
     - When `len(fit_gcps) == 0`: runs a fast vectorized 4-orientation-bin evidence chamfer search centered strictly at `(0.0, 0.0)` (**zero hardcoded Baramati bias**), gated by peak SNR (`coarse_snr_min = 1.65`) and minimum evidence count (`8`), freezing to `UNRESOLVED` if reliable evidence is unavailable.
   - **Diffeomorphic Barrier-Guarded Huber Solver (`_run_diffeomorphic_huber_snap`):** Runs 3-scale oriented `cKDTree` tangential evidence projection (`ROAD/WMS_ROAD/WMS_CANAL > CROSS_PROVIDER_BUND > GOOGLE_SINGLE_EPOCH_BUND`), junction attraction boosting (`1.35x`), seam conflict damping (`0.25x`), length-normalized Huber smoothness (`delta = 6.0 m`), vectorized per-face area conservation (`area_preserve_gain`), decoupled anti-pinch corridor tension (`±35%` differential width bound without impeding rigid corridor translation), CFL edge-length step limiting, and **localized cluster step-bisection (`_apply_barrier_bisection`)** preventing both foldovers and the V6 prototype `0.0 m` rollback collapse.
   - **Post-Convergence Edge Straightening (`_post_convergence_straightening`):** Collinear simplification (`<= 1.25 m`) applied strictly to degree-2 interior shared vertices after convergence while protecting junctions, corridors, conflict perimeters, and GCP-anchored nodes.
   - **Non-Overwriting Idempotent Persistence (`persist_candidate_village_alignment`):** Registers `AlgorithmConfig`, writes `ProcessingJob`, inserts `CANDIDATE_ALIGNED` rows (`stage='CANDIDATE_ALIGNED'`, `source_authority='AI_ALIGNED'`, `is_current=FALSE`), monotonic `version_no` (`1` initially, `max + 1` for modified solver configs), exact Pass-2 hash idempotency, and honest `ValidationResult` + `AuditLog` lineage.
2. **[candidate_validation.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/candidate_validation.py)** (`v6_phase5_candidate_val_1.0`):
   - **Point-Wise Local WMS Corridor Width Filter (`filter_wms_evidence_by_local_width`):** Evaluates cross-sectional perpendicular ray width along WMS centerlines against non-dilated `WMS_RECOVERED` polygons (`<= 32.0 m`, `cal_conf >= 0.55`), cleanly rejecting `18,734` wide riverbed/public void segments while retaining narrow road/canal spurs; also excludes `5,912` uncertain/vegetated WMS lines and `4,349` canopy/disagreement optical edges (`weight = 0.0`).
   - **Mesh Diffeomorphism & 10-Dimension Validator (`evaluate_mesh_diffeomorphism`, `validate_candidate_village_alignment`):** Verifies closed/origin-centered face signed areas, non-crossing planar edges via `STRtree`, C-level point-to-evidence distances, raw-vs-candidate Phase 4.4/4.5/4.6 topology deltas, and strict epistemic `AUDIT` holdout separation.
3. **[run_phase5_4_candidate_alignment.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/scripts/run_phase5_4_candidate_alignment.py)** & **[test_phase5_4_candidate_alignment.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_4_candidate_alignment.py)**: Parallel 117-village runner writing [phase5_4_candidate_alignment_summary.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction as per taluk/acis_v6/data/reports/phase5_4_candidate_alignment_summary.json) + `7` end-to-end tests (`6` synthetic/DB + `1` live 117-village check).

---

## 3. Automated Testing & Idempotency Results

- **Full Pytest Suite (`pytest -v acis_v6\backend\tests`):** **`63 passed in 18.19s`** (`0` failed, `0` skipped), covering all Phase 3, 4.1–4.9, 5.1–5.3 tests plus all `7` Phase 5.4 suites (`shared-vertex zero-gap`, `overlap/foldover cluster bisection without 0.0 m collapse`, `disconnected corridor & seam quarantine`, `WMS wide-void & low-cal rejection`, `uncertain freeze & visual vs survey epistemic guard`, `reproducibility + monotonic non-overwrite persistence`, and `live 117-village verification`).
- **Live DB Pass-2 Idempotency Check (`Pinglewasti`, `77` parcels):** `reused_existing_run = True`, `candidates_inserted = 0`, `candidates_reused = 77`, `candidate_version_no = 1`, `runtime_sec = 0.004`.