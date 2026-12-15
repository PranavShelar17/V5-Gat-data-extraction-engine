# Phase 4.5 Implementation Report — Module 4: Parcel Adjacency Engine

**Date:** 2026-12-14  
**Stage Status:** **Complete & Verified (`29 / 29` pytest passed; `117 / 117` Baramati villages benchmarked cleanly)** — Stopped cleanly before Phase 4.6  
**Schema & Database Impact:** Zero schema changes (`alembic = 89a5bd3ca9f4`); zero modifications to `RAW_BHUNAKSHA` (`51,922` unchanged); zero edits to V4/V5/V6 alignment code; zero GitHub pushes

---

## 1. Module Implemented

- **`acis_v6/backend/app/gis/adjacency.py`** (`ADJACENCY_ALGORITHM_VERSION = "v6_adjacency_1.0"`):
  - **Strict topology-first contact separation (`build_village_adjacency`):** Consumes Phase 4.4 `VillagePlanarGraph` and cleanly separates all relationship classes without proximity guessing:
    - `SHARED_EDGE` — true abutting exterior-to-exterior boundary arcs (`left_parcel_ids` vs `right_parcel_ids`) with exact projected UTM `shared_boundary_len_m` and canonical `shared_edge_ids`.
    - `VERTEX_TOUCH` — corner-point touches (`touch_vertex_ids`, `0` shared edges, `0` overlaps).
    - `OVERLAP` & `SHARED_EDGE_AND_OVERLAP` — parcels co-covering `OVERLAP_FACE` regions (`overlap_face_ids`, `overlap_area_sqm`), preventing overlapped interior boundary cuts from masquerading as abutting shared edges.
    - `NEAR_MISS_NOT_ADJACENT` (`NearMissNonAdjacentPair`, `is_adjacent = False`) — stores non-touching pairs from `graph.near_misses` strictly separate from `edges` and `get_parcel_neighbors()`, guaranteeing near-misses within distance probes are never classified as adjacent.
  - **Full lineage & profile retention:** Every `ParcelAdjacencyEdge`, `ParcelAdjacencyNeighborView`, `ParcelTopologyProfile`, and `NeighborAnomaly` preserves `parcel_id`, `gat_no`, `geom_version_id`, `source_hash`, and planar edge/vertex/face IDs. Outer village-border exposure (`(left_face_id is None) != (right_face_id is None)`) captures every boundary segment even where an overlap meets the village perimeter.
  - **Query API (per `05_PARCEL_ADJACENCY_ENGINE_DESIGN.md`):**
    - `get_parcel_neighbors(report, parcel_id, *, include_vertex_touch=False, include_overlaps=True)`
    - `get_isolated_parcels(report)`
    - `get_unexpected_neighbor_anomalies(report)` (`ISOLATED_PARCEL`, `VERTEX_TOUCH_ONLY_PARCEL`, `HIGH_NEIGHBOR_HUB` for `> 12` edge/overlap neighbors)
    - `get_village_border_parcels(report)`

---

## 2. Automated Verification (`tests/test_phase4_5_adjacency.py`)

| Test Case | Verified Scope | Result |
|---|---|---|
| `test_adjacency_distinguishes_shared_edge_vertex_touch_overlap_and_near_miss` | Synthetic verification separating `100.0 m` `SHARED_EDGE`, corner `VERTEX_TOUCH` toggle, `2000.0 m²` `OVERLAP`, isolated `0.25 m` `NEAR_MISS_NOT_ADJACENT` exclusion, and full lineage fields | **PASSED** |
| `test_village_border_gap_exposure_and_high_neighbor_hub` | `14`-neighbor corridor strip triggering `HIGH_NEIGHBOR_HUB`, interior strip exclusion from `get_village_border_parcels()`, and exact `10.0 m` enclosed-gap exposure | **PASSED** |
| `test_real_baramati_villages_adjacency_read_only` | Live read-only checks on `Pinglewasti`, `Malegaon_Khurd`, `Ambi_Khurd`, and `Karhati`, reverse-order `adjacency_hash` determinism, overlap pair matching, and zero false near-miss adjacencies | **PASSED** |
| Full `pytest -v` regression suite | Phase 3 (`9`), Phase 4.1 (`7`), Phase 4.2 (`2`), Phase 4.3 (`3`), Phase 4.4 (`5`), Phase 4.5 (`3`) | **`29 / 29 PASSED`** |

