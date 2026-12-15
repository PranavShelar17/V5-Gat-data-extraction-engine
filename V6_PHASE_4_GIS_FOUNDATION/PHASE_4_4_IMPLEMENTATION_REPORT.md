# Phase 4.4 Implementation Report — Module 3: Shared Planar Graph Engine (`NO-MOVE`)

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`26 / 26` pytest passed; `117 / 117` Baramati villages benchmarked cleanly)** — Stopped cleanly before Phase 4.5  
**Schema & Database Impact:** Zero schema changes (`alembic = 89a5bd3ca9f4`); zero modifications to `RAW_BHUNAKSHA` (`51,922` unchanged); zero edits to V4/V5/V6 alignment code; zero GitHub pushes

---

## 1. Module Implemented

- **`acis_v6/backend/app/gis/planar_graph.py`** (`PLANAR_GRAPH_ALGORITHM_VERSION = "v6_planar_graph_1.0"`, `SNAP_PRECISION_M = 0.0`):
  - **Strict `NO-MOVE` configuration guard (`PlanarGraphConfig`):** Enforces `snap_precision_m == 0.0` (raises `ValueError` on any non-zero snap tolerance) and confines `coord_hash_precision = 6` (`1e-6 m`) strictly to canonical lookup hashing without mutating float64 vertex coordinates.
  - **Immutable lineage & graph structures:**
    - `PlanarGraphParcelInput` & `SourceParcelLineage` — preserves every input parcel's `parcel_id`, `gat_no`, `parcel_kind`, `geom_version_id`, `source_hash`, `source_dataset`, source area/perimeter, and explicit inclusion/exclusion traceability.
    - `PlanarVertex` — canonical topological junction/endpoint node (`degree`, `is_junction`, `is_high_degree_suspect` for `degree >= 5`, `incident_edge_ids`, `incident_parcel_ids`).
    - `PlanarEdge` — single undirected canonical arc (`snap = 0.0`) with bidirectional face & parcel lineage (`left_face_id`, `right_face_id`, `left_parcel_ids`, `right_parcel_ids`, `left_geom_version_ids`, `right_geom_version_ids`, `provenance_parcel_ids`, `boundary_type`, `is_shared`, `is_dangling`, `is_short_suspect`, `edge_hash`).
    - `PlanarFace` & `ParcelFaceRelationship` — lossless many-to-many planar face decomposition (`PARCEL_FACE`, `OVERLAP_FACE`, `ENCLOSED_GAP_FACE`), preserving overlapping face owners (`covering_parcel_ids`, `covering_geom_version_ids`, `covering_source_hashes`), `boundary_edge_ids`, and `parcel_area_share_pct` without clipping or deleting gaps, overlaps, slivers, or tiny parcels (`min_face_area_sqm = 1e-9`).
    - `NearMissVertexPair` — non-mutating diagnostic pairs (`<= 0.50 m`) between distinct parcels (flagged for audit, never snapped).
    - `VillagePlanarGraph` — complete village topology container with `parcel_to_face_ids()`, `face_to_parcel_ids()`, `summary()`, connected component count, un-noded X-crossing count (`crossing_nodes_count`), verified `max_input_vertex_shift_m`, and canonical SHA-256 `graph_hash`.
  - **Half-edge ring incidence design:** Assigns `left_face_id` / `right_face_id` directly from CCW-oriented face exterior/interior rings (`shapely.ops.orient(..., sign=1.0)`), ensuring exact incidence classification even across sub-centimeter `< 0.01 m` overlap slivers where fixed-distance normal probes would overshoot.
  - **Neutral diagnostic interpretation:** Retains all `51,922` valid `RAW_BHUNAKSHA` parcels regardless of upstream `SUSPICIOUS_AREA_CHANGE` flags from Phase 4.3.

---

## 2. Automated Verification (`tests/test_phase4_4_planar_graph.py`)

| Test Case | Verified Scope | Result |
|---|---|---|
| `test_snap_tolerance_nonzero_is_forbidden` | `PlanarGraphConfig(snap_precision_m=0.05)` rejected cleanly via `ValueError` | **PASSED** |
| `test_exact_2x2_grid_shared_arcs_and_order_invariance` | `4` parcels, `4` shared internal arcs, `degree == 4` center junction, `0.0 m` shift, identical `graph_hash` under reversed parcel order & rotated ring closures | **PASSED** |
| `test_many_to_many_overlaps_sub_cm_sliver_enclosed_gap_and_tiny_parcel` | `400 m²` `ENCLOSED_GAP_FACE`, two `5 mm`-wide `OVERLAP_FACE` slivers (`(11,13)` and `(12,13)`) linked via many-to-many `ParcelFaceRelationship`, and `0.025 m²` parcel retained intact | **PASSED** |
| `test_unnoded_crossing_disconnected_island_and_near_miss_never_snapped` | `>= 4` crossing nodes added strictly at noded intersections, `2` components, `0.25 m` near-miss flagged without snapping, island WKB SHA-256 unchanged | **PASSED** |
| `test_real_baramati_villages_planar_graph_read_only` | Live read-only checks on `Pinglewasti` (`77`), `Malegaon_Khurd` (`222`), `Ambi_Khurd` (`289`, `Gat 801 < 0.05 m²` intact), `Chandgudewadi` (`355`), `Naroli` (`191`), plus reverse-order hash stability | **PASSED** |
| Full `pytest -v` regression suite | Phase 3 (`9`), Phase 4.1 (`7`), Phase 4.2 (`2`), Phase 4.3 (`3`), Phase 4.4 (`5`) | **`26 / 26 PASSED in 3.32 s`** |

