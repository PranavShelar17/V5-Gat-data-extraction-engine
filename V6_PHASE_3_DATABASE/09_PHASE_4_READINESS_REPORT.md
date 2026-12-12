# 09 — Phase 4 Readiness Report (Database-to-GIS Processing Handoff)

**Date:** 2026-12-12  
**Status:** Phase 3 database & ingestion foundation complete through **Stage A**; awaiting approval for **Stage B (single representative village)** before taluka import or Phase 4 planar-graph persistence.

---

## 1. Readiness Matrix by Future V6 Integration Target

| Future Layer | Phase 3 Dependency Available | Status | Next Prerequisite |
|---|---|---|---|
| **V6 Planar Graph (`Phase 4`)** | `planar_vertices`, `planar_edges`, `parcel_geometry_versions (PLANAR_RAW)` live in PostGIS | **Ready in DB** | Stage B village import + wiring `extract_clean_wms_polygons_v6` |
| **Ground Anchors & GCPs (`Phase 5/10`)** | `ground_control_points` (`FIT`/`VALIDATE`/`AUDIT`, `HARD`/`SOFT`) | **Ready in DB** | Offline Maharashtra `.osm.pbf` extract + QGIS/RTK pin import |
| **Multi-Date Boundary Evidence (`Phase 6`)** | `imagery_sources`, `boundary_evidence` | **Ready in DB** | Raster tile/scene ingestion metadata |
| **Topology & Seam Engine (`Phase 7/8`)** | `village_seams` (`village_a_id < village_b_id`), `parcel_geometry_versions` (`TOPOLOGY_CORRECTED`, `SEAM_RECONCILED`) | **Ready in DB** | Stage C full 117-village Baramati import |
| **Quality, Review & FastAPI (`Phase 9–11`)** | `validation_results`, `human_reviews`, `users`, `audit_logs`, `/health/db` | **Ready in DB** | Full FastAPI endpoints, Celery/Redis setup & Next.js/MapLibre UI |

---

## 2. Entry Gate Before Stage B / Phase 4

1. **User Decision Needed (Stage B):** Approve importing one complete representative village into `acis_v6` — recommended: **`Malegaon_Khurd` (`माळेगांव खुर्द`, `272500130317870000`, `222` fields, `1,640` owners)** or **`Pinglewasti` (`पिंगळेवस्ती`, `272500130317970000`, `77` fields, `369` owners)**.
2. **Stage C Planning (Future, Requires Explicit Approval After Stage B):**
   - Baramati SQLite volume: `117` villages, `51,931` fields, est. `< 350 MB` inside `acis_v6_pgdata` (well within `306.93 GB` free disk and `17.1 GB` free RAM), preceded by a mandatory pre-import `pg_dump` backup.
