# 03 — Complete V6 System Architecture (ACIS)

## 1. End-to-End 11-Layer Architecture Diagram

```mermaid
flowchart TB
    subgraph L1["Layer 1: Data Ingestion & Source Management"]
        SRC["BhuNaksha REST/WMS | SQLite | KML/KMZ/SHP/GPKG | OSM PBF | RTK/GCPs | Satellite"]
        ING["Format Normalizer, CRS Validator & Provenance Registry"]
        SRC --> ING
    end

    subgraph L2["Layer 2: PostgreSQL + PostGIS Spatial Store"]
        PG[("PostGIS + postgis_topology\n(Immutable Raw, Versioned Working, Approved, GCPs, Audit)")]
        OBJ["Object / Raster Tile Store (COGs + Multi-Date Cache)"]
    end

    subgraph L3_7["Layers 3-7: Deterministic GIS & GeoAI Processing Core"]
        L4["L4: Multi-Source Boundary Evidence\n(Multi-Date Persistence, NDVI/NDWI, Slope, ExG/Shadow)"]
        L5["L5: GeoAI Engine\n(Pilot: Persistence+ExG | Prod: U-Net/DeepLabV3+ + SAM QA)"]
        L6["L6: Planar Graph & Topology\n(Raw Thinning, unary_union, polygonize, Sliver Absorption)"]
        L3["L3: Georeferencing & Alignment\n(Macro Anchors, Delaunay/Affine/TPS, Huber Vertex Solver)"]
        L7["L7: Cross-Village Seam Engine\n(7/12 Border Dedup + Global Sparse lsqr Seam Solver)"]
        L4 --> L5 --> L3
        L6 --> L3 --> L7
    end

    subgraph L8["Layer 8: AI Orchestration (Bounded Agents)"]
        ORCH["LangGraph / Deterministic Orchestrator\n(Audit, Ingestion, GCP, Alignment, GeoAI, Topology, Seam, QA Agents)"]
    end

    subgraph L9_10["Layers 9-10: Application & GIS Dashboard"]
        API["L9: FastAPI REST + MVT Vector Tiles + RBAC Auth"]
        UI["L10: Next.js + MapLibre GL JS Review & Pinning Dashboard"]
        API <--> UI
    end

    subgraph L11["Layer 11: Infrastructure & Workers"]
        Q["Celery + Redis Task Queue | Monitoring | Backups | Docker"]
    end

    ING --> PG
    ING --> OBJ
    PG <--> L3_7
    OBJ <--> L4
    ORCH -->|Validated Tool Calls Only| L3_7
    ORCH <-->|Review Queue| API
    PG <--> API
    Q --- L3_7
```

---

## 2. Responsibility of Each Architecture Layer

