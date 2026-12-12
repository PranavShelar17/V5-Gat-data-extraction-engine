# 04 — Alignment Algorithm Audit

This audit inspects `alignment_core.py` (1,747 lines), `bund_features.py` (406 lines), `05_run_all_baramati_117.py`, and the V5/V6 extensions.

---

## 1. Spatial Transformations Inventory

| Method | Implementation Location | How It Works | Strengths / Limitations |
|---|---|---|---|
| **Global Coarse Translation** | `alignment_core.py:1344-1360` (`stage4a_v4_corridor_tps`) | Grid search `[-145, +145] m` at `8 m` step, refined `±10 m` at `2 m` step maximizing `_score_v3_grid` | Fast; **Flaw:** hardcoded `(-24, +18)` quadratic penalty biases every village |
| **2-Pass Local Thin-Plate Spline (TPS)** | `alignment_core.py:1362-1471` (`_run_tps_pts`, `_batch_rbf_transform`) | Evaluates local shifts on `245 m` (`win_h=235 m`, `slim=65 m`, `smooth=1.2e6`) then `125 m` (`win_h=125 m`, `slim=26 m`, `smooth=1.8e5`) grids; fits `RBFInterpolator(kernel="thin_plate_spline")` | Smoothly handles broad warps; **Flaw:** no Jacobian/foldover check (only SVD `svs[1] > 100.0`); over-smooths sharp sheet seams |
| **Neighbor Anchor Constraint** | `alignment_core.py:1426-1434` & `05_run_all_baramati_117.py:155-217` | Matches 1-to-1 border Gat centroids from completed BFS neighbors; adds `3x` duplicated TPS knots (`anc_norm <= 160 m`) | Locks borders locally; **Flaw:** no confidence tiering in V4 (`HARD` vs `SOFT`), propagates upstream errors |
| **Shared-Topology Bund Snapping** | `alignment_core.py:579-782` (`stage4b_shared_topology_snap`) | Clusters vertices (`r=1.4 m`), densifies edges (`12 m`), runs 3-phase Sobel gradient ascent + sparse CSR Laplacian smoothing (`phases` at lines 1492-1496) | Prevents internal edge tearing during snap; **Flaw:** clamps narrow parcels, weakens junctions, straightens up to `5.0 m` |
| **V5 Multi-Model Selector** | `v5_alignment.py` (`stage5_constrained_ground_alignment`) & `v5_ground_matching.py` | Supports Translation, Similarity, Affine, Piecewise Affine (kNN), Regularized TPS + distortion guards | Honest distortion checks; **Flaw:** kNN piecewise affine had foldovers (`4` foldovers on `Pinglewasti` test); TPS fallback blocked when `max_disp_m=180` |
| **V6 Vertex-Graph Solver (Prototype)** | `v6_alignment_solver.py` | Operates on `SharedPlanarGraph.vertices`: Delaunay piecewise-affine + Huber/L1 spring mesh + `1.35x` junction boost | Tested on `Pinglewasti` (`overlaps=0, all_valid=True`); **Flaw:** damped back to `0 m` fine snap when narrow slivers touched |

---

## 2. Specific Code Issues, Line Numbers & V6 Treatment

### Issue 1 — Hardcoded Baramati Shift Prior (`VERIFIED`)
- **Location:** `alignment_core.py:1349` and `alignment_core.py:1358` (`stage4a_v4_corridor_tps`)
- **Code:** `scs_c -= 0.025 * ((dxs_c + 24.0) ** 2 + (dys_c - 18.0) ** 2) / 3600.0`
- **Problem:** Penalizes any village whose true BhuNaksha offset differs from `dx = -24 m, dy = +18 m` (e.g., `Pinglewasti` shifted `[+35, +45]` or `[+17, +37]`).
- **V6 Treatment:** Remove hardcoded prior completely; anchor coarse shift to village-specific OSM/road skeletons and GCPs centered at `(0, 0)` relative to that village's reference.

