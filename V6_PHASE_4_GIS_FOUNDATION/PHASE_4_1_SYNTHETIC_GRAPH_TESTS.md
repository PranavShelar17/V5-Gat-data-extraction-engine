# Phase 4.1 Synthetic `NO-MOVE` Shared Planar Graph Tests

**Test File:** `acis_v6/backend/tests/test_phase4_1_foundation.py`  
**Implementation Verified:** `acis_v6/backend/app/gis/no_move_graph.py`  
**Latest Full Suite Result (`pytest -v`):** **`16 / 16 PASSED in 1.81 s` (0 failures, 0 skipped, 0 warnings)**

---

## 1. Key Computational-Geometry Finding Uncovered by Synthetic Testing

During initial synthetic verification (`test_clean_2x2_grid` & `test_near_miss_gap`), strict testing caught **three genuine GEOS `unary_union` subtleties** that would otherwise corrupt downstream cadastral logic:

1. **Arc-Node Collinear Merging:** GEOS `unary_union` merges contiguous degree-2 boundary segments into polyline arcs between true topological nodes (`degree != 2` or isolated loop anchors), meaning outer degree-2 square corners live on `edge.geom.coords` (`shape_vertex_count == 9` on a 2×2 grid) while graph vertices hold the `6` topological endpoints (`5` junctions `deg >= 3` + `1` deterministic loop anchor). Checking input-vertex shift against ALL retained `shape_coord_map` vertices proved strict **`max_input_vertex_shift_m == 0.0`**.
2. **Closed-Loop Orientation Determinism:** Without normalizing closed isolated rings, GEOS `unary_union` keeps whichever input ring vertex came first. Adding `_canonicalize_closed_loop()` (rotating loops to start at `min(canonical_coord_key)`) made `graph_hash` **100% invariant** to both parcel order and ring coordinate rotation.
3. **Tangent Normal & Near-Miss Corner Probes:** Closed L-shaped arcs have equal start and end endpoints (`dx=dy=0`); updating `_segment_midpoint_and_normal()` to inspect local non-degenerate sub-segments accurately assigns `left_parcel_ids` / `right_parcel_ids` (`4` shared internal edges on the 2×2 grid), while probing `raw_input_pts` across distinct parcels catches `0.20 m` corner gaps cleanly without ever merging them.

---

## 2. Phase 4.1 Test Results Matrix (`7` New Tests + `9` Phase 3 Tests = `16 Passed`)

| Test Name | Synthetic Fixture / Setup | Verified Assertion | Result |
|---|---|---|---|
| `test_dynamic_utm_resolution_maharashtra` | Baramati (`74.513E`) & Nagpur (`79.088E`) | `NO_MOVE == 0.0`, `32643` vs `32644` | **PASSED** |
| `test_shapely_pyproj_pyogrio_postgis_compatibility` | Live read-only `RAW_BHUNAKSHA` + temp `.gpkg` | Area match `< 1e-3 m²`, native `rtree_*` created | **PASSED** |
| `test_clean_2x2_grid_exact_no_move_topology` | Four `100×100 m` squares sharing inner walls | `shape_vertices=9`, `5` junctions, `4` shared edges, `4` `PARCEL_FACE`, `0` dangles, `max_shift=0.0` | **PASSED** |
| `test_enclosed_gap_sliver_detected_never_deleted` | Four perimeter parcels enclosing a `2×100 m` gap | `4` `PARCEL_FACE`, `1` `ENCLOSED_GAP_FACE` (`200.0 m²`), `max_shift=0.0` | **PASSED** |
| `test_overlap_and_duplicate_detected_without_clipping` | Overlapping corner (`1,000 m²`) + exact duplicate | `OVERLAP_FACE` sets `(21,22,23)` & `(21,23)` preserved without clipping; `max_shift=0.0` | **PASSED** |
| `test_unnoded_crossing_island_and_tiny_polygon_preserved` | Crossing rectangles + `5 m²` ribbon + island parcel | `>= 4` crossing nodes added by noding, `component_count=2`, `5.0 m²` tiny face kept! | **PASSED** |
| `test_near_miss_gap_flagged_never_snapped_and_deterministic` | Rectangles with `0.20 m` gap + rotated coords | `shared_edges=0`, `near_miss=2`, `max_shift=0.0`, identical `graph_hash` | **PASSED** |
| *(Existing Phase 3 Suite — 9 tests)* | DB health, schema, constraints, CRS, KML/KMZ/SHP/GPKG/TIFF, SQLite RO, idempotency, PII safety | All baseline invariants intact | **9/9 PASSED** |
