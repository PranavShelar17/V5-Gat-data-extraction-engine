# 04 — Module 3: Shared Planar Graph Engine Design (`NO-MOVE` Topology Extraction)

**Target Package:** `acis_v6/backend/app/gis/planar_graph.py`  
**Implementation Stage:** **Phase 4.4**

---

## 1. Fundamental Architectural Difference vs. V6 Prototype (`v6_planar_graph.py`)

| Behavior | Legacy `v6_planar_graph.py` Prototype | Phase 4 Shared Planar Graph Engine (`ACIS V6`) |
|---|---|---|
| **Vertex Coordinates** | Moved vertices (`vertex_tol_m=0.25 m` mean clustering; `snap_wms_tol_m=4.5 m`) | **STRICT ZERO-SNAP POLICY:** Never moves original `RAW_BHUNAKSHA` coordinates (`Section 7` mandate)! |
| **Tiny Polygons / Gaps** | Deleted `< 40 m²` / `< 150 m²` slivers silently (`continue`) | Preserves **all** faces, explicitly separating parcel faces, overlapping regions, and enclosed gap faces! |
| **WMS Data** | Mixed unverified WMS raster contours with SQLite vectors | Runs **purely on authoritative `RAW_BHUNAKSHA` vector copies** (WMS layers stay segregated in Phase 4/5). |
| **Graph Persistence** | In-memory NumPy arrays only | Deterministic canonical graph model serialized to PostGIS + GPKG/GeoJSON review layers. |

---

## 2. Mathematical Model & Deterministic Construction Algorithm

For a target village (projected in its local metric UTM CRS, e.g. `EPSG:32643`), Phase 4 constructs a **true planar topological decomposition** cleanly without moving coordinates:

### Step 1: Canonical Boundary Extraction & Exact Precision Model
- Extract all `Polygon` exterior and interior rings (`orig_parcels`) without moving vertices.
- Apply **zero coordinate shifting** by default (`grid_size = None` exact IEEE-754 noding via GEOS `unary_union` in Shapely 2.2).
- *Floating-Point Tolerance Study (`Section 7`):* Maintain a documented parameter **`SNAP_PRECISION_M = 0.0` (exact noding)** as primary mode, with benchmark testing of **`1e-6 m` (`0.001 mm` round-trip rounding)** strictly for deterministic PostGIS WKB round-trip stability (`PG float8` -> Shapely -> `PG`) without altering cadastral measurements! Any coordinate movement `> 1 mm` is forbidden in Phase 4.

### Step 2: Exact Noding (`shapely.unary_union`) & Planar Edge Segmentation
- Node all boundary `LineString` segments at every exact intersection, T-junction, and shared corner using `shapely.unary_union(linework)`.
- Merge collinear degree-2 non-junction segments only *between* true topological nodes (`degree != 2` or parcel-membership change) so each undirected edge `(start_vertex_id, end_vertex_id)` is represented **exactly once**, regardless of traverse direction.
- Build **Vertices**: unique `(x_utm, y_utm)` at canonical rounded key `(round(x, 6), round(y, 6))` -> stable hashable `vertex_key`, tracking `degree`, `is_junction (degree >= 3)`, incident edge IDs, and incident parcel IDs.

### Step 3: Planar Face Decomposition (`shapely.polygonize`) & Classification
- Decompose the noded edge network into non-overlapping elementary planar faces via `shapely.polygonize(noded_lines)`.
- Match every elementary face's `representative_point()` against an `STRtree` of input raw parcels:
  1. **`covering_parcel_ids == [P]` (`1` parcel):** Normal exclusive parcel face (`PARCEL_FACE`).
  2. **`len(covering_parcel_ids) >= 2`:** Overlapping region shared by 2+ raw parcels (`OVERLAP_FACE` -> emits straight into Module 5 overlap detection!).
  3. **`len(covering_parcel_ids) == 0`:** Enclosed uncovered space between village parcels (`ENCLOSED_GAP_FACE` -> emits straight into Module 5 gap detection!).

### Step 4: Graph Integrity Diagnostics (Zero Auto-Fixes)
Explicitly detect and log:
- **Dangling Edges:** Edges with a vertex of `degree == 1` (`not closed` around any face -> indicates unclosed boundary stubs).
- **Crossings Without Nodes:** Checked pre- vs post-noding (count intersections introduced inside segment interiors where source rings crossed without sharing a vertex!).
- **Connected Components:** BFS/DFS traversal of vertex-edge adjacency list identifying isolated parcel clusters (`component_count > 1`).
- **Suspicious Junctions:** High-degree nodes (`degree >= 5`), ultra-short edges (`length_m < 0.10 m`), or twin vertices clustered within an audit probe radius (`e.g. <= 0.50 m` flagged ONLY as potential un-noded T-junction/near-miss, **never auto-merged**!).
