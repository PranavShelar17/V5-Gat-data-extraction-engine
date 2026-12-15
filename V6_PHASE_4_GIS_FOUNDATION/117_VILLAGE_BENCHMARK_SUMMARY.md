# 117-Village Baramati Benchmark Summary (`RAW_BHUNAKSHA` Baseline)

**Date:** 2026-12-14  
**Backing Data:** [phase4_9_baramati_117_benchmark.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase4_9_baramati_117_benchmark.json) | [phase4_9_baramati_117_villages.csv](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase4_9_baramati_117_villages.csv) | [phase4_9_baramati_seams.csv](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase4_9_baramati_seams.csv)

---

## 1. Taluka-Wide Aggregate Metrics (`117 / 117` Villages)

| Domain | Metric | Total Across 117 Villages | Notes |
|---|---|---:|---|
| **Coverage** | Villages processed / failed | `117` / **`0`** | 100% taluka completion (`EPSG:32643`) |
| **Coverage** | Accepted `RAW_BHUNAKSHA` parcels | `51,922` | Plus `9` source self-intersection rejections (`= 51,931`) |
| **Coverage** | Total raw parcel area (UTM) | `123,509.2699 Ha` | `RAW_BHUNAKSHA` untouched (`0` `HUMAN_APPROVED`) |
| **Quality (4.3)** | Clean parcels (zero quality flags) | `11,807` | `22.74%` clean; `40,176` total quality flags |
| **Quality (4.3)** | `SUSPICIOUS_AREA_CHANGE` | `40,096` | Recorded 7/12 area vs GIS polygon area variance |
| **Quality (4.3)** | `EXTREMELY_SMALL_POLYGON` / `INVALID_OR_SPIKE_RING` / `SELF_INTERSECTION` | `52` / `19` / `9` | Zero auto-repair or deletion |
| **Planar Graph (4.4)** | Canonical vertices (`max_shift_m`) | `99,875` (`0.0 m`) | `99,438` junction vertices; `31` high-degree; `21` un-noded crossings |
| **Planar Graph (4.4)** | Unique edges (`shared` / `perimeter` / `dangling`) | `151,460` (`110,884` / `34,690` / `0`) | `1,422` disconnected components |
| **Planar Graph (4.4)** | Elementary planar faces (`OVERLAP` / `GAP`) | `53,007` (`262` / `1,050`) | `53,270` M:N `parcel_face_relationships` |
| **Adjacency (4.5)** | Adjacency pairs (`vertex_touch` / `near_miss` / `isolated`) | `116,335` (`6,331` / `3` / `243`) | Near-misses (`<=0.5 m`) never merged |
| **Topology (4.6)** | Enclosed gaps (`micro` / `sliver` / `large_uncovered`) | `1,050` (`8` / `19` / `682`) | Total enclosed void area = `12,557,335.89 m²` (`1,255.73 Ha`) |
| **Topology (4.6)** | Internal overlap pairs (`micro` / `parcel` / `duplicate`) | `258` (`28` / `3` / `227`) | Planar overlap footprint = `705,948.04 m²` (`70.595 Ha`) |
| **Slivers (4.6)** | Shards / Elongated Strips / Legitimate Small | `3` / `0` / `752` | Plus `1,104` component corridor separations |
| **Seams (4.7)** | Cross-village pairs (`<= 150 m`) / Segment rows | `307` / `12,924` | `200` clean (`499,019.41 m`), `13` overlap (`66.500343 Ha`), `21` gap, `32` corridor, `41` mismatched |

---

## 2. Runtime, Memory & Bottleneck Profiling

