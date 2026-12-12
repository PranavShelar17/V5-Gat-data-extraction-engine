# 01 — V6 System Vision, Scope & Requirements
## V6 — Autonomous Cadastral Intelligence System (ACIS)

---

## 1. Project Vision

Transform the existing file-based SoilPilot V4/V5 alignment scripts into **ACIS V6 (Autonomous Cadastral Intelligence System)**—a production-grade, auditable, topology-preserving geospatial intelligence platform built for **Maharashtra** (initially piloting on **Baramati Taluka's 117 villages / 58,398 exported polygons** and expanding across **Pune District's 13 talukas / 1,903 villages** and other Indian states).

ACIS V6 combines **deterministic planar-graph GIS algorithms**, **PostgreSQL + PostGIS versioned spatial storage**, **multi-source remote sensing & GeoAI**, **controlled LLM workflow orchestration**, and **role-based human QA approval**—while enforcing a strict separation between **physical imagery evidence** and **legally authoritative cadastral records**.

---

## 2. Business & Technical Objectives

| Dimension | V5 Baseline (Phase 1 Verified) | V6 Target Objective |
|---|---|---|
| **Spatial Data Store** | `soilpilot_cadastral.sqlite` (`120.35 MB` WKT `TEXT`) + `.json.gz` files | Versioned PostgreSQL + PostGIS + `postgis_topology` with immutable raw archive |
| **Topology Integrity** | `9,442` internal overlaps, `17,222` interior gaps, `533.53 Ha` clipped (`-7.25%` max loss) | Raw-space shared-arc planar graph; **zero** destructive clipping; **zero** unexplained overlaps/gaps |
| **Ground Truth & Validation** | `0/117` RTK GCPs; `1/117` manual visual KMZ (`Malegaon_Khurd`); `51/58,398` Gats `VERIFIED` | Independent `fit` / `validate` / `audit` GCP splits; multi-dimensional quality metrics |
| **Cross-Village Seams** | Sequential BFS propagation; `13 / 477` failing seams (`7.03 Ha` overlap, `12.1 m` gap) | Duplicate-claim audit + simultaneous global sparse seam adjustment (`lsqr`) |
| **GeoAI Evidence** | Single-date 24-feature MLP (`0.727` gold AUC); crop-row & shadow confusion | Multi-date edge persistence + ExG/shadow masking (Pilot MVP); U-Net/DeepLabV3+ (Production) |
| **Automation & UX** | CLI Python scripts + static `view_cadastral_map.html` | FastAPI + Celery/Redis workers + Next.js/MapLibre dashboard + bounded LLM orchestrator |

---

## 3. Scope Phasing (Avoiding Over-Engineering)

- **V6 Pilot MVP (Baramati 117 Villages):** PostGIS schema + immutable raw archive, upgraded `v6_*` planar-graph & Huber vertex solver, offline OSM PBF + manual GCP collection workflow, multi-date Google+ESRI edge persistence, FastAPI + Celery worker, MapLibre review UI, and KML/KMZ/GPKG export compatibility.
- **V6 Production Release (Pune District — 13 Talukas / 1,903 Villages):** Full multi-taluka BhuNaksha ingestion, trained U-Net/DeepLabV3+ segmentation on `>= 10–15` geographically separated gold villages, global block-wise `lsqr` seam solver, and full RBAC audit UI.
- **Maharashtra-Scale Future Capabilities (36 Districts / >40,000 Villages):** Distributed regional worker pools, COG raster tile servers, Sentinel-2 / commercial imagery pipelines, and LangGraph multi-agent anomaly triage.

---

## 4. User Roles

1. **`admin` (System Administrator):** Manages users, roles, system configuration, backups, and algorithm parameter presets.
2. **`gis_engineer` (Technical GIS Specialist):** Uploads datasets, manages CRS/GCPs, runs alignment/seam jobs, inspects planar topology & residuals, edits vertices in QGIS/MapLibre.
3. **`qa_approver` (Senior Cadastral Reviewer):** Reviews `NEEDS_REVIEW` / `UNRESOLVED` Gats and seams; approves or rejects promotion from `aligned_geom` to `approved_geom`.
4. **`operator` (Field / GCP Collector):** Submits RTK/GNSS surveys or landmark GCP pins with accuracy metadata.
5. **`viewer` (Read-Only Stakeholder):** Views approved maps, village/Gat reports, and aggregated statistics (restricted from raw PII landholder tables unless authorized).

---

## 5. Functional Requirements (FR)

- **FR-1 Multi-Format Ingestion:** Ingest BhuNaksha REST/WMS, SQLite, KML/KMZ, Shapefile, GeoJSON, GPKG, GeoTIFF, OSM PBF, and RTK/CSV GCPs with CRS detection (`EPSG:32643`, `EPSG:4326`, etc.) and lineage tracking.
- **FR-2 Immutable Versioning:** Store `raw_bhunaksha`, `wms_recovered`, `planar_raw`, `v6_aligned`, and `human_approved` geometries separately; never overwrite original survey vectors.
- **FR-3 Shared-Arc Planar Processing:** Build village topology (`vertices`, `shared_arcs`, `faces`) prior to deformation; eliminate `cv2.dilate` WMS bloat and post-hoc overlap clipping.
- **FR-4 Multi-Model Adaptive Alignment:** Support Translation, Similarity, Affine, Delaunay Piecewise Affine, Local Corridor RBF, and Huber Elastic Vertex Snapping governed by GCP density and distortion guards.
- **FR-5 Multi-Source Boundary Evidence:** Combine multi-date satellite persistence, vegetation/shadow masking, road/canal vectors, and elevation/slope layers with per-source confidence scores.
- **FR-6 Cross-Village Seam Reconciliation:** Detect duplicate border claims (`7/12` verification) and optimize shared border vertices simultaneously across neighboring villages.
- **FR-7 Independent Validation & Statuses:** Separate fitting vs. validation vs. hidden audit checkpoints; assign `VERIFIED`, `VISUALLY_ALIGNED`, `NEEDS_REVIEW`, or `UNRESOLVED` independently per Gat and village.
- **FR-8 Controlled Agent Orchestration & Review:** Allow an LLM orchestrator to invoke validated GIS tools, classify issues, and queue uncertain cases—with mandatory human approval before promoting geometries.
- **FR-9 Deliverables & Exports:** Export Master KMZ, indexed OGC GeoPackage, per-village/per-Gat KMLs, and CSV/JSON audit reports with preserved 7/12 holder linkage.

---

## 6. Non-Functional & Maharashtra-Scale Requirements (NFR)

- **NFR-1 Scalability:** Partitioned PostGIS tables by `state_code` / `district_code` / `taluka_code` to handle `40,000+` villages and `20M+` parcels without full-table scans.
- **NFR-2 Non-Blocking Execution:** Heavy alignment, raster inference, and packaging run asynchronously in Celery/Redis workers with retry, checkpointing, and progress telemetry.
- **NFR-3 Reproducibility & Auditability:** Every job logs `algorithm_version`, `model_version`, `input_hashes`, `parameters`, `gcp_split_seed`, and `operator_id`.
- **NFR-4 Data Governance & PII Protection:** Landholder names and Khata numbers (`field_owners`, `364,113` rows) are isolated from LLM prompts, public exports, and unauthenticated API endpoints.
- **NFR-5 Accuracy Honesty:** Never report positional ground accuracy without held-out independent checkpoints; geometric validity (`is_valid`, `overlaps=0`) never substitutes for positional verification.
