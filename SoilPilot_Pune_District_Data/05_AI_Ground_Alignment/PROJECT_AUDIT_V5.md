# SoilPilot V5 — Complete Project Audit & Upgrade Plan

**Date:** 2026-12-10  
**Scope:** `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/` and Baramati Taluka (117 villages, 58,398 exported polygons)

---

## 1. Existing Architecture & Processing Flow (V4)

### 1.1 Environment & Dependencies
- **Python:** `3.11.9` in `05_AI_Ground_Alignment/.venv/Scripts/python.exe`
- **Installed packages:** `cv2 5.1.0`, `numpy 2.4.6`, `scipy 1.17.1`, `shapely 2.2.0`, `pyproj 3.7.2`, `requests 2.34.2`, `PIL 13.0.0`
- **Not installed:** `osgeo` (GDAL), `fiona`, `geopandas` — GeoPackage (`GPKG`) export in `06_package_master_deliverables.py` is implemented directly via `sqlite3` + WKB/GPKG binary headers.

### 1.2 Core Execution & Data Flow
1. **Input Database (`soilpilot_cadastral.sqlite`):**
   - `districts` (1), `talukas` (13), `villages` (1,903), `fields` (85,386), `field_owners` (364,113), `extraction_logs` (667), `village_extraction_progress` (1,903).
2. **Batch Orchestrator (`05_run_all_baramati_117.py`):**
   - Builds village adjacency from SQLite bounding boxes (`pad_deg = 0.012`) and orders all 117 Baramati villages via BFS (`_compute_bfs_and_neighbors`) rooted at `Malegaon_Khurd` (`272500130317870000`, benchmarked from `final_gat_mmkh.kmz`).
   - For each village (`process_village`):
     - **Step A (`recover_missing_wms_polygons`):** Queries live BhuNaksha WMS mosaic tiles and recovers missing split Gats (`SPLIT_GAT_RECOVERED`) and unnumbered road/canal/public parcels (`UNNUMBERED_WMS_PARCEL`).
     - **Step B (`download_satellite_patch` + `predict_v3_fields_numpy`):** Downloads Google Satellite tiles (`z19` if span ≤ 4,200 m, else `z18`), builds a 240 m buffered ROI mask (`build_village_roi_mask`), and runs `bund_detector_v4_numpy.npz` (a 3-layer NumPy MLP `24 -> 96 -> 48 -> 1` over 24 hand-crafted pixel features) plus heuristic edge/ribbon/water channels to produce `(p_bund, c_wall, c_int, c_wat)`.
     - **Step C (`stage4a_v4_corridor_tps` + `stage4b_v4_straight_snap` + `resolve_locked_overlaps`):** Applies global shift + 2-pass Thin-Plate Spline (`RBFInterpolator`) guided by bunds/corridors and `_build_locked_neighbor_constraints`, snaps shared edges onto bunds via sparse-Laplacian straight-edge snapping (`stage4b_shared_topology_snap`), and clips overlaps against locked neighbor polygons (`p.difference(locked_union)`).
     - **Step D (`export_village_outputs`):** Validates/repairs polygons with `make_valid`, computes `eval_score` before/after, writes `<Village>.kml` + `<Village>.json.gz` checkpoints, and updates `Baramati_117_AI_Alignment_Audit.csv`.
3. **Packaging & Per-Gat Export:**
   - `06_package_master_deliverables.py`: Compiles all 117 `.json.gz` checkpoints into Master KML, Master KMZ, Master OGC GeoPackage (`baramati_gat_boundaries`), village KMLs, and audit CSV.
   - `07_export_per_gat_kmls.py`: Exports 117 village folders with `00_Gat_Holder_List.csv`, 51,924 individual `Gat_<no>.kml` files, 5,084 public/road/river KMLs, and `00_Baramati_All_Landholders.csv`.

### 1.3 Baseline Verification (Small Test Area)
Running `05_run_all_baramati_117.py --villages Malegaon_Khurd Pinglewasti --force` prior to any V5 changes:
- `Malegaon_Khurd`: 242 polygons (`+0S, +17P`), `0.2s`
- `Pinglewasti`: 86 polygons (`+2S, +7P`), `cov=95.09% -> 99.53%`, `gain=+9.6%`, `anc=183`, `trim=4.27 Ha`, `z19`, `66.2s`

---

## 2. Current Strengths
- **End-to-end resumable pipeline:** 117/117 villages run cleanly with `.json.gz` checkpointing and zero-crash OGC polygon repair.
- **Shared-vertex canonical graph (`stage4b_shared_topology_snap`):** Clusters nearby vertices (`r=1.4 m`) and densifies shared edges once using a sparse CSR Laplacian matrix, preventing internal parcel tears during snapping.
- **Memory-safe tiled inference:** Horizontal stripe processing (`stripe_h=1024`, `halo=32`) with ROI masking keeps RAM bounded on large `z19` villages.
- **Preserved 7/12 ownership linkage:** SQLite holder metadata (`field_owners`) is preserved through packaging and per-Gat KML exports.

---

