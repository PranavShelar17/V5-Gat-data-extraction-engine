# Phase 4.9 Readiness Report — Full 117-Village Baramati Benchmarking, Persistence & QA Sign-Off

**Date:** 2026-12-14  
**Prerequisites Verified:** Phases 4.1–4.8 complete and verified (`38 / 38` pytest passed in `15.50 s`, schema cleanly migrated to `0002_phase4_planar_topology`, pre-migration backup verified, `persistence.py` & `exporters.py` verified end-to-end against real Baramati villages).

---

## 1. Phase 4.9 Objective & Scope (`12_PHASE_4_IMPLEMENTATION_ROADMAP.md`)

Phase 4.9 completes the **Phase 4 Raw GIS Foundation** milestone by executing an end-to-end, idempotent, non-destructive taluka-wide analytical persistence and benchmark run across all **`117` Baramati villages** and **`307` neighboring seams**, prior to handing off verified baselines to Phase 5 (Ground Control & Constrained Alignment).

### Planned Phase 4.9 Tasks

1. **Mandatory Pre-Batch Safety Backup:**
   - Capture a fresh timestamped `pg_dump -Fc` snapshot of `acis_v6` at revision `0002_phase4_planar_topology` before writing any Phase 4 analytical rows to live `acis_v6`.
2. **Idempotent 117-Village PostGIS Analytical Baseline Batch:**
   - Create an idempotent batch runner persisting all `117` villages (`persist_village_phase4_bundle`) plus all `307` taluka seams (`persist_taluka_seams`) under `RAW_BHUNAKSHA` analytical runs (`planar_graph_runs`).
   - Verify re-run idempotency (`reused_existing = True`), bounded runtime, PostGIS GIST spatial query accuracy, zero duplicate rows, `RAW_BHUNAKSHA == 51,922` unchanged, and `HUMAN_APPROVED == 0`.
3. **Priority Calibration & Conflict Village Review Exports:**
   - Generate and round-trip validate (`validate_exported_outputs`) isolated 10-layer review bundles in `acis_v6/data/outputs/phase4_review/` for key calibration and high-risk conflict villages (e.g., `Pinglewasti`, `Malegaon_Khurd`, `Karhati`, `Jalgaon_KP`, `Sayambachiwadi`, `Late`, `Malwadi_Late`, `Karanje`, `Waghalwadi`, `Naroli`) plus a taluka-wide CSV/JSON QA scoreboard.
4. **Full Acceptance Sign-Off & Phase 5 Handoff Package:**
   - Execute full acceptance checks (`11_TESTING_AND_ACCEPTANCE_FRAMEWORK.md`), complete `pytest -v` regression, confirm zero modifications to legacy V4/V5/V6 alignment code or `soilpilot_cadastral.sqlite`, and publish **`MASTER_PHASE_4_COMPLETION_REPORT.md`** + Phase 5 handoff gates.

---

## 2. Safeguards & Explicit Boundaries Carried Into Phase 4.9

- **Zero Geometric Movement:** No coordinate warping, snapping, overlap clipping, sliver deletion, or automatic self-intersection repair (`snap_precision_m = 0.0`).
- **Zero Approval Promotion:** Analytical records reside solely in Phase 4 graph/quality/topology/seam tables; zero `ParcelGeometryVersion` rows enter `HUMAN_APPROVED`.
- **No Blind Boundary Arbitration:** Conflicting seams (`Sayambachiwadi <-> Jalgaon_KP`, `Karhati <-> Jalgaon_Supe`, etc.) remain `CONFLICT_FLAGGED` with complete parcel/edge/source-hash provenance for GIS QA review.
- **No Unapproved Side Effects:** No GitHub pushes and no modifications to V4/V5/V6 alignment scripts.

---

## 3. Approval Request

Phase 4.8 is complete, verified, and cleanly paused. **Do you explicitly approve proceeding with ACIS V6 Phase 4.9 (`117-Village Baramati Benchmarking, PostGIS Baseline Persistence & Phase 4 Acceptance QA`)?**
