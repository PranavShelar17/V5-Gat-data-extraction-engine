# 10 — Module 10: Performance, Benchmarking & Scalability Plan

**Target Scope:** `117` Baramati villages (`51,922` raw parcels), scalable to `35+` Maharashtra districts (`10M+` parcels)  
**Host Hardware Verified:** Windows 11 Pro, `31.69 GB` RAM (`~17 GB` free), Docker PostGIS `16.4`, `300.46 GB` free disk

---

## 1. Architectural Guardrails for State-Scale Execution

1. **Streaming Village-by-Village Execution (`Zero Statewide In-Memory Loads`):**
   - Never call `SELECT * FROM parcel_geometry_versions` globally. Process strictly one village transaction at a time (`max ~1,406` parcels in `Karhati`, `< 15 MB` RAM peak per worker), and process cross-village seams strictly pairwise via bounding-box / `ST_DWithin` PostGIS queries (`262` touching + buffered neighbor pairs).
2. **Spatial Indexing (`STRtree` + PostGIS `GIST`):**
   - All in-memory overlap, face-matching, and border-proximity checks use C-backed `Shapely 2.2` `STRtree` (`O(n log n)`).
   - Database lookups hit partial `GIST` indexes (`ix_geom_versions_current_utm`) and indexed `village_id` B-trees.
3. **Deterministic Processing & Restartable Runs:**
   - Every village sort order, coordinate rounding (`1e-6 m` key hashing only), `STRtree` traversal, and edge ID ordering is strictly deterministic across repeated runs.
   - `planar_graph_runs.status` (`RUNNING`, `SUCCEEDED`, `FAILED`) enables resuming interrupted 117-village runs without recomputing succeeded villages (or clean replacement by `run_id`).

---

## 2. Benchmark Progression Plan (Before Taluka-Wide Execution)

Phase 4 algorithms must be benchmarked cleanly on **3 calibration villages** covering Baramati's size spectrum before executing all `117`:
1. **Small Clean Village:** `Pinglewasti` (`77` parcels, `0` raw overlaps) — baseline speed & memory.
2. **Medium Benchmark + Overlaps:** `Malegaon_Khurd` (`222` parcels, `1` raw `1,891.41 m²` overlap) — overlap & adjacency check.
3. **Heavy Density + Seam Conflict Stress Test:** `Karhati` (`1,406` parcels, largest Baramati village, `15.8225 Ha` raw border overlap with `Jalgaon_Supe`) + `Sayambachiwadi` (`6` raw inter-village overlaps) — ensures `<= 3–10 s` runtime per dense village (`< 10 minutes` total for all `117` villages!).
