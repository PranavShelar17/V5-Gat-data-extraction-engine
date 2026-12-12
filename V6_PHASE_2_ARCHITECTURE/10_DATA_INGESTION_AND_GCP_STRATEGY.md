# 10 — Data Ingestion & Ground Control Point (GCP) Collection Strategy

## 1. Multi-Source Data Ingestion & Authority Hierarchy

Every ingested dataset is registered with `source_id`, `source_authority`, `crs`, `acquisition_date`, `horizontal_accuracy_m`, `sha256_hash`, and `provenance` before entering PostGIS:

| Authority Tier | Source Types | V6 Ingestion Rules |
|---|---|---|
| **Tier 1 — Legally Authoritative Cadastral Records** | `03_Processed_GIS/soilpilot_cadastral.sqlite`, Official BhuNaksha Vector API, Certified Survey/7-12 Extracts | Stored immutably as `RAW_BHUNAKSHA`; Gat numbers, survey IDs, and `parcel_owners` preserved verbatim |
| **Tier 2 — Independent Ground Truth** | RTK/DGPS Surveys, Certified Revenue Benchmarks, Verified Multi-Observer GCPs | Stored in `ground_control_points`; strictly partitioned into `FIT` / `VALIDATE` / `AUDIT` |
| **Tier 3 — Authoritative / Macro Infrastructure** | Offline Maharashtra `.osm.pbf`, PMGSY Road Shapefiles, WRD Canal Centerlines | Used for coarse registration and road/canal intersection anchoring; never replaces Gat IDs |
| **Tier 4 — Raster Reconstructions** | BhuNaksha WMS Tiles (`extract_clean_wms_polygons_v6` via thinning + distance transform) | Explicitly tagged `RASTER_RECOVERED` (never treated as equivalent to Tier 1 vector data) |
| **Tier 5 — Remote Sensing Evidence** | Multi-Date Google Satellite, ESRI World Imagery, Sentinel-2, DEM/Slope | Provides physical bund/corridor probability evidence only; stored with footprint & date metadata |

**Conflict & Precedence Rule:** Tier 1 & Tier 2 control legal identity and positional verification; Tier 4/5 cannot invent missing Gats or silently delete Tier 1 land area.

---

## 2. Independent GCP & Survey Collection Strategy

Phase 1 confirmed **0 / 117** Baramati villages have RTK/GNSS survey GCPs (`Malegaon_Khurd` has only a visual KMZ). V6 closes this gap using a **3-tier collection strategy**:

### Tier A — Automated Macro-Infrastructure Anchors (Zero Field Cost)
- Load an offline Maharashtra `.osm.pbf` extract + official canal/highway shapefiles into PostGIS (eliminating the live Overpass API `502` timeouts observed in Phase 1/2).
- Match unmistakable highway forks, canal bridges, and railway/river crossings to BhuNaksha corridors as `SOFT` macro anchors (`uncertainty ~ 4–6 m`).

### Tier B — Stratified Landmark GCP Pinning (Pilot & High-Warp Villages)
- **Important Caution on Density:** The commonly cited **10–16 points per village** is an *initial planning estimate only*, **not** a guaranteed sufficient survey design. Our `Malegaon_Khurd` holdout test (`task-424`) proved that 8 coarse points still left `33.6 m` median error where internal survey-sheet breaks varied by `±60–90 m`!
- **Adaptive Density Rule:** Distribute GCPs based on **village area, parcel count, and detected survey-sheet distortion**:
  - **Perimeter Ring (`50–60%` of points):** Place at village outer corners and road/canal entry points so Delaunay triangulation covers the full village convex hull without outer extrapolation.
  - **Interior Grid (`40–50%` of points):** Place near internal road junctions, canal bends, wells, and gaothan corners, adding extra points wherever adjacent sheets show `> 20 m` differential distortion.

### Tier C — Targeted RTK/GNSS Survey Checkpoints (For `VERIFIED` Certification)
- Deploy field RTK/GNSS (`<= 0.05–0.20 m` accuracy) on **20–30% stratified checkpoints** across representative Baramati terrain regimes (irrigated canal belt, dry plateau, peri-urban, and the `13` seam-conflict borders) to establish true ground-accuracy benchmarks.

---

## 3. Strict Split Separation (`FIT` / `VALIDATE` / `AUDIT`)

- **Fitting Split (`~60%`):** Used by Delaunay / Affine / Huber alignment solver.
- **Validation Split (`~20%`):** Used to select the best transformation family and tune regularization.
- **Hidden Audit Split (`~20%`):** Locked from the alignment engine completely until final `validate_ground_alignment()` scoring. A village or Gat may only receive `VERIFIED` status when evaluated against held-out `AUDIT` checkpoints of sufficient count and accuracy.