| Layer | Core Responsibility | Pilot MVP (Baramati 117) | Production & Maharashtra Scale |
|---|---|---|---|
| **1. Data Ingestion** | Validates formats, CRS (`EPSG:32643`/`4326`), hashes, and source authority before DB write | SQLite, KML/KMZ, BhuNaksha WMS (thinning), OSM PBF, CSV/KML GCPs | Multi-taluka BhuNaksha connectors, GeoTIFF/RTK, automated district batch ingest |
| **2. Geospatial DB** | Authoritative versioned storage (`raw`, `aligned`, `approved`), GCPs, seams, logs | PostgreSQL 16 + PostGIS 3.4 + `postgis_topology` | Partitioned by `district_code`, read replicas, automated WAL archiving |
| **3. Alignment Engine** | Adaptive vertex-graph alignment (`Translation`, `Similarity`, `Affine`, `Delaunay`, `Huber` snap) | Built on upgraded `v6_alignment_solver.py` without `0m` fine-snap collapse | Regional multi-village elastic calibration + confidence-weighted optimization |
| **4. Boundary Evidence** | Extracts multi-cue physical evidence with per-source confidence & conflict rules | Google + ESRI multi-date edges, ExG/shadow mask, road/water corridors | Sentinel-2 NDVI/NDWI time-series + DEM/slope + PMGSY/WRD canal vectors |
| **5. GeoAI Engine** | Learns permanent bund/road/canal probability fields (`p_bund`, `p_road`, `p_canal`, `p_conf`) | Multi-date persistence + calibrated V4/baseline scores | PyTorch GPU U-Net / DeepLabV3+ trained on `>=15` verified villages; SAM for QA annotation |
| **6. Planar & Topology** | Maintains shared vertices/edges/faces; zero destructive clipping | Upgraded `v6_planar_graph.py` with sliver absorption (`0` overlaps & `0` gaps) | Native `postgis_topology` edge/face persistence across districts |
| **7. Seam Engine** | Eliminates sequential BFS drift; deduplicates border claims & reconciles jointly | Baramati 117-village adjacency graph + `scipy.sparse.linalg.lsqr` | District-by-district overlapping block `lsqr` reconciliation across Maharashtra |
| **8. AI Orchestration** | Classifies anomalies, selects validated tools, routes `NEEDS_REVIEW` cases, explains audits | Rule-based Python workflow + optional LLM report/triage assistant | LangGraph multi-agent coordinator with strict human-approval gates |
| **9. Backend & API** | Auth, RBAC, MVT tile serving, GCP endpoints, job triggers, KML/GPKG exports | FastAPI + Pydantic v2 + SQLAlchemy/GeoAlchemy2 | Horizontal API pods behind Nginx/Traefik + rate limiting |
| **10. Frontend & GIS UI** | MapLibre comparison (Original vs. Aligned), GCP pinning, overlap/seam review, exports | Next.js + MapLibre GL JS (replacing `view_cadastral_map.html`) | Full multi-district ops center + admin analytics + mobile field-GCP sync |
| **11. Infrastructure** | Async workers, caching, observability, backups | Docker Compose (PostGIS, Redis, Celery worker, FastAPI, Next.js) | Kubernetes/VM autoscaling workers, Prometheus/Grafana, S3/MinIO COG store |

---

## 3. Data Count Reconciliation (Incorporating Phase 1 Findings)

The V6 architecture explicitly distinguishes three counts that were conflated in earlier summaries:
- **`85,386` SQLite Fields (`fields` table):** Total raw cadastral parcels currently extracted across Baramati (`51,931`), Indapur (`33,439`), and Junnar (`16`).
- **`364,113` Owner Rows (`field_owners` table):** Many-to-one 7/12 co-owner/lineage records linked via `field_id` (`247,988` exported in Baramati CSVs)—never 1-to-1 with parcel count.
- **`58,398` V4/V5 Processed Baramati Polygons:** `51,934` official `SQLITE_GAT` entries (including `Malegaon_Khurd`'s `225` KMZ entries) + `1,380` `SPLIT_GAT_RECOVERED` + `5,084` `UNNUMBERED_WMS_PARCEL` polygons covering `135,418.12 Ha` union area.

---

## 4. Complete End-to-End Automated V6 Workflow

```mermaid
flowchart TD
    S1["1-4. Upload/Import -> Validate Schema & CRS -> Normalize to Local UTM (EPSG:32643)"]
    S2["5-6. Assess GCPs (fit/val/audit split) & Analyze Raw Distortion + 7/12 Border Duplicates"]
    S3["7. Extract Multi-Source Boundary Evidence (Multi-Date Edges, OSM, Roads/Canals, Shadow Mask)"]
    S4["8-11. Build Shared-Arc Planar Graph -> Select Transform -> Align Vertices -> Preserve Shared Edges"]
    S5["12-13. Reconstruct Topology (Absorb Slivers) -> Simultaneous Global lsqr Seam Reconciliation"]
    S6["14-16. Validate Geometry/Topology + Independent Held-Out Accuracy + Separate Confidence Scores"]
    S7{"17-18. Status Gate"}
    S8["Human Review Queue in MapLibre / QGIS (qa_approver)"]
    S9["19-20. Promote Approved Version -> Export Master KMZ, Indexed GPKG, Gat KMLs & Audit Reports"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7
    S7 -->|VERIFIED or VISUALLY_ALIGNED| S9
    S7 -->|NEEDS_REVIEW or UNRESOLVED| S8
    S8 -->|Approved / Re-pinned GCPs| S9
    S8 -->|Re-run with New GCPs| S2
```