| Pipeline Stage | Aggregate Time (`117` Villages) | Share of Pass 1 | Notes & Measured Bottleneck |
|---|---:|---:|---|
| Raw geometry load (`load_village_raw_parcels`) | `9.318 s` | `1.0%` | Very fast WKB read + dynamic UTM verification |
| Geometry quality (`evaluate_village_geometry_quality`) | `24.219 s` | `2.5%` | Ring/spike/area checks across `51,922` parcels |
| Shared planar graph (`build_village_planar_graph`) | `370.464 s` | `38.0%` | Shapely `unary_union` + `polygonize` + covering-parcel STRtree lookup (**Compute Bottleneck #1**) |
| Parcel adjacency (`build_village_adjacency`) | `53.763 s` | `5.5%` | Edge/vertex/overlap graph classification |
| Topology & sliver detection | `25.744 s` | `2.6%` | `16.382 s` gaps/overlaps + `9.362 s` morphometrics |
| **PostGIS ORM Persistence (`persist_village_phase4_bundle`)** | **`487.301 s`** | **`50.0%`** | Per-row ORM object creation + WKT formatting across ~`465,000` rows (**I/O Bottleneck #2**) |
| **Pass 1 Total (117 villages)** | **`974.090 s`** | **`100%`** | Min `1.670 s`, Median `6.767 s`, P95 `18.880 s`, Max `24.646 s` (`Karhati`) |
| Seam analysis + Seam persistence (`307` pairs / `12,924` segs) | `11.512 s` + `16.224 s` | — | Total `27.736 s` |
| Pass 2 full 117-village idempotency verification | `491.313 s` | — | Compute + zero-write `reused_existing=True` verification across all `117` villages |
| Priority 10-village multi-format export & validation | `61.102 s` | — | `240 / 240` read-back checks passed across GPKG/GeoJSON/KML/KMZ/JSON/CSV |
| **Complete Script Wall Time** | **`1,555.353 s`** (`25m 57s`) | — | Peak RSS: **`979.44 MB`** (End RSS `757.91 MB`; Python `tracemalloc` peak **`303.67 MB`**) |

### Largest / Slowest Villages Observed

| Village | Parcels | Vertices | Edges | Graph (`s`) | Persist (`s`) | Total (`s`) |
|---|---:|---:|---:|---:|---:|---:|
| `Karhati` (`272500130317230000`) | `1,406` | `2,777` | `4,197` | `8.543` | `13.092` | `24.646` |
| `Morgaon` (`272500130317170000`) | `1,124` | `2,176` | `3,294` | `7.824` | `10.126` | `20.460` |
| `Kalkhairewadi` (`272500130317200000`) | `1,109` | `2,157` | `3,268` | `7.472` | `10.307` | `20.242` |
| `Parwadi` (`272500130317290000`) | `968` | `1,810` | `2,764` | `8.570` | `9.055` | `20.105` |
| `Malwadi` (`272500130317490000`) | `1,079` | `2,092` | `3,175` | `7.189` | `10.114` | `19.690` |

### Actionable Non-Intrusive Optimization Recommendations (For Future Scaling, Preserving Protected Algorithms)

1. **Replace ORM `add_all` + WKT Text with PostgreSQL `COPY` / SQLAlchemy Core Binary `WKB` Inserts (cuts `487.3 s` persistence by ~5–8x without changing a single math step):** Generating `ST_GeomFromWKB(...)` or binary `COPY` directly into `planar_vertices`, `planar_edges`, `parcel_face_relationships`, `parcel_adjacencies`, `geometry_quality_issues`, and `topology_issues` eliminates ~465,000 SQLAlchemy Python ORM instances & `WKTElement` strings per taluka run.
2. **Process-Pool Parallelism per Village Partition:** Because each village is 100% independent until seam stitching, running workers in parallel across CPU cores (`ProcessPoolExecutor`) cuts Pass 1 compute (`486 s`) + persistence cleanly while respecting per-village transaction isolation.
3. **Avoid Multi-Point `WKT` Serialization on Read-Back Export Validation:** Use `pyogrio` WKB streams natively when scaling KML/GeoJSON exports beyond calibration sets.

---

## 3. Priority Calibration & Conflict Village Export Results (`10 / 10` Passed `240 / 240` Checks)

All 10 priority bundles exported into `acis_v6/data/outputs/phase4_review/` passed `24 / 24` checks (`GPKG` `10` layers, `10` `GeoJSON` files, `KML`, `KMZ`, `JSON`, `CSV`, zero PII):

| Village | Parcels | Vertices | Edges | Adj Pairs | Internal Gaps | Internal Overlaps | Sliver Candidates | Seam Segs | Rejections | Read-Back |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `Pinglewasti` | `77` | `149` | `225` | `180` | `2` | `0` | `1` | `43` | `0` | `24 / 24 PASS` |
| `Malegaon_Khurd` | `222` | `404` | `614` | `435` | `1` | `1` | `4` | `208` | `0` | `24 / 24 PASS` |
| `Karhati` | `1,406` | `2,777` | `4,197` | `3,243` | `32` | `0` | `31` | `299` | `0` | `24 / 24 PASS` |
| `Jalgaon_KP` | `331` | `636` | `961` | `696` | `2` | `2` | `7` | `141` | `0` | `24 / 24 PASS` |
| `Sayambachiwadi` | `680` | `1,306` | `1,986` | `1,715` | `14` | `7` | `47` | `24` | `0` | `24 / 24 PASS` |
| `Late` | `147` | `266` | `399` | `250` | `0` | `1` | `0` | `161` | `0` | `24 / 24 PASS` |
| `Malwadi_Late` | `172` | `338` | `509` | `363` | `4` | `0` | `1` | `224` | `0` | `24 / 24 PASS` |
| `Karanje` | `301` | `583` | `877` | `598` | `1` | `1` | `3` | `203` | `0` | `24 / 24 PASS` |
| `Waghalwadi` | `206` | `389` | `588` | `417` | `4` | `0` | `1` | `162` | `0` | `24 / 24 PASS` |
| `Naroli` | `191` | `365` | `552` | `387` | `4` | `3` | `1` | `112` | `1` | `24 / 24 PASS` |