### Issue 2 — Anti-Pinch Clamp Blocks Narrow Roads & Strips (`VERIFIED`)
- **Location:** `alignment_core.py:701-715` (`stage4b_shared_topology_snap`)
- **Code:** `local_max_snap[i] = min(max_snap_m, max(1.8, opp_ratio * opp_d))` with `opp_ratio = 0.40` (line 1500).
- **Problem:** `opp_d` is distance to the nearest non-neighbor vertex (i.e. opposite side of a 10–15 m road or narrow strip). Movement is clamped to **4.0–6.0 m**, preventing narrow road corridors from translating 12–15 m to reach the paved asphalt.
- **V6 Treatment:** Decouple rigid translation of a corridor from differential width change (`<= 35%` relative edge/width constraint only).

### Issue 3 — Corner Junctions Weakened + Aggressive 5.0 m Straightening (`VERIFIED`)
- **Location:** `alignment_core.py:730` and `alignment_core.py:746-757` (`stage4b_shared_topology_snap`)
- **Code:** `img_force[is_junction] *= 0.70` and `if max_dev <= straight_tol_m: simp_chains[ekey] = np.array([p0, p1])` (`straight_tol_m = 5.0` at line 1501).
- **Problem:** Straight edge segments suffer from aperture/sliding ambiguity, whereas 3-way/4-way corners (`is_junction`) uniquely lock both X and Y. Weakening corners by 30% and then snapping straight chords up to `5.0 m` deviation locks edges to shifted corner positions.
- **V6 Treatment:** Boost junction attraction (`1.2x–1.5x`) when supported by detected intersections and tighten `straight_tol_m` to `1.0–1.5 m` after junction convergence.

### Issue 4 — Heavy L2 TPS Smoothing & Artificial Local Cap (`VERIFIED`)
- **Location:** `alignment_core.py:1455-1470` (`stage4a_v4_corridor_tps`)
- **Code:** Pass 1 `gstep=245.0, slim=65.0, smooth=1.2e6`; Pass 2 `gstep=125.0, slim=26.0, smooth=1.8e5`.
- **Problem:** Heavy quadratic (L2) TPS smoothing blurs sharp displacement discontinuities across old survey-sheet boundaries, while `slim=26.0` caps local correction even where real survey warps exceed 40–60 m.
- **V6 Treatment:** Replace with Delaunay piecewise-affine anchored to GCPs + Huber/L1 spring-mesh regularization preserving rigid parcel interiors across sheet seams.

### Issue 5 — WMS Raster Dilation Inflation (`VERIFIED`)
- **Location:** `alignment_core.py:370-379` (`recover_missing_wms_polygons`)
- **Code:** `pad_dil = cv2.dilate(pad_c, kernel3, iterations=1)` followed by `cv2.findContours`.
- **Problem:** Dilating every connected component by a `3×3` kernel before contour extraction expands roads, canals, and split Gats by ~1–2 px (~2–4 m) outward and creates overlap slivers against `SQLITE_GAT` vectors.
- **V6 Treatment:** Extract corridors via morphological thinning + distance transform without dilation, and node all linework in raw space (`unary_union` + `polygonize`) before alignment.

### Issue 6 — Destructive Overlap Clipping (`VERIFIED`)
- **Location:** `alignment_core.py:1505-1552` (`resolve_locked_overlaps`)
- **Code:** `diff = p.difference(locked_union)` trims overlapping regions (`trimmed_m2`).
- **Problem:** Removed **533.53 Ha** across Baramati (`Baramati_117_AI_Alignment_Audit.csv`) and caused 9 villages to lose **3.03% to 7.25%** of their total area (`VERIFIED`).
- **V6 Treatment:** Eliminate post-alignment clipping completely; optimize shared inter-village seam vertices jointly via sparse least squares (`lsqr`).

### Issue 7 — Self-Referential Evaluation Metric (`VERIFIED`)
- **Location:** `05_run_all_baramati_117.py:313-317` & `alignment_core.py:460-467` (`eval_score`)
- **Problem:** `eval_score` evaluates `final_utm` on `np.maximum(p_bund, 0.95 * c_wall)`, the exact same field used to optimize TPS and Laplacian snapping.
- **V6 Treatment:** Separate alignment optimization from independent ground-truth validation (held-out survey/GCP points, never seen during fitting).