## 3. Technical Weaknesses, Risks & Gaps

### 3.1 Self-Referential Accuracy Validation (Critical)
- `eval_score` evaluates alignment using `np.maximum(p_bund, 0.95 * c_wall)`, which is the **exact same raster field** used to optimize `stage4a_v4_corridor_tps` and `stage4b_v4_straight_snap`.
- There is no held-out independent validation set, no per-Gat positional error metrics (mean, median, p95, max, Hausdorff), and no distinction between `VERIFIED` (independent ground evidence) and `VISUALLY_ALIGNED` (imagery-only).

### 3.2 Unconstrained Sequential BFS Locking & Destructive Overlap Trimming
- `_build_locked_neighbor_constraints` treats all finished V4 neighbors as hard locks regardless of local evidence quality. Upstream boundary errors can propagate into downstream villages.
- `resolve_locked_overlaps` clips overlapping areas (`p.difference(locked_union)`), which trimmed **533.53 Ha** across Baramati — silently reducing parcel area to force a zero-overlap metric without joint seam reconciliation.

### 3.3 Missing Distortion & Foldover Protections
- `stage4a_v4_corridor_tps` only checks SVD singular values (`svs[1] > 100.0`) for collinearity; it does **not** check Jacobian determinants, triangle foldovers, polygon inversions, excessive local stretch, or area-change thresholds, and does not compare simpler candidate transforms (translation, similarity, affine, piecewise affine) against TPS on held-out validation points.

### 3.4 No Per-Gat Alignment Evaluation or Provenance
- Alignment and audit metrics are only aggregated at the **village** level. Individual Gats lack per-Gat original vs. corrected area, displacement, transformation method, evidence sources, and validation status (`VERIFIED` / `VISUALLY_ALIGNED` / `NEEDS_REVIEW` / `UNRESOLVED`).

### 3.5 WMS Recovery Provenance & Model Limitations
- `recover_missing_wms_polygons` mixes raster-extracted polygons with authoritative SQLite vectors without explicit source/confidence provenance in the audit.
- `bund_detector_v4_numpy.npz` is trained on single-date Google Satellite RGB patches; `c_wall`, `c_int`, and `c_wat` are heuristic channels in `bund_features.py` rather than independently trained/validated heads, and imagery dates are not tracked.

### 3.6 Checkpointing & Legacy Code Clutter
- `.json.gz` checkpoints only check `method == V4_METHOD`; they do not record model hash, source DB/file hash, transformation parameters, control point IDs, or rollback snapshots.
- Legacy scripts (`03_align_ambi_budruk.py`, `04a_*`, `04b_*`, `05b_*`, diagnostic `check_*`) remain in `05_AI_Ground_Alignment/` — keep them untouched for reference, and build V5 modules cleanly alongside them.

---

## 4. Recommended V5 Architecture & Implementation Plan

1. **Phase 3 — Independent Validation (`v5_validation.py`):** Separate fitting vs. validation control points; compute mean/median/p95/max positional error, boundary Hausdorff distance, area-change %, validity, overlaps, gaps, foldovers; assign `VERIFIED` / `VISUALLY_ALIGNED` / `NEEDS_REVIEW` / `UNRESOLVED` honestly (never `VERIFIED` from neural confidence alone).
2. **Phase 4 — Confidence-Based BFS & Global Seam Reconciliation (`v5_seam_network.py`):** Tier neighbor constraints into `HARD`, `SOFT`, and `UNCERTAIN` with seam confidence, provenance, and max permitted displacement; add post-BFS global seam reconciliation that jointly optimizes shared borders and reconstructs both sides from the same seam.
3. **Phase 5 — Constrained Ground Alignment (`stage5_constrained_ground_alignment`):** Compare Global Translation, Similarity, Affine, Piecewise Affine, and Regularized TPS on held-out validation points; enforce Jacobian/foldover/area-change/displacement guards and multi-term objective `E = λ1 E_ref + λ2 E_bund + λ3 E_seam + λ4 E_shape + λ5 E_dist`.
4. **Phase 6 — Individual Gat Alignment & Shared-Edge Network (`align_individual_gat`):** Evaluate every Gat individually on a common planar boundary network so shared edges are corrected once and reused identically by adjacent Gats.
5. **Phase 7 — Topology & WMS Provenance:** Replace destructive overlap-clipping with topology-preserving shared-edge reconstruction, gap/overlap/self-intersection/orientation checks, and explicit WMS vs. SQLite provenance/confidence tracking.
6. **Phase 8 — V5 Checkpointing, Reporting & Visual Layers:** Upgrade `.json.gz` checkpoints (hashes, params, rollback), expand `Baramati_117_AI_Alignment_Audit.csv` with all required V5 fields, and generate Gat-level, seam, distortion, unresolved, and visual comparison outputs while preserving `06_package_master_deliverables.py` and `07_export_per_gat_kmls.py` compatibility.
7. **Phases 9–10 — Staged Testing & Full 117-Village Run:** Validate on `Malegaon_Khurd`, neighboring villages, and difficult villages before running all 117 villages.
