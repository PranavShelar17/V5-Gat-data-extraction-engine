# 02 — Current V6 Implementation & Experiment Review

## 1. GitHub & Local Repository Verification (`CONFIRMED`)

- **Repository:** `https://github.com/PranavShelar17/V5-Gat-data-extraction-engine.git` (remote `v5`)
- **Current Branch:** `main` tracking `v5/main`
- **Latest Commit:** `27fae0a` (`27fae0a803c52f830b993a7d994bdd648f590deb` — *"feat: SoilPilot V6 shared-arc planar graph, multi-date persistence, and vertex solver"*)
- **Previous Commits:** `90f8ae9` (V5 Ground-to-Gat engine) → `1c4c137` (`origin/main` initial Pune District commit)
- **Commit `27fae0a` Diff Stats:** `9 files changed, 2,027 insertions(+)`:
  - `.gitignore` (`+1`)
  - `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/v6_planar_graph.py` (`489` lines)
  - `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/v6_ground_anchors.py` (`361` lines)
  - `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/v6_multidate_edges.py` (`188` lines)
  - `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/v6_alignment_solver.py` (`501` lines)
  - `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/v6_pipeline_single.py` (`183` lines)
  - `outputs/v6_single_village_review/Pinglewasti/Pinglewasti_V6_Aligned.kml` (`90` lines, `88` Placemarks)
  - `outputs/v6_single_village_review/Pinglewasti/Pinglewasti_Original_vs_V6_Comparison.kml` (`177` lines, `176` Placemarks across 2 folders)
  - `outputs/v6_single_village_review/Pinglewasti/Pinglewasti_V6_Audit.json` (`37` lines)
- **Working Tree Status:** Only untracked directory `?? V6_PHASE_1_AUDIT/`; zero uncommitted modifications to any tracked files.

---

## 2. Detailed Inspection of the Five V6 Modules

### A. `v6_planar_graph.py` (489 lines)
- **Functions & Classes:** `zhang_suen_thinning`, `extract_clean_wms_polygons_v6`, `SharedPlanarGraph` (dataclass), `_snap_wms_endpoints_to_sqlite`, `build_raw_planar_graph`, `graph_to_utm_polygons`, `load_clean_mmkh_benchmark`.
- **What Works (`CONFIRMED`):**
  - `build_raw_planar_graph` snaps WMS endpoints to SQLite edges (`snap_wms_tol_m=4.5 m`), runs `unary_union` + `polygonize`, re-attaches `gat_no`/owners via `representative_point()`, filters `< 40 m²` & micro-slivers (`area < 150 m² & thinness < 0.10`), and builds shared vertex arrays (`vertices`, `orig_vertices`, `junction_mask`, `neighbor_indices`, `corridor_vertex_mask`).
  - `load_clean_mmkh_benchmark` repairs `final_gat_mmkh.kmz` (`215` unique valid Gats, `7` duplicate Gats resolved, `Gat 62` `248.39 m` outlier isolated).
