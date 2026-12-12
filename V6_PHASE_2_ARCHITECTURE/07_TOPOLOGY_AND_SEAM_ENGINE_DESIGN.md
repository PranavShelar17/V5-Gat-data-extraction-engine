# 07 — Planar Graph, Topology & Cross-Village Seam Engine Design

## 1. Raw-Space Shared-Arc Planar Graph (Layer 6)

Building on `v6_planar_graph.py` (`SharedPlanarGraph`), V6 enforces topology **before** any alignment deformation:

1. **Non-Dilated WMS Recovery:** Wire `extract_clean_wms_polygons_v6` (`zhang_suen_thinning` + `cv2.distanceTransform`, zero `cv2.dilate`) into the main pipeline so recovered roads, canals, and split Gats carry exact 0.5 px contours and corridor metadata (`is_corridor`, `mean_half_width_px`).
2. **Raw-Space Endpoint Snapping & Noding:** Snap WMS vertices within `3–5 m` to authoritative SQLite Gat edges, then execute `shapely.ops.unary_union` + `polygonize` (and persist vertices/edges/faces in PostGIS `planar_vertices` / `planar_edges`).
3. **Micro-Sliver Absorption (Fixing `Pinglewasti`'s `87` Gaps & `16` Slivers):**
   - In `v6_planar_graph.py:280-298`, micro-slivers (`area < 150 m² & thinness < 0.10`) and unowned interior gaps were simply skipped (`continue`), leaving `70–87` interior gaps in `Pinglewasti`.
   - **V6 Rule:** Classify enclosed interior holes from `polygonize`:
     - If `area < 250 m²` and `thinness < 0.12` (digitization/WMS gap sliver), **absorb/merge** the sliver into its longest-shared-edge neighbor (`SQLITE_GAT` preferred over `WMS`) and log the absorption in `audit_logs`.
     - If `area >= 250 m²`, retain as an `UNNUMBERED_INTERIOR_GAP` face for human review—never silently delete land.
4. **Vertex-Only Deformation:** All alignment stages move `planar_vertices` `(X, Y)` rather than individual polygons. Adjacent Gats share identical `vertex_id` references, making internal overlaps (`9,442` in V5) and internal tears structurally impossible.
5. **Prohibition on Overlap Clipping:** `resolve_locked_overlaps` (`p.difference`) is permanently retired.

---

## 2. Maharashtra-Scale Cross-Village Seam Engine (Layer 7)

### A. Retiring Sequential BFS Propagation
V5's sequential BFS (`05_run_all_baramati_117.py`) caused upstream offsets to cascade into neighbors (`Karanje <-> Waghalwadi` `12.10 m`, `Waghalwadi <-> Khandobachiwadi` `11.08 m`) and clipped `-7.25%` off `Malwadi_Late`.

### B. Pre-Solver Duplicate Border-Claim Audit
Before joint seam optimization, any raw village pair with overlap `> 0.10 Ha` (such as **`Jalgaon_KP <-> Sayambachiwadi` (`7.0298 Ha`)** and **`Late <-> Malwadi_Late` (`0.5090 Ha`)**) is flagged automatically:
1. Extract overlapping boundary Gats from both villages.
2. Cross-check `gat_no`, `village_code`, and `parcel_owners` (`7/12`) records.
3. Determine whether the overlap is a duplicate digitization of one village's Gat/stream or a true seam shift; route ambiguous legal claims to `qa_approver` before tying seam vertices.

### C. Simultaneous Global Sparse Seam Optimization (`lsqr`)
```mermaid
flowchart LR
    A["117+ Village Planar Graphs"] --> B["Build District Adjacency & Seam Graph (village_seams)"]
    B --> C["Audit Raw Overlap > 0.10 Ha vs 7/12 Records"]
    C --> D["Unify Inter-Village Border Vertices (Single Shared Variable per Seam Node)"]
    D --> E["Solve Sparse Weighted Least Squares (scipy.sparse.linalg.lsqr)"]
    E --> F["Reconstruct Both Village Sides Identically + Validate Seam Mismatch"]
```
- **Mathematical Formulation:** Construct one global sparse linear system $A \Delta V = b$ over all village vertices (or overlapping 15–25 village regional blocks for Maharashtra scale):
  - **GCP Equations (Hard weight $w_{\text{hard}}$):** $\Delta V_i = T_i^{\text{gcp}} - V_i^{(0)}$.
  - **Local Evidence Equations (Confidence-weighted $w_{\text{evid}}$):** $\Delta V_i = \delta_i^{\text{local}}$.
  - **Shared Seam Equations (High weight $w_{\text{seam}}$):** $V_i^{\text{village A}} = V_j^{\text{village B}}$ represented as **one unified coordinate variable** so both neighbors pull on the exact same seam node simultaneously.
  - **Internal Rigidity Equations:** $\Delta V_u - \Delta V_v = 0$ weighted by Huber/edge stiffness so alignment corrections attenuate smoothly without tearing parcels.
- **Outcome:** Processing order no longer alters results, seam mismatches drop uniformly toward `0 m`, and independent source lineage (`RAW_BHUNAKSHA`) remains untouched per village.
