# Phase 5 Readiness Report — From Verified Planar Baseline to Ground Control & Constrained Alignment

**Date:** 2026-12-14  
**Prerequisite Milestone:** **Phase 4 (`4.1–4.9`) Complete & Accepted** (`acis_v6` at Alembic `0002_phase4_planar_topology`, `117 / 117` villages & `51,922` `RAW_BHUNAKSHA` parcels + `307` seams persisted and verified; `41 / 41` pytest passing; `10` priority calibration village bundles validated `240 / 240`).

---

## 1. What Phase 4 Hands Off to Phase 5 (Ready Immediately)

1. **Immutable Source Vault (`RAW_BHUNAKSHA` = `51,922` + `9` Rejections):**
   - Preserved in `parcel_geometry_versions` (`HUMAN_APPROVED = 0`, SQLite `SHA-256` unchanged), preventing any alignment run from corrupting original BhuNaksha coordinates or 7/12 ownership records (`247,866` rows).
2. **Pre-Aligned Shared Planar Graph Topology (`PLANAR_RAW` in PostGIS):**
   - `99,875` canonical vertices (`0.0 m` displacement), `151,460` unique shared/perimeter edges, and `53,270` M:N `parcel_face_relationships` stored in indexed PostGIS tables—allowing Phase 5 to deform **canonical vertices once** (`CANDIDATE_ALIGNED`) instead of warping polygons independently and recreating overlaps.
3. **Complete Pre-Alignment Defect & Seam Conflict Baseline:**
   - Exact inventory of `258` internal overlap pairs (`70.595 Ha`), `1,050` internal enclosed gaps (`1,255.73 Ha`), and `307` seams (`200` flush `499,019.41 m` seams, `13` raw overlap conflicts `66.500343 Ha` led by `Sayambachiwadi`, `32` `25–150 m` infrastructure corridors led by `Karanje <-> Waghalwadi`). Phase 5 acceptance checks can verify **zero newly introduced overlaps/slivers** against this exact raw baseline.
4. **Validated QGIS / Google Earth Visual Review Packages (`10` Priority Villages):**
   - Clean 10-layer `.gpkg`, `.geojson`, `.kml`, `.kmz`, `.json`, and `.csv` review outputs in `acis_v6/data/outputs/phase4_review/` ready for QA inspection and GCP landmark pinning.

---

## 2. Hard Gates Required Before Moving Any Vertex in Phase 5

| Gate | Requirement | Reason / Risk Mitigated |
|---|---|---|
| **Gate 1: Independent Ground Control Points (`ground_control_points > 0`)** | Populate verified survey / permanent road-canal junction GCPs for calibration villages first (`Pinglewasti`, `Malegaon_Khurd`, `Karhati`) with held-out validation splits | `acis_v6.ground_control_points` is currently **`0`**; optimization without hard anchors is mathematically unidentifiable across repetitive agricultural textures. |
| **Gate 2: Seam & Internal Overlap Triage Isolation** | Quarantine the `9` major seam overlap conflicts (`Sayambachiwadi`, `Karhati <-> Jalgaon_Supe`, etc.) and `227` internal duplicate parcels (`Dorlewadi`, `Pandare`, `Undawadi_KP`) | Prevents simultaneous global seam equations (`lsqr`) or elastic mesh warping from averaging irreconcilable duplicate tax digitizations. |
| **Gate 3: Public Corridor & WMS Context Registration** | Register authoritative road/canal corridors (`OSM`/`PMGSY` + verified non-dilated WMS skeleton evidence) into `boundary_evidence` & `imagery_sources` | Prevents internal void closures (`682` `LARGE_UNCOVERED_GAP` corridors) and wide river belts (`32` seams) from collapsing into adjacent private Gats. |
| **Gate 4: Benchmark & Human Approval Discipline** | Score every Phase 5 candidate (`CANDIDATE_ALIGNED` -> `TOPOLOGY_CORRECTED` -> `SEAM_RECONCILED`) strictly against held-out GCPs before updating `HUMAN_APPROVED` | Never treat zero overlaps or low neural loss alone as proof of ground accuracy. |

---

## 3. Approval Request

All Phase 4 deliverables (`4.1` through `4.9`) are complete, verified, and cleanly paused. **Do you approve proceeding to Phase 5 (GCP Ingestion, Imagery/Corridor Registration & Constrained Vertex-Graph Alignment Planning), or would you like to review specific calibration outputs first?**