---

## 3. Read-Only 117-Village Baramati Benchmark & Precision Study

Executed end-to-end across all **117** live PostGIS villages in **`31.408 s`** (`0` exceptions, `0` dropped parcels):

### A. Taluka-Wide Topology Totals (`51,922` `RAW_BHUNAKSHA` Parcels)

| Metric | Observed Result |
|---|---|
| Villages processed | `117 / 117` (`0` errors) |
| Included / Input parcels | `51,922 / 51,922` (`0` excluded, `0` villages missing parcel coverage) |
| Canonical nodes (`PlanarVertex`) | `99,875` (`31` high-degree junctions `>= 5`) |
| Retained exact shape coordinates | `546,077` |
| Max input vertex shift (`max_shift_overall_m`) | **`0.0 m`** (strict NO-MOVE verified across all 117 villages) |
| Undirected arcs (`PlanarEdge`) | `151,460` (`110,884` shared internal edges, `34,690` village perimeter edges, `22` short edges `< 0.10 m`, `0` dangling stubs) |
| Non-dangling edges missing both faces | **`0`** (`100%` exact ring-incidence attribution) |
| Elementary faces (`PlanarFace`) | `53,007` (`51,695` `PARCEL_FACE`, `262` `OVERLAP_FACE`, `1,050` `ENCLOSED_GAP_FACE`) |
| Many-to-many `ParcelFaceRelationship` links | `52,220` |
| Un-noded X-crossings (`crossing_nodes`) | `21` |
| Near-miss vertex pairs (`<= 0.50 m`, un-snapped) | `3,332` |

### B. Representative Village Graphs & Precision Study

| Village | Parcels | Vertices / Edges | `PARCEL` / `OVERLAP` / `GAP` Faces | Overlap Area (`m²`) | Gap Area (`m²`) | Components | Near-Miss Pairs | Build (`ms`) | Max WKB RT Len Diff (`m`) |
|---|---|---|---|---|---|---|---|---|---|
| **Pinglewasti** (`77`) | `77` | `149` / `225` | `77` / `0` / `2` | `0.00` | `3,169.73` | `3` | `8` | `57.54` | `0.0` |
| **Naroli** (`191`) | `191` | `365` / `552` | `188` / `3` / `4` | `2,855.19` | `16,817.71` | `8` | `8` | `135.15` | `0.0` |
| **Malegaon_Khurd** (`222`) | `222` | `404` / `614` | `221` / `1` / `1` | `1,891.41` | `102,877.86` | `13` | `23` | `192.26` | `0.0` |
| **Ambi_Khurd** (`289`) | `289` | `542` / `825` | `284` / `5` / `3` | `2,436.26` | `25,575.63` | `9` | `2` | `121.34` | `0.0` |
| **Chandgudewadi** (`355`) | `355` | `686` / `1045` | `354` / `1` / `9` | `600.83` | `91,701.22` | `5` | `52` | `213.66` | `0.0` |
| **Karhati** (`1406`) | `1,406` | `2,777` / `4,197` | `1,406` / `0` / `32` | `0.00` | `240,683.68` | `18` | `4` | `589.23` | `0.0` |

*Top raw overlap villages preserved for Module 5:* `Dorlewadi` (`14` overlaps, `126,498.66 m²`), `Pandare` (`8`, `107,451.11 m²`), `Undawadi_KP` (`37`, `92,746.37 m²`), `Mudhale` (`14`, `45,526.02 m²`), `Malegaon_Budruk` (`1`, `41,742.10 m²`).  
*Top enclosed gap-count villages preserved for Module 5:* `Bhondvewadi` (`35` gaps, `357,560.05 m²`), `Karhati` (`32`, `240,683.68 m²`), `Dorlewadi` (`31`, `228,596.34 m²`), `Morgaon` (`29`, `314,716.97 m²`), `Jaradwadi` (`25`, `122,975.60 m²`).

---

## 4. Data-Protection & Environment Verification

- **`acis_v6` PostgreSQL unchanged:** `alembic = 89a5bd3ca9f4`; `villages = 117`, `parcels = 51,922`, `parcel_geometry_versions = 51,922`, `parcel_owners = 247,866`, `ingestion_rejections = 9`, `ingestion_batches = 121`, `planar_vertices = 0`, `planar_edges = 0`, `village_seams = 0`.
- **Original SQLite SHA-256 unchanged:** `1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437`.
- **Zero edits** to V4/V5/V6 alignment code; zero unnecessary packages installed; zero GitHub pushes.