---

## 3. Read-Only 117-Village Baramati Benchmark

Executed end-to-end (`RawVillageDataset` -> `VillagePlanarGraph` -> `VillageAdjacencyReport`) across all **117** live PostGIS villages in **`33.224 s`**:

### A. Taluka-Wide Adjacency Summary (`51,922` `RAW_BHUNAKSHA` Parcels)

| Metric | Observed Result |
|---|---|
| Villages evaluated | `117 / 117` |
| Parcels profiled | `51,922` |
| Total topological adjacency pairs (`edges`) | `116,335` |
| `SHARED_EDGE` pairs | `109,746` |
| `VERTEX_TOUCH` pairs | `6,331` |
| `OVERLAP` pairs | `247` |
| `SHARED_EDGE_AND_OVERLAP` pairs | `11` |
| Total projected shared boundary length (`EPSG:32643`) | `16,090,949.43 m` |
| Outer village-border parcels (`is_village_border`) | `30,148` |
| Isolated parcels (`0` edges, `0` touches, `0` overlaps) | `243` |
| Corner-touch-only anomalies (`VERTEX_TOUCH_ONLY_PARCEL`) | `5` |
| High-neighbor hubs (`> 12` neighbors, `HIGH_NEIGHBOR_HUB`) | `570` (top hub: `Dorlewadi` Gat `86` with `126` neighbors) |
| Disconnected near-miss pairs (`NEAR_MISS_NOT_ADJACENT`) | `3` (strictly excluded from neighbor graphs) |

### B. Representative Benchmark Villages

| Village | Parcels | Total Adj Pairs | `SHARED_EDGE` / `VERTEX_TOUCH` / `OVERLAP` | Border Parcels | Isolated / Hub / Touch-Only | Shared Len (`m`) | Adj Time (`ms`) |
|---|---|---|---|---|---|---|---|
| **Pinglewasti** | `77` | `180` | `172` / `8` / `0` | `41` | `1` / `1` / `0` | `24,410.50` | `1.81` |
| **Naroli** | `191` | `387` | `361` / `23` / `3` | `149` | `1` / `1` / `1` | `85,621.51` | `4.09` |
| **Malegaon_Khurd** | `222` | `435` | `400` / `34` / `1` | `164` | `3` / `1` / `0` | `100,513.69` | `4.78` |
| **Ambi_Khurd** | `289` | `614` | `568` / `41` / `5` | `201` | `0` / `2` / `0` | `98,332.91` | `18.80` |
| **Chandgudewadi** | `355` | `882` | `818` / `63` / `1` | `144` | `2` / `5` / `0` | `118,252.04` | `22.04` |
| **Karhati** | `1,406` | `3,243` | `3,126` / `117` / `0` | `749` | `4` / `24` / `0` | `349,878.15` | `50.28` |

---

## 4. Data-Protection & Environment Verification

- **`acis_v6` PostgreSQL unchanged:** `alembic = 89a5bd3ca9f4`; `villages = 117`, `parcels = 51,922`, `parcel_geometry_versions = 51,922`, `parcel_owners = 247,866`, `ingestion_rejections = 9`, `ingestion_batches = 121`, `planar_vertices = 0`, `planar_edges = 0`, `village_seams = 0`.
- **Original SQLite SHA-256 unchanged:** `1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437`.
- **Zero modifications** to `RAW_BHUNAKSHA`, schema, V4/V5/V6 alignment scripts, or GitHub remote; zero extra packages installed.
