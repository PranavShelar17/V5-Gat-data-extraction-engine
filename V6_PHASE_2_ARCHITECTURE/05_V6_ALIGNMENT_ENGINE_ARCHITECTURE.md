# 05 — V6 Alignment Engine Architecture

## 1. Critical Assessment of Current V6 Prototype (`v6_alignment_solver.py`)

`v6_alignment_solver.py` introduced three major structural advances over V4/V5:
1. Operates directly on `SharedPlanarGraph.vertices` (`(N, 2)` UTM) so shared edges move identically.
2. Removes `alignment_core.py:1349`'s hardcoded `(-24, +18)` Baramati prior.
3. Boosts 3-way/4-way corner junctions (`1.35x`) and decouples rigid corridor translation from relative width pinching (`max_rel_width_change = 0.35`).

**Critical Gaps Found in Code Inspection (`CONFIRMED`):**
- **Fine Snap Collapse (`v6_alignment_solver.py:441`):** Because 11 narrow polygons overlapped during `huber_elastic_vertex_snap` on `Pinglewasti`, `if bad_faces: V = V0.copy()` reverted the fine snap to `0.0 m`.
- **No Post-Snap Straight-Edge Simplification:** Corner alignment without edge simplification (`1.0–1.5 m`) leaves zig-zag artifacts on edges densified prior to snapping.
- **Delaunay Convex-Hull Boundary Risk:** In `Malegaon_Khurd` holdout testing (`task-424`), `8` gridded centroid GCPs only reduced median error to `33.6–36.2 m` because manual `final_gat_mmkh.kmz` exhibits sharp `±60–90 m` sheet-level variation not captured by 8 centroids alone.

---

## 2. Adaptive Transformation Selection Matrix

The V6 Alignment Engine selects the transformation strategy per village/block based on **GCP availability** and **distortion diagnostics** (`never` forcing TPS when sparse controls fail):

| Condition | Selected Strategy | Governing Constraints |
|---|---|---|
| **0 Verified GCPs, Strong Macro Roads/Canals** | Global Macro Shift (OSM/Road Chamfer) + Huber/L1 Local Corridor RBF (`v6`) | Shift centered at macro optimum (`no (-24,+18) prior`); flag village `VISUALLY_ALIGNED` or `NEEDS_REVIEW` (never `VERIFIED`) |
| **3–5 Spread-Out GCPs (Low Non-Linearity)** | Weighted Similarity or 6-DOF Affine + Tight Local Snap (`<= 10 m`) | Scale `∈ [0.92, 1.08]`, det(A) `∈ [0.85, 1.15]`, check residual on `validate` split |
| **>= 6 Perimeter + Interior GCPs (High Sheet Warp)** | **Stage A:** Delaunay Piecewise-Affine (similarity fallback outside convex hull) → **Stage B:** Multi-Date Corridor RBF → **Stage C:** Huber Elastic Vertex Snap | Hard GCPs pinned within measurement uncertainty (`<= 2 m`); Huber delta `= 6–8 m` allows sharp breaks at survey-sheet seams |
| **Insufficient Evidence / High Conflict** | Preserve `PLANAR_RAW` geometry; flag `UNRESOLVED` / `NEEDS_REVIEW` | Zero fabricated shifts; route to human review queue |

---

## 3. Multi-Term Objective & Hard Mathematical Quality Gates

Alignment minimizes the vertex-graph energy:
$$E(V) = \lambda_{\text{gcp}} E_{\text{gcp}}(V) + \lambda_{\text{seam}} E_{\text{seam}}(V) + \lambda_{\text{evid}} E_{\text{evidence}}(V) + \lambda_{\text{huber}} \sum_{(u,v)\in \mathcal{E}} \rho_{\delta}(\Delta d_{uv}) + \lambda_{\text{area}} E_{\text{area}}(V)$$
where $\rho_{\delta}$ is the Huber loss enabling rigid parcel interiors while accommodating survey-sheet discontinuities.

**Mandatory Distortion & Safety Gates (Reject / Damp if Violated):**
1. **Jacobian / Inversion Check:** Every face triangle / polygon signed area must retain positive orientation (`0` foldovers).
2. **Edge-Length / Width Guard:** Individual edge stretch/compression bounded (`<= 35%` relative to `PLANAR_RAW`) to prevent narrow road/canal collapse.
3. **Parcel Area Guard:** Per-Gat area change flagged at `> ±5%`, village area change gated at `<= ±1.5%` (unless explained by verified GCP warp).
4. **Diffeomorphic Step Damping (Fixing `v6_alignment_solver.py:441`):** Replace `if bad_faces: V = V0.copy()` with **per-step line-search / local edge-barrier repulsion** during the gradient iterations (computing distance to non-incident edges before applying `V += step`) so vertices *cannot* cross adjacent faces, allowing `huber_elastic_vertex_snap` to keep valid snapping (`> 0 m`) without ever collapsing!
5. **Post-Convergence Edge Straightening:** Simplify non-curved agricultural edges (`straight_tol_m = 1.25 m`) *after* corner junctions (`is_junction`) converge, keeping road/canal curves intact.
