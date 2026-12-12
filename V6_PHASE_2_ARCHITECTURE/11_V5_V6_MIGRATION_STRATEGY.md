# 11 — V5/V6 Migration Strategy & Target Project Folder Structure

## 1. Component Migration Classification (`REUSE` / `MODIFY` / `REPLACE` / `INVESTIGATE`)

| Existing Component | Classification | Migration Plan into V6 |
|---|---|---|
| `alignment_core.py` | **REPLACE** | Retire `stage4a_v4_corridor_tps`, `stage4b_*`, `resolve_locked_overlaps`, `eval_score`; extract only WMS auth/mosaic fetcher into `gis_processing/ingestion/wms_client.py` |
| `bund_features.py` | **REPLACE** | Retire pixel-wise MLP inference; keep `extract_pixel_features` / ExG helpers temporarily inside `geoai/features/` as fallback until multi-date + U-Net replace it |
| `geo_utils.py` | **MODIFY** | Refactor `SatellitePatch`, `deg2tile`, `tile2deg`, `load_kmz_polygons` into `gis_processing/raster/tile_loader.py`; remove hardcoded `AI_ROOT` & `DEFAULT_DB_PATH` |
| `extraction_engine.py` | **MODIFY** | Replace custom `GeodeticTransformer` with `pyproj`; adapt BhuNaksha REST scraper into `gis_processing/ingestion/bhunaksha_ingestor.py` writing to PostGIS |
| `v5_validation.py` | **REUSE / MODIFY** | Migrate `ControlPoint`, `split_control_points`, `validate_ground_alignment`, and `VERIFIED`/`VISUALLY_ALIGNED`/`NEEDS_REVIEW`/`UNRESOLVED` logic into `validation/independent_validator.py`; decouple positional error from topology checks |
| `v6_planar_graph.py` | **MODIFY** | Move to `planar_graph/builder.py`; wire `extract_clean_wms_polygons_v6` directly, replace unowned sliver `continue` with sliver absorption, and add PostGIS persistence |
| `v6_ground_anchors.py` | **MODIFY** | Move to `ground_control/macro_anchors.py`; add offline `.osm.pbf` reader & QGIS/MapLibre GCP loader alongside Chamfer matcher |
| `v6_multidate_edges.py` | **MODIFY** | Move to `evidence/multidate_persistence.py`; add 3–4 date support, acquisition-date tracking, and `ExG` + `NDWI` shadow/water masking |
| `v6_alignment_solver.py` | **MODIFY** | Move to `alignment_engine/vertex_solver.py`; replace global `if bad_faces: V = V0.copy()` reset with per-step edge-barrier line search + post-snap straightening |
| `v6_pipeline_single.py` | **REPLACE** | Refactor orchestration into Celery task pipeline (`backend/workers/village_tasks.py`) driven by PostGIS job state |
| `05_run_all_baramati_117.py` | **REPLACE** | Retire sequential BFS batch runner; replace with regional/global `lsqr` seam solver + Celery parallel tasks |
| `06_package_master_deliverables.py`, `07_export_per_gat_kmls.py` | **MODIFY** | Move export formatting into `reports/exporters.py` reading directly from PostGIS `approved`/`aligned` views + add GPKG R-tree spatial index |
| `08_gpkg_to_all_outputs.py`, `view_cadastral_map.html` | **REPLACE** | Replaced by Next.js + MapLibre web GIS editing & direct PostGIS updates |
| `soilpilot_cadastral.sqlite` (`120.35 MB`) | **MODIFY (Migrate)** | Read-only ETL migration of all `85,386` fields and `364,113` owner rows into PostGIS `RAW_BHUNAKSHA` (`0-byte` duplicate archived/ignored) |

---

## 2. Proposed Modular V6 Repository Structure (Do Not Create Folders in Phase 2)

```text
acis_v6/
├── backend/
│   ├── api/                 # FastAPI routers (auth, villages, parcels, gcps, jobs, tiles, review, exports)
│   ├── core/                # Settings, security/JWT, RBAC, structured logging
│   ├── db/                  # SQLAlchemy/GeoAlchemy2 models, Alembic migrations, PostGIS session pool
│   ├── schemas/             # Pydantic v2 request/response schemas
│   └── workers/             # Celery app & async task definitions
├── gis_processing/
│   ├── ingestion/           # BhuNaksha REST/WMS (thinning), SQLite ETL, KML/KMZ/SHP/GPKG/GeoTIFF loaders
│   ├── crs/                 # pyproj CRS normalization & registration checks
│   ├── planar_graph/        # v6_planar_graph.py -> builder.py, sliver_absorber.py, graph_io.py
│   ├── evidence/            # v6_multidate_edges.py -> multidate_persistence.py, shadow_mask.py, ndvi_ndwi.py
│   ├── ground_control/      # v6_ground_anchors.py -> macro_anchors.py, osm_pbf_loader.py, gcp_splitter.py
│   ├── alignment_engine/    # v6_alignment_solver.py -> transforms.py, vertex_solver.py, distortion_guards.py
│   ├── topology/            # Overlap/gap/self-intersection/area checks (zero destructive clipping)
│   ├── seam_optimization/   # 7/12 border-claim auditor + global sparse lsqr seam solver
│   ├── geoai/               # U-Net/DeepLabV3+ training, eval, ONNX inference, SAM annotation bridge
│   └── validation/          # v5_validation.py -> independent_validator.py, multi-axis scoring
├── ai_orchestration/
│   ├── orchestrator/        # LangGraph workflow state machine & audit logger
│   ├── agents/              # 9 bounded specialist agents (Audit, Ingestion, GCP, Alignment, GeoAI, Topology, Seam, QA, Report)
│   └── tools/               # Strictly typed Pydantic wrappers around gis_processing
├── frontend/                # Next.js (App Router) + MapLibre GL JS + Tailwind + RBAC review UI
├── database/
│   ├── ddl/                 # Extended PostGIS & postgis_topology schemas
│   └── seeds/               # State/District/Taluka/Village reference seeds
├── config/                  # Environment configs, algorithm presets (YAML/JSON)
├── tests/                   # Unit, geometry/topology invariants, Malegaon_Khurd holdout regression, API tests
├── reports/                 # KML/KMZ/indexed-GPKG/CSV/PDF exporters & generated audit outputs
├── docs/                    # Phase 1 & Phase 2 architectural blueprints, runbooks
└── deployment/              # Dockerfiles, docker-compose.yml (PostGIS, Redis, Celery, FastAPI, Next.js)
```

---

## 3. Controlled Data & Lineage Migration Strategy

1. **Snapshot Freeze:** Keep `SoilPilot_Pune_District_Data/` and `V5-Gat-data-extraction-engine` commit `27fae0a` untouched as the immutable V5 baseline.
2. **Read-Only ETL:** Import `03_Processed_GIS/soilpilot_cadastral.sqlite` (`85,386` fields, `364,113` owners) into PostGIS `RAW_BHUNAKSHA` and import V4/V5 `.json.gz` geometries as historical `V5_LEGACY_BASELINE` versions for direct side-by-side QA comparison.
3. **Archive Reference Benchmarks:** Move `final_gat_mmkh.kmz` into canonical `data_archive/benchmarks/` and compute SHA-256 checksums.