- **Limitations (`CONFIRMED`):**
  - `extract_clean_wms_polygons_v6` (no `cv2.dilate`) is implemented at lines 70–145 **but is NOT called by `v6_pipeline_single.py`** (`v6_pipeline_single.py:52` still calls V4's `recover_missing_wms_polygons` from `alignment_core.py`!).
  - Skipping unowned gap slivers (`if best_rec is None: continue` at line 297) leaves `70–87` `interior_gaps` instead of absorbing slivers cleanly.
  - `vertex_tol_m=0.25` can slightly perturb narrow edges during canonical clustering.

### B. `v6_ground_anchors.py` (361 lines)
- **Functions:** `fetch_osm_macro_infrastructure`, `fetch_road_overlay_lines_utm`, `compute_macro_corridor_anchors`.
- **What Works (`CONFIRMED`):** Disk caching in `data_cache/osm/` and `data_cache/tiles_roads/`; truncated Chamfer grid search (`±130 m`) aligning BhuNaksha corridor vertices to road vectors without any hardcoded Baramati prior.
- **Limitations (`CONFIRMED`):**
  - Overpass API servers timed out (`502` / `20 s` timeout in `task-386`) and ESRI World Transportation (`et`) returned empty/zero extracted lines on rural `Pinglewasti` (`macro_road_lines: 0, macro_coarse_shift: [0.0, 0.0]` in `Pinglewasti_V6_Audit.json`).
  - `fetch_osm_macro_infrastructure` is not called by `v6_pipeline_single.py`.
  - Needs an offline OSM `.osm.pbf` extract + manual/RTK GCP ingestion to be reliable.

### C. `v6_multidate_edges.py` (188 lines)
- **Functions:** `_fetch_esri_tile`, `download_esri_patch_matching`, `compute_structural_edge_and_shadow_mask`, `resample_patch_to_target`, `build_multidate_persistent_fields`.
- **What Works (`CONFIRMED`):** Downloads & caches ESRI World Imagery at `z <= 18`, affine-resamples to Google `z19` pixel grids (`resample_patch_to_target`), computes geometric-mean edge persistence (`sqrt(e_google * e_esri)`), and masks ExG + low-luminance tree-canopy shadows (`shadow_masked_pct = 3.4%` on `Pinglewasti`, `15.05%` on `Malegaon_Khurd`).
- **Limitations (`CONFIRMED`):** Only uses 2 imagery sources (Google + ESRI) without verified capture timestamps, and still blends with V4's single-date MLP (`0.55 * p_bund_v4 + 0.45 * persist_edge`).

### D. `v6_alignment_solver.py` (501 lines)
- **Functions:** `delaunay_piecewise_affine_warp`, `solve_v6_coarse_shift`, `solve_v6_local_corridor_warp`, `huber_elastic_vertex_snap`, `stage6_align_planar_graph`.
- **What Works (`CONFIRMED`):**
  - Removes hardcoded `(-24, +18)` prior (`solve_v6_coarse_shift` centers mild penalty at village's own macro center `(cx, cy)`).
  - Decouples narrow-strip translation from width pinching (`max_rel_width_change = 0.35`, lines 373–385).
  - Boosts 3-way/4-way corner junctions by `1.35x` (`junction_boost = 1.35`, line 292).
  - Runs 2-pass local corridor+water+bund RBF warp (`203` nodes on `Pinglewasti`) directly on `SharedPlanarGraph.vertices` with continuous `alpha` damping.
- **Limitations (`CONFIRMED`):**
  - In `huber_elastic_vertex_snap` (line 441), if any face overlaps after 5 attenuation steps (`if bad_faces: V = V0.copy()`), it **reverts the entire fine Huber snap back to `0.0 m`** (`mean_snap_m: 0.0, max_snap_m: 0.0, reverted_overlap_faces: 11` in `Pinglewasti_V6_Audit.json`!).
  - Does not enforce post-convergence `1.0–1.5 m` straight-edge simplification on `SharedPlanarGraph`.
  - No inter-village seam solving (single-village only).

### E. `v6_pipeline_single.py` (183 lines)
- **Function:** `run_v6_single_village(vname_en)`.
- **Limitations (`CONFIRMED`):** Single-village prototype only; does not update SQLite/PostGIS or `.json.gz` checkpoints; calls V4's `recover_missing_wms_polygons` instead of V6's `extract_clean_wms_polygons_v6`; does not integrate `v5_validation.py` independent accuracy reporting.

---

## 3. Reconstruction of Pinglewasti Experiments (`task-477` to `task-508`) & Status Classification

| Task ID | Verified Log Outcome | Status Classification |
|---|---|---|
| `task-477` | `overlaps=8, all_valid=False, area_change=+4.501%, mean_snap=0.503 m` (`18` reverted faces tore shared boundaries) | **Experimentally Tested (Superseded)** |
| `task-483` | `overlaps=12, all_valid=False, area_change=+2.179%` (per-face reset still tore adjacent faces) | **Experimentally Tested (Superseded)** |
| `task-489` | `overlaps=0, all_valid=True, area_change=0.0%, mean_snap=0.0 m` (global `alpha` damped fine snap to `0` due to 16 tiny slivers) | **Experimentally Tested (Superseded)** |
| `task-493` | Diagnostic identified 16 raw SQLite/WMS micro-slivers (`4.18–60.81 m²`) | **Confirmed Diagnostic** |
| `task-498` | Micro-slivers filtered (`104 → 88` faces), `overlaps=0, all_valid=True, area_change=+0.183%, coarse_shift=[35.0, 45.0]`, fine snap still `0.0 m` | **Experimentally Tested (Superseded)** |
| `task-503` | 2-ring neighbor attenuation achieved `mean_snap=0.38 m, max_snap=5.203 m`, **but** left `overlaps=7, all_valid=False` | **Experimentally Tested (Superseded)** |
| `task-508` | Added `if bad_faces: V = V0.copy()`, matching **`27fae0a` on GitHub**: `overlaps=0, all_valid=True, area_change=+0.183%, coarse_shift=[35.0, 45.0], local_warp_nodes=203, mean_snap=0.0 m, interior_gaps=87` | **Confirmed Implementation (Current `27fae0a`)** |

---

## 4. Critical Assessment of the Pinglewasti Result (`coarse_shift = [35.0, 45.0]`)

1. **Zero Overlaps ≠ Positional Accuracy:** `Pinglewasti_V6_Aligned.kml` achieves `all_valid=True` and `overlaps=0` because `SharedPlanarGraph` + rollback prevents self-intersections. However, `Pinglewasti` has **0 independent GCPs**.
2. **Evidence Supporting `[35.0, 45.0]` + `203`-Node RBF:** Supported *solely* by multi-date edge correlation (`mean_persistent_edge = 0.2793`, `macro_road_lines = 0`). Because `macro_road_lines = 0`, `[35.0, 45.0]` was chosen unconstrained against Google+ESRI edge/ribbon grids (`solve_v6_coarse_shift`), and `huber_elastic_vertex_snap` reverted to `0.0 m` leaving `interior_gaps = 87`.
3. **Visual Inspection Evidence:** Previous user screenshots showed the bottom diagonal road aligned well, while the eastern winding nalla/stream and *Sirshane* fork retained ~15–30 m local discrepancies—confirming that **visual/multi-date alignment without GCP anchors or working macro-anchors cannot certify positional accuracy**.
4. **Architecture Requirement:** V6 must separate `geometry_validity` (`100%`), `topology_consistency` (`0` overlaps/gaps), and `positional_accuracy` (measured *only* against held-out independent GCPs), labeling `Pinglewasti` `VISUALLY_ALIGNED` (not `VERIFIED`) until independent ground controls confirm `[35.0, 45.0]` and local warps.
