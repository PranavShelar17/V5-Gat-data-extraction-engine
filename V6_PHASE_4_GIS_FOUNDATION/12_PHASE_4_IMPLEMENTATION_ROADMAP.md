# 12 — Phase 4 Staged Implementation Roadmap (`4.1` – `4.9`)

Every sub-stage follows the strict closed-loop lifecycle: **Inspection -> Implementation Plan -> Explicit User Approval -> Implementation -> Automated Testing -> Stage Completion Report**.

| Stage | Module / Scope | Key Deliverables | Hard Dependencies | Explicit Approval Gate |
|---|---|---|---|---|
| **4.1** | Repository & Stage C Re-Verification | Confirm `pip` extras needed (`networkx`? `geopandas` if required), confirm package scaffold `acis_v6/backend/app/gis/` | Stage C (`117 / 51,922`) | **Current Gate Request** |
| **4.2** | Raw Geometry Management | `app/gis/raw_geometry.py`, dynamic UTM (`32643` / `32644`), lineage hash check, rejection loader | Stage 4.1 pass | Required after 4.1 |
| **4.3** | Geometry Quality Engine | `app/gis/geometry_quality.py` (all 13 checks + 7/12 area discrepancy + spike detection) | Stage 4.2 | Required after 4.2 |
| **4.4** | Shared Planar Graph Construction | `app/gis/planar_graph.py` (`NO-MOVE` noding, canonical vertices/edges/faces, dangles/crossings) | Stage 4.2 | Required after 4.3 |
| **4.5** | Parcel Adjacency Engine | `app/gis/adjacency.py` (neighbor, border-parcel & isolated-parcel graph queries) | Stage 4.4 | Required after 4.4 |
| **4.6** | Gap, Overlap & Sliver Detection | `app/gis/topology_issues.py` & `sliver_detector.py` (zero deletion / zero clipping) | Stage 4.4, 4.5 | Required after 4.5 |
| **4.7** | Village Seam Analysis | `app/gis/village_seams.py` + read-only V5 audit comparison (`Jalgaon_KP`, `Karanje`, `Late`) | Stage 4.4, 4.5 | Required after 4.6 |
| **4.8** | PostGIS Migration & GIS Outputs | Review & apply Alembic migration `0002_phase4_planar_topology` + `app/gis/exporters.py` (10 layers across GPKG/GeoJSON/KMZ/CSV) | Stages 4.3–4.7 + Pre-migration `pg_dump` | **Explicit Migration Approval Gate** |
| **4.9** | Baramati Benchmarking, Testing & QA | Calibration on `Pinglewasti`, `Malegaon_Khurd`, `Karhati`, full `117`-village raw topology baseline run, complete pytest & acceptance sign-off | Stage 4.8 | Required before 117-village batch |
