# MASTER PHASE 4 ARCHITECTURE REPORT
## ACIS V6 — Raw GIS Foundation, Shared Planar Graph & Topology Engine

**Audit & Architecture Date:** 2026-12-14  
**Scope:** Planning & Architecture Only (**Zero Source Files, Database Schemas, or Geometries Modified**)  
**Database Verified:** `acis_v6` (`127.0.0.1:5436`, `117` Baramati villages, `51,922` `RAW_BHUNAKSHA` parcels, `247,866` owners, `9` rejections)

---

## 1. Document Index (`V6_PHASE_4_GIS_FOUNDATION/`)

1. [01_PHASE_4_REPOSITORY_AUDIT.md](01_PHASE_4_REPOSITORY_AUDIT.md) — Stage C green verification, `.venv` inventory, gap audit vs. V5/V6 prototypes, live PostGIS baseline discoveries.
2. [02_RAW_GEOMETRY_ENGINE_DESIGN.md](02_RAW_GEOMETRY_ENGINE_DESIGN.md) — Module 1: immutable `RAW_BHUNAKSHA` fetching, lineage hash verification, dynamic UTM (`32643` / `32644`).
3. [03_GEOMETRY_QUALITY_ENGINE_DESIGN.md](03_GEOMETRY_QUALITY_ENGINE_DESIGN.md) — Module 2: 13 quality checks including 7/12 area discrepancy & spike checks (non-destructive).
4. [04_SHARED_PLANAR_GRAPH_DESIGN.md](04_SHARED_PLANAR_GRAPH_DESIGN.md) — Module 3: zero-move exact noding (`unary_union` + `polygonize`), vertices/edges/faces, dangles & crossings.
5. [05_PARCEL_ADJACENCY_ENGINE_DESIGN.md](05_PARCEL_ADJACENCY_ENGINE_DESIGN.md) — Module 4: topological edge-incidence neighbors, border-parcel & isolated-parcel queries.
6. [06_GAP_OVERLAP_AND_SLIVER_DETECTION.md](06_GAP_OVERLAP_AND_SLIVER_DETECTION.md) — Modules 5 & 6: gap/overlap extraction & multi-metric configurable sliver classification (`no clipping/deletion`).
7. [07_VILLAGE_SEAM_ANALYSIS_DESIGN.md](07_VILLAGE_SEAM_ANALYSIS_DESIGN.md) — Module 7: `117`-village raw seam audit vs V5 (`Jalgaon_KP`, `Karhati`, `Late`, `Karanje`) with evidence layers.
8. [08_POSTGIS_SCHEMA_AND_MIGRATION_PLAN.md](08_POSTGIS_SCHEMA_AND_MIGRATION_PLAN.md) — Module 9: assessment of existing tables + 6 deferred Phase 4 tables & reversible Alembic plan.
9. [09_GIS_VISUALIZATION_AND_OUTPUT_PLAN.md](09_GIS_VISUALIZATION_AND_OUTPUT_PLAN.md) — Module 8: indexed GPKG, GeoJSON, KMZ, JSON, CSV exports across all 10 layers.
10. [10_PERFORMANCE_AND_SCALABILITY_PLAN.md](10_PERFORMANCE_AND_SCALABILITY_PLAN.md) — Module 10: village-streaming architecture, `STRtree`, calibration benchmarks (`Pinglewasti`, `Malegaon_Khurd`, `Karhati`).
11. [11_TESTING_AND_ACCEPTANCE_FRAMEWORK.md](11_TESTING_AND_ACCEPTANCE_FRAMEWORK.md) — Module 11: 6 synthetic fixtures, 16 test capabilities, determinism & rollback checks.
12. [12_PHASE_4_IMPLEMENTATION_ROADMAP.md](12_PHASE_4_IMPLEMENTATION_ROADMAP.md) — Staged rollout (`4.1`–`4.9`) with per-stage approval gates.
13. [13_PHASE_5_READINESS_REPORT.md](13_PHASE_5_READINESS_REPORT.md) — Handoff requirements enabling safe Phase 5 alignment.

---

## 2. Critical Architectural Takeaways Anchored in Observed Data

- **Never reuse `v6_planar_graph.py`'s `0.25 m` clustering or `< 40 m²` sliver deletion on raw vectors:** Real `RAW_BHUNAKSHA` already contains `4` `< 10 m²` polygons (`Ambi_Khurd 801 = 0.026 m²`, `Chandgudewadi 369/370` collapsed from `0.80/1.65 Ha` 7/12 area!) and intra-village overlaps (`Malegaon_Khurd = 1,891.41 m²`). Phase 4 measures and flags them without mutating coordinates.
- **Historical Seams Separated Clearly:** Live PostGIS queries prove **`9` raw SQLite inter-village overlaps (`66.50 Ha`)** pre-existed alignment (`Jalgaon_KP <-> Sayambachiwadi = 12.9034 Ha`, `Karhati <-> Jalgaon_Supe = 15.8225 Ha`), whereas **`Late <-> Malwadi_Late`** was `0.0000 Ha` in raw SQLite (`-7.249%` loss caused purely by V4/V5 alignment/clipping) and **`Karanje <-> Waghalwadi`** has a `130.03 m` raw SQLite gap.

---

## 3. Approval Gate

> **Phase 4 architecture and implementation plan are ready. Do you approve Phase 4.1 implementation?**
