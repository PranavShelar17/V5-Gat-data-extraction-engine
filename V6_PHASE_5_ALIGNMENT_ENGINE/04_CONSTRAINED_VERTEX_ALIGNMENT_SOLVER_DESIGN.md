# 04 — Constrained Vertex-Graph Alignment Solver Design (`CANDIDATE_ALIGNED`)

**Input Source:** `acis_v6` Phase 4 `PLANAR_RAW` graph (`planar_vertices`, `planar_edges`, `parcel_face_relationships`, `village_seams`)  
**Output Stage:** `CANDIDATE_ALIGNED` (strictly isolated from `RAW_BHUNAKSHA` and never auto-promoted to `HUMAN_APPROVED`)

---

## 1. Core Architectural Guarantees (Inherited from Phase 4 Baseline)

1. **Deform Canonical Vertices Once, Never Independent Polygons:** Operating directly on `(N, 2)` `PLANAR_RAW` vertices guarantees that shared internal boundaries move identically across neighbors—making new internal overlaps (`9,442` in V5) and destructive clipping (`-7.25%` loss in `Malwadi_Late`) structurally impossible.
2. **Conflict Quarantine Before Any Optimization:**
   - **`227` raw internal duplicate coverage pairs (`Dorlewadi` `12.65 Ha`, `Pandare` `10.75 Ha`, `Undawadi_KP` `9.27 Ha`)** and **`13` raw border overlap conflicts (`66.500343 Ha`, led by `Karhati <-> Jalgaon_Supe` `15.8225 Ha` and `Sayambachiwadi` cluster)** MUST remain masked out from automatic seam merging (`CONFLICT_FLAGGED`) until 7/12 tax records are arbitrated.
   - **`9` SQLite `Ring Self-intersection` records** stay excluded in `ingestion_rejections` rather than silently repaired.

---

## 2. Adaptive Multi-Stage Alignment Pipeline (`app/alignment/vertex_solver.py`)

```mermaid
flowchart TD
    A["Load PLANAR_RAW Graph + GCP Splits (FIT/VAL) + Evidence"] --> B{"Check FIT/VAL GCPs & Macro Anchors"}
    B -->|"0 GCPs + Road/Corridor Evidence"| C["Stage A1: Macro Chamfer Shift + Local Corridor RBF (Tag: VISUALLY_ALIGNED)"]
    B -->|"3-5 Low-Warp GCPs"| D["Stage A2: Weighted Similarity / Regularized Affine"]
    B -->|">= 6 Spread Perimeter+Interior GCPs"| E["Stage A3: Delaunay Piecewise-Affine (kNN Extrap Guard) + Sheet Huber"]
    B -->|"Insufficient Evidence / Conflict"| F["Freeze PLANAR_RAW (Tag: UNRESOLVED)"]
    C --> G["Stage B: Diffeomorphic Barrier-Guarded Huber Elastic Snap (Junction 1.35x)"]
    D --> G
    E --> G
    G --> H["Stage C: Post-Convergence Edge Straightening (1.25 m) + Topology Guard"]
    H --> I["Score Against Held-Out AUDIT GCPs -> Persist CANDIDATE_ALIGNED"]
```

### Key Fixes Over `v6_alignment_solver.py`

1. **Fixing Fine-Snap `0.0 m` Collapse (`v6_alignment_solver.py:441`):**
   - Replace post-hoc rollback (`if bad_faces: V = V0.copy()`) with **per-iteration diffeomorphic step line-search + edge-proximity barrier**: before applying velocity step `alpha * step`, bisect `alpha ∈ {1.0, 0.5, 0.25, 0.125}` per vertex-neighborhood cluster so no face area becomes non-positive (`signed_area > 0`) and no vertex crosses an adjacent edge.
2. **Delaunay Convex-Hull Guard:**
   - Reject degenerate needle triangles (`min_angle < 10 deg`); smoothly blend outer-hull extrapolations using inverse-distance kNN rigid/affine shift rather than wild barycentric extrapolation.
3. **Hard vs Soft Weight Separation & Huber Smoothness:**
   - `HARD` (`RTK_GNSS` / `SURVEY_RECORD`) residuals clamped within reported `horizontal_accuracy_m`.
   - Huber regularization (`delta = 6.0 m`) on internal graph edges keeps parcels internally rigid (`<= ±5%` Gat area distortion, `<= ±1.5%` village drift) while permitting step discontinuities across survey-sheet seams.
4. **Decoupled Road/Canal Width Clamp & Post-Snap Straightening:**
   - Allow both sides of narrow corridor strips (`10–15 m`) to translate jointly while bounding differential width change within `±35%`.
   - Apply `1.25 m` Douglas-Peucker straightening on non-corridor edges *only after* 3-way/4-way corner junctions have converged.
5. **Global Seam Solver Readiness (Phase 5.6 / 6 Bridge):**
   - Expose regional `scipy.sparse.linalg.lsqr` interface binding verified seam vertices `(V_A, V_B)` on `200` clean `CONSISTENT_SHARED_EDGE` seams (`499,019.41 m`) while leaving `CONFLICT_FLAGGED` seams cleanly unmerged.
