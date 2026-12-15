# 01 — Phase 5 Asset, Schema & Environment Audit

**Date:** 2026-12-14  
**Phase Status:** Planning / Read-Only Inspection Complete (Zero code, database, or geometry modifications performed).

---

## 1. Existing Repository Assets Verified for Phase 5

| Asset Category | Verified Path / Source | Observed Scale & Facts | Readiness for ACIS V6 Phase 5 |
|---|---|---|---|
| **PostGIS Phase 4 Baseline** | `acis_v6` (`127.0.0.1:5436`, Alembic `0002_phase4_planar_topology`) | `117` villages, `51,922` `RAW_BHUNAKSHA`, `99,875` canonical `PLANAR_RAW` vertices (`0.0 m` shift), `151,460` edges, `53,270` M:N faces, `307` seams | **Ready** — direct input graph for vertex-only alignment |
| **Phase 5 Empty Schema Tables** | `ground_control_points`, `imagery_sources`, `boundary_evidence`, `validation_results`, `algorithm_configs` | Schema & GIST indexes already deployed and verified (`0` rows each; strict `CHECK` constraints active) | **Ready** — zero migration needed for Phase 5.1 |
| **Cached Satellite Tiles** | `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/data_cache/tiles/` & `tiles_esri/` | Google Satellite: **`143,101`** tiles (`74,208` z18 + `68,893` z19); ESRI World Imagery: **`2,665`** tiles (`1,435` z18 + `1,230` z19) | **Ready** — large offline Web Mercator imagery cache available |
| **Cached Road & WMS Tiles** | `data_cache/tiles_roads/` & `data_cache/wms/` | ESRI World Transportation (`z17`): **`176`** RGBA tiles; BhuNaksha WMS raster cache: **`467`** tiles | **Partial** — cached tiles ready; requires registration & thinning |
| **Malegaon_Khurd Visual Reference** | `C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\.user_uploaded\media_1795669823894_9ab0de4c.kmz` (`66,055` B) | User Google Earth KMZ benchmark (`225` named / `17` unnamed polygons, `215` unique valid after deduplicating Gats `132`/`138`, `Gat 62` `248.39 m` outlier) | **Must Archive Safely Inside `acis_v6/data/`** (currently outside repo root!) and tag `BENCHMARK_KMZ` (`no RTK`) |
| **Legacy GeoAI Artifacts** | `05_AI_Ground_Alignment/models/` & `data_cache/mmkh_spatial_splits.npz` (`14.16 MB`) | `bund_detector_v4_numpy.npz` (`33,378` B), `mmkh_gold_test_roc_auc = 0.7266, pr_auc = 0.5701` across `7,424×8,704 px` z18 mosaic (`0.5674 m/px`) | **Reference Only** — pixel MLP lacks multi-date spatial context |
| **V6 Prototype Modules** | `05_AI_Ground_Alignment/v6_*.py` (`5` modules, commit `27fae0a`) | Single-village prototype (`Pinglewasti`: `coarse_shift=[35.0, 45.0]`, `mean_snap_m=0.0`, `reverted_overlap_faces=11`) | **Design Input** — algorithms to be hardened cleanly inside `acis_v6/backend/app/alignment/` |

---

## 2. Critical Environment & External Source Gaps Discovered (`CONFIRMED`)

1. **Overpass API Permanently Banned (`data_cache/osm/`):**
   - Both cached JSON files (`osm_Malegaon_Khurd_33e72dd745f2.json`, `osm_Pinglewasti_2fbff1d1c3fb.json`) contain: *"Your queries are permanently banned from overpass-api.de."*
   - Zero `.osm.pbf`, `.osm`, or `.shp` road/canal centerline files currently exist in the workspace.
   - **Impact:** Live Overpass HTTP calls cannot be used in V6. Road/canal infrastructure anchors in Phase 5 must rely on offline `.osm.pbf` / Geofabrik extracts, user-imported PMGSY/WRD shapefiles/GPKGs, or local ESRI World Transportation (`tiles_roads`) extraction.
2. **External Storage Location of `final_gat_mmkh.kmz`:**
   - Referenced in scripts via `.gemini/.../media_1795669823894_9ab0de4c.kmz` outside the repository. Phase 5.1 should copy a read-only checksummed canonical copy into `acis_v6/data/reference/` with full provenance metadata (`MANUAL_BENCHMARK`).
3. **`acis_v6/backend/.venv` Missing Scientific/Imaging Packages:**
   - Installed: `numpy`, `pyproj`, `shapely`, `pyogrio`, `SQLAlchemy`, `GeoAlchemy2`, `psycopg`, `fastapi`, `tifffile`, `pytest`.
   - Missing (present only in legacy `05_AI_Ground_Alignment/.venv`): `scipy`, `opencv-python-headless` (`cv2`), `Pillow`, `scikit-image`, `requests`. PyTorch (`torch`) / `osmium` / `pyrosm` are absent from both environments.
4. **Fine Vertex Snap Collapse in V6 Prototype (`v6_alignment_solver.py:441`):**
   - Unconstrained Huber iterations followed by post-hoc overlap rollback (`if bad_faces: V = V0.copy()`) dropped fine snapping to `0.0 m` on `Pinglewasti`. Phase 5 requires per-step diffeomorphic edge-barrier constraints.
