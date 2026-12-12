# 11 — Proposed V6 Architecture (Maharashtra-Scale Cadastral Intelligence)

## 1. System Architecture Diagram

```mermaid
flowchart LR
    subgraph Data["Data Layer (PostgreSQL + PostGIS + Archive)"]
        PG[("PostGIS + postgis_topology\n(Versioned Geometries & Seams)")]
        RAW["Immutable Source Archive\n(Raw BhuNaksha / KMZ / GCPs)"]
        IMG["Multi-Date Imagery Store\n(COG / Tile Cache + Metadata)"]
    end

    subgraph Workers["GIS & GeoAI Processing Layer (Celery / Task Queue)"]
        ING["1. Ingestion & CRS Norm\n(pyproj + WMS Thinning)"]
        TOPO["2. Shared-Arc Planar Graph\n(unary_union + polygonize)"]
        AI["3. Multi-Date GeoAI\n(Persistent Edges + ExG Mask / U-Net)"]
        GCP["4. GCP & Macro Anchors\n(Offline OSM PBF + QGIS Pins)"]
        SOLVE["5. Simultaneous Global Solver\n(Delaunay + Huber + lsqr Seams)"]
        VAL["6. Independent Validator\n(Held-Out Audit & Topology QA)"]
    end

    subgraph Intel["Intelligence & Agent Layer (Optional / Phase 3+)"]
        ORCH["Orchestrator Agent"]
        AGENTS["Audit / Alignment / GeoAI / Topology / Seam / Validation Agents"]
        ORCH <--> AGENTS
    end

    subgraph App["Application Layer"]
        API["FastAPI Backend\n(REST + GeoJSON/MVT + RBAC)"]
        UI["Next.js + MapLibre Dashboard\n(Review, Pinning, Reports)"]
        API <--> UI
    end

    RAW --> ING --> TOPO
    IMG --> AI
    TOPO --> SOLVE
    AI --> SOLVE
    GCP --> SOLVE
    SOLVE --> VAL --> PG
    PG <--> API
    ORCH --> Workers
    UI --> API
```

---

## 2. Layer-by-Layer Technology Evaluation & Release Phasing

### A. Data Layer (**Release 1 Essential**)
- **PostgreSQL + PostGIS (`postgis`, `postgis_topology`):** Schema already drafted in `10_Documentation/postgis_schema_soilpilot.sql` (`REUSE & EXTEND`). Add tables for:
  - `geometry_versions` (`raw_bhunaksha`, `wms_recovered`, `v6_aligned`, `human_approved`) so original survey polygons are **never** overwritten.
  - `ground_control_points` (`orig_geom`, `target_geom`, `source`, `uncertainty_m`, `split_role`: `fit | validate | audit`).
  - `imagery_sources` (provider, acquisition date, resolution, tile bounds).
  - `village_seams` & `validation_runs` (full audit trail).
- **Suitability:** PostGIS `GIST` indexing and `postgis_topology` edges natively enforce shared-boundary integrity across talukas and districts at Maharashtra scale (`> 40,000` villages).

### B. GIS & GeoAI Processing Layer (**Release 1 Essential**)
- **CRS & Vector Stack:** `pyproj 3.7+`, `shapely 2.2+`, `scipy.sparse.linalg.lsqr`, `GDAL/ogr2ogr` (recommended to add in V6 Linux/Docker worker for indexed GeoPackage/COG export).
- **Planar Graph & Simultaneous Seam Solver:** Build shared-arc topology in raw space (`EPSG:32643` / local UTM zone), resolve `Jalgaon_KP <-> Sayambachiwadi`-style duplicate border claims against 7/12 records first, then solve all village vertices + inter-village seam nodes jointly.
- **GeoAI:**
  - *Release 1:* Multi-date edge persistence (Google + ESRI + Sentinel-2/Wayback) + ExG/shadow masking + offline **OSM PBF** (`geofabrik` India extract) for macro-infrastructure anchors (eliminating flaky live Overpass API timeouts!).
  - *Release 2:* GPU-trained **U-Net / DeepLabV3+** (PyTorch) once `>= 10–15` geographically separated villages have verified ground labels.

### C. Application & Infrastructure Layer (**Release 1 Essential for Operations**)
- **FastAPI + Uvicorn:** Serves MVT vector tiles (`ST_AsMVT` directly from PostGIS), GCP pin submission endpoints, validation dashboards, and KML/KMZ/GPKG export jobs.
- **Next.js + MapLibre GL JS:** Replaces static `view_cadastral_map.html`; supports WebGL rendering of 58k+ polygons, side-by-side multi-date satellite comparison, in-browser GCP pinning, and approval queues for `NEEDS_REVIEW` Gats.
- **Background Queue & Auth:** **Celery + Redis** (or Dramatiq) for asynchronous village/taluka jobs, structured JSON logging, automated DB backups, and JWT/OAuth2 RBAC (`viewer`, `gis_analyst`, `qa_approver`, `admin`).

### D. Intelligence Layer (**Future / Release 2 Enhancement**)
- **Multi-Agent Orchestration (Data Audit, Alignment, GeoAI, Topology, Seam, Validation Agents):** Useful for automated anomaly triage (e.g., investigating `7.03 Ha` border overlaps against 7/12 records and routing worst `5–10%` outliers to human reviewers), **but deterministic GIS solvers and PostGIS constraints—not LLMs—must perform all coordinate math.**
