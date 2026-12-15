# 01 — Phase 4 Repository & Dependency Audit

**Audit Date:** 2026-12-14  
**Phase Status:** Planning & Architecture Only (Zero Code or Schema Changes Performed)  
**Target Database:** `acis_v6` (`acis_v6_postgis`, `127.0.0.1:5436`)

---

## 1. Mandatory Phase 3 / Stage C Dependency Verification (`PASS`)

All preconditions checked live against `acis_v6` PostgreSQL 16.4 + PostGIS 3.4.3 and `soilpilot_cadastral.sqlite`:

| Dependency Criterion | Verified Status | Observed Value / Evidence |
|---|---|---|
| Stage C completion report | **PRESENT** | `V6_PHASE_3_DATABASE/STAGE_C_EXECUTION/10_STAGE_C_COMPLETION_REPORT.md` |
| Baramati villages reconciled | **PASS** | `117 / 117` (`108` `IMPORTED` + `9` `PARTIAL`, `0` `FAILED`, `0` non-Baramati) |
| Accepted `RAW_BHUNAKSHA` parcels | **PASS** | `51,922` (`237` Stage A/B + `51,685` Stage C) |
| Self-intersection rejections | **PASS** | `9` `Ring Self-intersection` rows logged cleanly in `ingestion_rejections` |
| 7/12 ownership reconciliation | **PASS** | `247,866` linked `parcel_owners` (`0` orphans; `141` held out cleanly alongside `9` invalid parcels) |
| `RAW_BHUNAKSHA` versions | **PASS** | `51,922` (`0` `HUMAN_APPROVED`, `0` invalid/empty in PostGIS) |
| Village transaction & batch manifests | **PASS** | `121` `ingestion_batches` + `acis_v6/data/reports/stage_c_baramati_117_manifest.json` |
| Backup & isolated restore checks | **PASS** | `acis_v6_pre_stage_c_20261214_094818.dump` & `acis_v6_post_stage_c_20261214_095538.dump` (`32.07 MB`) restore-verified |
| Stage A & Stage B preserved | **PASS** | Batches `2b5954e1` (`15`) and `cf97a41c` (`222`) unchanged |
| Original SQLite SHA-256 unchanged | **PASS** | `1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437` |

---

## 2. Installed Python Environment Audit (`acis_v6/backend/.venv`)

Verified `pip list` in Python `3.11.9`:
- **Installed & Ready:** `SQLAlchemy 2.0.59`, `GeoAlchemy2 0.17.1`, `alembic 1.20.1`, `psycopg 3.2.13`, `shapely 2.2.0`, `pyproj 3.7.2`, `pyogrio 0.13.0` (GDAL OGR driver bindings), `fastapi 0.168.0`, `pytest 8.4.2`, `defusedxml`, `tifffile`.
- **Not Yet Installed in `.venv`:** **`geopandas`**, **`networkx`**, **`numpy`**/`scipy` (wait: check if needed: `geopandas` & `networkx` are needed in Phase 4 only after approval, whereas `pyogrio` + `shapely 2.2.0` + `QGIS GDAL 3.13.3` CLI are already present). Do not install until approved Phase 4 stage dependencies are confirmed.

---

## 3. Existing Code & Schema Gap Assessment (`ACIS V6` vs. `V5/V6 Prototypes`)

| Component | Current Location & Capability | Phase 4 Gaps Identified |
|---|---|---|
| **Database Models (`Phase 3`)** | `acis_v6/backend/app/models/` (`21` tables; `planar_vertices`, `planar_edges`, `village_seams`, `validation_results` empty `0` rows) | `planar_vertices`/`planar_edges` lack `graph_run_id`, deterministic edge length/hashes; no `parcel_adjacencies`, `parcel_face_relationships`, `geometry_quality_issues`, `topology_issues`, or `village_seam_segments`. |
| **CRS & Geometry Validators** | `acis_v6/backend/app/validation/{crs_validator,geometry_validator}.py` | Covers ingestion checks (`EPSG:4326 <-> 32643`) only; lacks dynamic UTM zone selection (`32643` vs `32644`), compactness/spike/hole diagnostics, and sliver metrics. |
| **V6 Planar Prototype (Reference Only)** | `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/v6_planar_graph.py` | **Unsafe for raw Phase 4 baseline:** calls `_snap_wms_endpoints_to_sqlite` (moves vertices!), runs `cKDTree(vertex_tol_m=0.25)` vertex clustering, `make_valid` silently, drops `< 40 m²` / `< 150 m²` slivers (`continue`), and mixes WMS raster extraction with SQLite. Must be rebuilt cleanly in `acis_v6/backend/app/gis/` without modifying `RAW_BHUNAKSHA` vertices! |
| **V5 Topology & Seam Prototypes (Reference Only)** | `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/{v5_validation,v5_gat_topology,v5_seam_network}.py` | Reuses good ideas (`STRtree` overlap check, gap interior-ring check, seam mismatch measurement), **but** `build_shared_planar_network` snaps vertices via `cKDTree(r=1.0 m)` and operates on `.json.gz` files instead of PostGIS. Retained strictly as read-only reference. |

---

## 4. Empirical Live `acis_v6` Raw Baseline Findings (Critical for Phase 4 Design)

Read-only SQL profiling across all `51,922` `RAW_BHUNAKSHA` records in `acis_v6` revealed anomalies **already inside raw SQLite vectors** before any alignment:
1. **Multipart & Holes:** `0` multi-polygon parts (`>1` polygon) and `0` interior rings (`with_interior_holes = 0`) in Baramati SQLite (though Phase 4 engines must still handle both cleanly for statewide expansion).
2. **Tiny / Collapsed Raw Polygons (`< 10 m²`):** `4` parcels already exist below `10 m²`: `Ambi_Khurd Gat 801` (`0.0260 m²`, perimeter `63.59 m`, `recorded_area_ha=NULL`), `Bhondvewadi Gat 289` (`5.07 m²` vs `0.39 Ha` recorded), `Chandgudewadi Gat 369` (`8.37 m²`, perimeter `311.06 m` vs `0.80 Ha` recorded), and `Chandgudewadi Gat 370` (`9.48 m²`, perimeter `204.66 m` vs `1.645 Ha` recorded). Plus `48` parcels `10–100 m²` and `872` parcels `100–500 m²`.
3. **Raw Intra-Village Overlaps (`> 0.5 m²`):** Confirmed even inside unaligned SQLite (`Malegaon_Khurd`: `1` pair `1,891.41 m²`; `Jalgaon_KP`: `2` pairs `4,495.09 m²`; `Sayambachiwadi`: `7` pairs `4,718.87 m²`).
4. **Raw Inter-Village Overlaps (`> 10 m²`):** **`9` village pairs total `66.5003 Ha` already in raw SQLite** (6 involving `Sayambachiwadi`, plus `Karhati <-> Jalgaon_Supe` `15.8225 Ha` and `Sayambachiwadi <-> Jalgaon_KP` **`12.9034 Ha`**), proving `Jalgaon_KP <-> Sayambachiwadi` is a pre-existing source overlap, whereas **`Late <-> Malwadi_Late`** has **`0.0000 Ha`** raw overlap (`2,711.87 m` clean shared boundary!) and **`Karanje <-> Waghalwadi`** are separated by a **`130.03 m`** raw gap in SQLite-only space!
