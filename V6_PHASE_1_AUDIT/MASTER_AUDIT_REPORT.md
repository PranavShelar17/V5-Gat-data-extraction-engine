# MASTER AUDIT REPORT — SoilPilot V5 to V6 Phase 1 Audit

**Date:** 2026-12-11  
**Audit Directory:** `V6_PHASE_1_AUDIT/`  
**Scope:** Complete read-only audit of SoilPilot V4/V5 codebase, SQLite database, GeoAI models, GCP availability, topology, cross-village seams, and V6 architecture readiness.

---

## 1. Index of Audit Reports

1. [01_EXECUTIVE_SUMMARY.md](01_EXECUTIVE_SUMMARY.md) — Project condition, main verified findings, critical risks, and V6 recommendation.
2. [02_REPOSITORY_STRUCTURE.md](02_REPOSITORY_STRUCTURE.md) — Complete directory inventory and module-by-module code table (`REUSE` / `MODIFY` / `REPLACE` / `INVESTIGATE`).
3. [03_EXISTING_WORKFLOW.md](03_EXISTING_WORKFLOW.md) — End-to-end 11-stage processing trace, Mermaid diagram, and sequential BFS error propagation analysis.
4. [04_ALIGNMENT_ALGORITHM_AUDIT.md](04_ALIGNMENT_ALGORITHM_AUDIT.md) — Spatial transformation audit and 7 verified code-level defects with exact file paths and line numbers.
5. [05_GEOAI_AND_ML_AUDIT.md](05_GEOAI_AND_ML_AUDIT.md) — Audit of `bund_features.py`, `bund_detector_v4_numpy.npz` (`0.9503` biased vs `0.7266` gold ROC-AUC), and V6 GeoAI roadmap.
6. [06_DATABASE_AND_DATA_AUDIT.md](06_DATABASE_AND_DATA_AUDIT.md) — Read-only SQLite audit (`85,386` fields, `364,113` owners), dataset lineage, and `0-byte` stale DB hazard.
7. [07_GCP_AVAILABILITY_AUDIT.md](07_GCP_AVAILABILITY_AUDIT.md) — Complete 117-village GCP availability matrix and `final_gat_mmkh.kmz` evaluation.
8. [08_GEOMETRY_AND_TOPOLOGY_AUDIT.md](08_GEOMETRY_AND_TOPOLOGY_AUDIT.md) — Analysis of `9,442` overlaps, `17,222` gaps, `9` area-loss villages, and `13` failing seams.
9. [09_PERFORMANCE_AND_QUALITY_REPORT.md](09_PERFORMANCE_AND_QUALITY_REPORT.md) — Timing/bottleneck metrics and `VERIFIED` / `PARTIALLY VERIFIED` / `CONTRADICTED` audit of all 10 reported figures.
10. [10_V5_TO_V6_MIGRATION_MATRIX.md](10_V5_TO_V6_MIGRATION_MATRIX.md) — Formal migration decision matrix across all 12 system components.
11. [11_PROPOSED_V6_ARCHITECTURE.md](11_PROPOSED_V6_ARCHITECTURE.md) — Maharashtra-scale V6 architecture (PostGIS, FastAPI, Next.js + MapLibre, Celery, Multi-Date GeoAI, Global `lsqr` Seams).
12. [12_PHASE_2_READINESS_REPORT.md](12_PHASE_2_READINESS_REPORT.md) — Missing prerequisites, critical design decisions, risks, and Phase 2 action plan.

---

## 2. Consolidated Audit Conclusion

SoilPilot V4/V5 proved end-to-end extraction and KML/KMZ/GPKG delivery for **117 Baramati villages (58,398 polygons)** and preserved 7/12 landholder records cleanly. However, **V5 is not suitable as the production foundation for Maharashtra-scale autonomous alignment** because:

1. **Lack of Ground Control:** `116 / 117` villages lack independent GCPs (`VERIFIED`), and raw BhuNaksha distortion reaches `48.4 m` median / `331.7 m` max on `Malegaon_Khurd` (`VERIFIED`).
2. **Post-Hoc Polygon Warping & Clipping:** Aligning polygons rather than a shared-arc planar graph produced `9,442` internal overlaps, `17,222` gaps, `13 / 477` failing seams (up to `7.03 Ha` overlap), and `-3.03%` to `-7.25%` area losses across 9 villages (`VERIFIED`).
3. **Single-Date Pixel GeoAI & Hardcoded Solver Biases:** `bund_detector_v4_numpy.npz` (`0.7266` gold ROC-AUC) cannot separate crop rows/shadows from legal boundaries, while `alignment_core.py` enforces a hardcoded `(-24, +18)` prior, `0.40` narrow-strip pinch clamp, and weakened junction forces (`VERIFIED`).

**Final Recommendation:** Freeze V5 as the legacy baseline and proceed to **V6 Phase 2** using the topology-first PostGIS architecture, offline OSM + perimeter GCP anchoring, multi-date edge persistence, and simultaneous global seam solver defined in Reports `10`, `11`, and `12`.
