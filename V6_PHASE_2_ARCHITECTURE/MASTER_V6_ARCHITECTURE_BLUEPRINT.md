# MASTER V6 ARCHITECTURE BLUEPRINT
## SoilPilot V6 — Autonomous Cadastral Intelligence System (ACIS)

**Phase:** Phase 2 — Complete System Architecture, Database Design & Technical Blueprint  
**Directory:** `V6_PHASE_2_ARCHITECTURE/`  
**Status:** Architecture & Documentation Complete (Zero Source Files or Datasets Modified)

---

## 1. Blueprint Document Index

1. [01_V6_SYSTEM_VISION_AND_REQUIREMENTS.md](01_V6_SYSTEM_VISION_AND_REQUIREMENTS.md) — Maharashtra vision, Pilot MVP vs. Production vs. State scale, user roles, FR/NFRs.
2. [02_CURRENT_V6_IMPLEMENTATION_REVIEW.md](02_CURRENT_V6_IMPLEMENTATION_REVIEW.md) — Verification of GitHub commit `27fae0a`, inspection of the 5 `v6_*.py` modules, reconstruction of `task-477`–`task-508`, and critical `Pinglewasti` assessment.
3. [03_COMPLETE_V6_SYSTEM_ARCHITECTURE.md](03_COMPLETE_V6_SYSTEM_ARCHITECTURE.md) — 11-layer system architecture, data count reconciliation (`85,386` SQLite fields vs. `364,113` owners vs. `58,398` Baramati polygons), and 20-step workflow Mermaid diagram.
4. [04_V6_DATABASE_DESIGN.md](04_V6_DATABASE_DESIGN.md) — Logical PostgreSQL + PostGIS schema (18 entities, ER diagram, geometry versioning, `GIST` indexing, district partitioning).
5. [05_V6_ALIGNMENT_ENGINE_ARCHITECTURE.md](05_V6_ALIGNMENT_ENGINE_ARCHITECTURE.md) — Adaptive transformation selection, fixing `v6_alignment_solver.py`'s `0 m` snap rollback, distortion/foldover gates.
6. [06_GEOAI_AND_BOUNDARY_EVIDENCE_ARCHITECTURE.md](06_GEOAI_AND_BOUNDARY_EVIDENCE_ARCHITECTURE.md) — Multi-source evidence, multi-date persistence + `ExG`/shadow masking, U-Net/DeepLabV3+ lifecycle, SAM QA role.
7. [07_TOPOLOGY_AND_SEAM_ENGINE_DESIGN.md](07_TOPOLOGY_AND_SEAM_ENGINE_DESIGN.md) — Shared-arc planar graph, micro-sliver absorption, 7/12 border-claim audit, simultaneous global `lsqr` seam optimization.
8. [08_AI_AGENT_AND_AUTOMATION_ARCHITECTURE.md](08_AI_AGENT_AND_AUTOMATION_ARCHITECTURE.md) — Bounded LangGraph orchestration, 9 specialist agents, strict PII protection, human approval gates.
9. [09_BACKEND_API_AND_FRONTEND_ARCHITECTURE.md](09_BACKEND_API_AND_FRONTEND_ARCHITECTURE.md) — FastAPI REST + PostGIS `ST_AsMVT` tiles, Next.js + MapLibre GL JS dual-role dashboard.
10. [10_DATA_INGESTION_AND_GCP_STRATEGY.md](10_DATA_INGESTION_AND_GCP_STRATEGY.md) — 5-tier source authority hierarchy, offline OSM PBF + adaptive GCP collection, `FIT`/`VALIDATE`/`AUDIT` split isolation.
11. [11_V5_V6_MIGRATION_STRATEGY.md](11_V5_V6_MIGRATION_STRATEGY.md) — Component migration decisions, modular `acis_v6/` folder structure, controlled V5→V6 ETL strategy.
12. [12_V6_QUALITY_AND_ACCEPTANCE_FRAMEWORK.md](12_V6_QUALITY_AND_ACCEPTANCE_FRAMEWORK.md) — 8-axis quality separation, strict `VERIFIED`/`VISUALLY_ALIGNED`/`NEEDS_REVIEW`/`UNRESOLVED` rules, smart triage.
13. [13_V6_IMPLEMENTATION_ROADMAP.md](13_V6_IMPLEMENTATION_ROADMAP.md) — Phases 1–13 roadmap, critical-path dependencies, acceptance gates.
14. [14_INFRASTRUCTURE_SECURITY_AND_SCALABILITY.md](14_INFRASTRUCTURE_SECURITY_AND_SCALABILITY.md) — Compute/storage tiers, imagery licensing, RBAC, PII governance, audit/backup strategy.
15. [15_PHASE_3_READINESS_REPORT.md](15_PHASE_3_READINESS_REPORT.md) — Completed decisions, open decisions, Phase 3 entry criteria.

---

## 2. Executive Synthesis

- **Verified Starting Baseline:** Commit `27fae0a` (`9` files, `2,027` insertions) proved that a raw-space `SharedPlanarGraph` (`v6_planar_graph.py`) eliminates internal overlaps (`0` on `Pinglewasti`) without destructive clipping, and multi-date Google+ESRI edge persistence (`v6_multidate_edges.py`) detects persistent edges with `ExG` shadow masking. However, `Pinglewasti` has **0 independent GCPs**, `macro_road_lines = 0`, `interior_gaps = 87`, and `huber_elastic_vertex_snap` rolled back fine snapping to `0.0 m` (`reverted_overlap_faces = 11`).
- **Core V6 Design Mandate:**
  1. Never treat zero overlaps or visual alignment as positional accuracy (`VERIFIED` requires held-out `AUDIT` ground checkpoints).
  2. Never overwrite `RAW_BHUNAKSHA` geometries or use `resolve_locked_overlaps` clipping.
  3. Solve topology **before** alignment via `SharedPlanarGraph` + sliver absorption, anchor villages with offline OSM PBF + stratified perimeter/interior GCPs, and solve cross-village seams **simultaneously** via sparse least squares (`lsqr`).
  4. Keep LLM agents strictly bounded to workflow orchestration, anomaly triage, and reporting—all geometric coordinates flow exclusively through deterministic GIS/PostGIS pipelines and `qa_approver` sign-off.
