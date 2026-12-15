# Phase 4.5 Readiness Report — Module 4: Parcel Adjacency Engine

**Date:** 2026-12-14  
**Prerequisites:** Phase 4.1 (`precision.py`), Phase 4.2 (`raw_geometry.py`), Phase 4.3 (`geometry_quality.py`), and Phase 4.4 (`planar_graph.py`) verified (`26 / 26` pytest passed; `117 / 117` Baramati graphs verified with `0.0 m` vertex shift)  
**Target Module:** `acis_v6/backend/app/gis/adjacency.py` (`Module 4` per `05_PARCEL_ADJACENCY_ENGINE_DESIGN.md`)  
**Schema Impact:** Zero PostgreSQL schema changes in Phase 4.5 (PostGIS graph/adjacency persistence remains scheduled for approved Stage 4.8)

---

## 1. Readiness Insights from Phase 4.4 Empirical Run

The 117-village planar graph verification confirmed three critical inputs directly needed by **Module 4 (`Parcel Adjacency Engine`)**:
1. **`110,884` exact shared boundary arcs (`is_shared = True`)** and **`34,690` village perimeter arcs (`VILLAGE_PERIMETER`)** are already deterministically typed with `left_parcel_ids` and `right_parcel_ids` at exact `0.0 m` vertex shift.
2. **Connected components > 1 are common (`Pinglewasti = 3`, `Chandgudewadi = 5`, `Naroli = 8`, `Ambi_Khurd = 9`, `Malegaon_Khurd = 13`, `Karhati = 18`):** Because public road/canal/nalla corridors separate parcel blocks in `SQLITE_GAT` data, neighbor-count and isolated-parcel diagnostics must distinguish genuine isolated islands (`0` shared edges AND `0` corner touches) cleanly alongside road-separated components and `OVERLAP_FACE` contacts.
3. **`262` multi-parcel overlap faces** already link cleanly via `VillagePlanarGraph.face_parcel_links`, giving exact topological overlap neighbor pairs without geometric proximity guessing.

---

## 2. Proposed Implementation Plan for Phase 4.5 (`adjacency.py`)

1. **Core Adjacency Derivation (`build_village_adjacency(graph: VillagePlanarGraph, config=None) -> VillageAdjacencyReport`):**
   - Strictly derive parcel relationships from `graph.edges`, `graph.vertices`, and `graph.faces` (`NO` Euclidean distance buffering guesses):
     - **`SHARED_EDGE`:** Pairs `(parcel_a, parcel_b)` sharing one or more `PlanarEdge` arcs via `(left_parcel_ids, right_parcel_ids)`, accumulating exact `shared_edge_ids`, `shared_edge_count`, and `shared_boundary_len_m`.
     - **`VERTEX_TOUCH`:** Pairs `(parcel_a, parcel_b)` sharing one or more `PlanarVertex` nodes (`incident_parcel_ids`) without a shared edge (`shared_edge_count == 0`).
     - **`OVERLAP`:** Pairs `(parcel_a, parcel_b)` co-covering any `OVERLAP_FACE`, recording `overlap_face_ids` and `overlap_area_sqm`.
   - Classify parcel-level roles deterministically:
     - **Outer Village-Border Parcels (`is_village_border`):** Parcels incident to `>= 1` `VILLAGE_PERIMETER` edge, recording `perimeter_edge_ids` and exact `perimeter_exposure_m`.
     - **Isolated Parcels (`is_isolated`):** Parcels with `0` edge neighbors and `0` vertex-touch/overlap neighbors.
     - **Neighbor-Count Anomaly Flags (`UNEXPECTED_NEIGHBOR_COUNT`):** Configurable thresholds flagging isolated parcels (`0` neighbors) and extreme neighbor hubs (`> high_neighbor_threshold`, default `12`, e.g., long strip corridors or overlap clusters).
2. **Structured Query Helpers (per `05_PARCEL_ADJACENCY_ENGINE_DESIGN.md`):**
   - `get_parcel_neighbors(adjacency, parcel_id, include_vertex_touch=False, include_overlaps=True)`
   - `get_isolated_parcels(adjacency)`
   - `get_unexpected_neighbor_anomalies(adjacency)`
   - `get_village_border_parcels(adjacency)`
3. **Automated Tests (`tests/test_phase4_5_adjacency.py`) & Benchmarks:**
   - Synthetic suite verifying exact 2x2 shared-edge lengths, corner-only `VERTEX_TOUCH` distinction, `OVERLAP` pair aggregation, isolated island detection, `> 12` neighbor hub anomaly flagging, and deterministic village-border classification.
   - Live read-only checks on representative Baramati villages (`Pinglewasti`, `Malegaon_Khurd`, `Ambi_Khurd`, `Karhati`) plus full `pytest -v` regression.
4. **Protection Compliance:** Zero coordinate mutations, zero pruning/merging of small gaps/slivers, zero database writes, zero V4–V6 alignment edits, and stop cleanly before Phase 4.6.

---

## 3. Approval Request

Phase 4.4 is complete and verified. **Do you explicitly approve proceeding with Phase 4.5 (`Parcel Adjacency Engine`) implementation?**
