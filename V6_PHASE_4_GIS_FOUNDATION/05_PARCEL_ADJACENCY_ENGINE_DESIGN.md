# 05 — Module 4: Parcel Adjacency Engine Design

**Target Package:** `acis_v6/backend/app/gis/adjacency.py`  
**Implementation Stage:** **Phase 4.5**

---

## 1. Exact Edge-Derived Adjacency (`No Proximity Guessing`)

Parcel adjacency is derived strictly from the shared topological edges & crossing diagnostics of Module 3—**never** by heuristic buffer proximity when topological incidence exists:

1. **Full-Edge Adjacency (`SHARED_EDGE`):** Two distinct parcels $A$ and $B$ appear as `(left_parcel, right_parcel)` across one or more common noded `PlanarEdge`s (`shared_boundary_len_m = sum(edge.length_m)`).
2. **Vertex-Only Touch (`VERTEX_TOUCH`):** $A$ and $B$ share a `PlanarVertex` (`shared_edge_count == 0`, `shared_boundary_len_m == 0.0`, point touch only at a corner).
3. **Raw Overlap Contact (`OVERLAP`):** $A$ and $B$ both cover an `OVERLAP_FACE` (`overlap_area_sqm > 0`).
4. **Village-Border Classification (`is_cross_village`):** Using `edge.left_parcel == None` or `right_parcel == None` cleanly flags **outer-hull village-border edges & parcels**, distinguishing:
   - **Internal Parcel Neighbor:** Both sides belong to `village_id`
   - **Outer Village-Border Parcel:** Has `>= 1` exterior boundary edge facing outside the village union (`boundary_exposure_m > 0`)
   - **Isolated Parcel (`neighbor_count == 0`):** Zero shared edges or touching vertices with any parcel in the village (`indicates island parcel, missing road/nalla neighbor, or large coordinate offset!`).

---

## 2. Supported Query APIs & Analytical Flags

- `get_parcel_neighbors(parcel_id, include_vertex_touch=False)` -> neighbor IDs, `gat_no`, shared edge IDs, `shared_boundary_len_m`.
- `get_isolated_parcels(village_id)` -> parcels with `0` shared neighbors.
- `get_unexpected_neighbor_anomalies(village_id)` -> flags parcels with extreme edge-neighbor counts (e.g. `0` isolated, or `> 12` neighbors indicating un-noded road/strip fragmentation or overlap hubs).
- `get_village_border_parcels(village_id)` -> parcels contributing segments to the outer village boundary for Module 7 seam inspection.
