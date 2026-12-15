# Phase 4.4 Readiness Report — Module 3: Shared Planar Graph Engine (`NO-MOVE`)

**Date:** 2026-12-14  
**Prerequisites:** Phase 4.1 (`precision.py`, `no_move_graph.py`), Phase 4.2 (`raw_geometry.py`), and Phase 4.3 (`geometry_quality.py`) complete and verified (`21 / 21` pytest passed)  
**Target Module:** `acis_v6/backend/app/gis/planar_graph.py` (`Module 3` per `04_SHARED_PLANAR_GRAPH_DESIGN.md`)  
**Schema Impact:** Zero PostgreSQL schema changes in Phase 4.4 (PostGIS graph tables remain deferred to Stage 4.8 after explicit migration approval)

---

## 1. Readiness Verification Summary

1. **Dependencies Ready (`acis_v6/backend/.venv`, Python `3.11.9`):** `shapely 2.2.0` (`GEOS 3.14.1`), `pyproj 3.7.2`, `numpy 2.4.6`, `GeoAlchemy2 0.17.1`, `SQLAlchemy 2.0.59`, `psycopg 3.2.13`. Zero extra `pip` packages needed.
2. **Database Integrity:** `acis_v6` verified at `117` villages, `51,922` `RAW_BHUNAKSHA` parcels/geometry versions, `247,866` owners, `9` ingestion rejections, `alembic = 89a5bd3ca9f4`.
3. **Proven NO-MOVE Prototype:** `app/gis/no_move_graph.py` and `app/gis/precision.py` passed all `7` synthetic Phase 4.1 topology tests with `max_input_vertex_shift_m == 0.0`.

---

## 2. Proposed Implementation Plan for Phase 4.4 (`planar_graph.py`)

1. **Production Module Architecture (`app/gis/planar_graph.py`):**
   - Consume `RawVillageDataset` (via `app/gis/raw_geometry.py`) operating exclusively on immutable metric UTM processing copies (`EPSG:32643` / `EPSG:32644`). Never modify `RAW_BHUNAKSHA` coordinates, never mix unverified WMS contours, and never clip/delete small faces (`< 40 m²` or `< 150 m²`).
   - Implement canonical **Shared Arc-Node Planar Graph** construction (`build_village_planar_graph(dataset, config=None) -> VillagePlanarGraph`):
     - Exact GEOS noding (`shapely.unary_union`) at **`SNAP_PRECISION_M = 0.0` (strict zero-move default)** paired with `1e-6 m` deterministic coordinate hashing keys (`canonical_coord_key`) for reproducible cross-platform PostGIS/WKB determinism.
     - Single undirected representation of every shared boundary edge (`PlanarEdge`) between junction/endpoint nodes (`PlanarVertex`), preserving exact intermediate shape vertices, directional `left_parcel_ids` / `right_parcel_ids` incidence, `is_shared`, `is_dangling`, `boundary_type` (`INTERNAL_SHARED`, `VILLAGE_PERIMETER`, `OVERLAP_INTERNAL`, `DANGLING_STUB`), and provenance.
     - Complete planar face decomposition (`shapely.polygonize`) into non-overlapping `PlanarFace` records classified cleanly into:
       - `PARCEL_FACE` (`len(covering_parcel_ids) == 1`)
       - `OVERLAP_FACE` (`len(covering_parcel_ids) >= 2` -> downstream overlap engine input)
       - `ENCLOSED_GAP_FACE` (`len(covering_parcel_ids) == 0` -> downstream gap/sliver engine input)
     - Deterministic graph diagnostics without auto-repair: dangling edge count (`degree == 1`), crossing-without-node count (pre- vs post-noding interior intersections), BFS connected component count, suspicious junctions (`degree >= 5` or short edges `< 0.10 m`), and near-miss vertex pairs within configurable probe radius (`<= 0.50 m` flagged only, never snapped).
     - Strict self-check invariant verifying `max_input_vertex_shift_m <= 1e-6` (`0.0 m` expected under exact noding) and deterministic SHA-256 `graph_hash`.
2. **Coordinate Precision & Performance Study:**
   - Benchmark exact noding (`0.0 m` snap) vs `1e-6 m` key round-trip stability, runtime, vertex/edge/face counts, `OVERLAP_FACE`, and `ENCLOSED_GAP_FACE` metrics across real Baramati villages (`Malegaon_Khurd`, `Pinglewasti`, `Chandgudewadi`, `Ambi_Khurd`) in read-only mode.
3. **Automated Verification (`tests/test_phase4_4_planar_graph.py`):**
   - Synthetic invariance checks: deterministic `graph_hash`, shared-edge deduplication, left/right orientation on closed rings, `OVERLAP_FACE` + `ENCLOSED_GAP_FACE` preservation, un-noded crossing detection, near-miss flagging without coordinate snap, and tiny `< 1 m²` parcel retention.
   - Live read-only checks on `Pinglewasti` (`77` parcels) and `Malegaon_Khurd` (`222` parcels), plus full `pytest -v` regression.
4. **Protection Compliance:** Zero PostGIS writes, zero Alembic migrations, zero edits to `RAW_BHUNAKSHA` or legacy V4/V5/V6 alignment files, and stop cleanly before Phase 4.5.

---

## 3. Approval Request

Phase 4.3 is complete and verified. **Do you explicitly approve proceeding with Phase 4.4 (`Shared Planar Graph Engine`) implementation?**
