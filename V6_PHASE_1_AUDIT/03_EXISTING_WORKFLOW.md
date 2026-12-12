# 03 — Existing End-to-End GIS Processing Workflow (V4/V5)

## 1. Execution Sequence Diagram

```mermaid
flowchart TD
    A["BhuNaksha MH Portal REST & WMS"] -->|extraction_engine.py| B["soilpilot_cadastral.sqlite (EPSG:4326 WKT)"]
    B -->|05_run_all_baramati_117.py| C["BFS Ordering rooted at Malegaon_Khurd"]
    C --> D["Step A: recover_missing_wms_polygons (WMS Raster -> Contours)"]
    B --> D
    D --> E["Step B: download_satellite_patch (Google z18/z19) + 240m ROI Mask"]
    E --> F["predict_v3_fields_numpy (V4 24->96->48->1 MLP + Heuristic Channels)"]
    F --> G["Step C1: stage4a_v4_corridor_tps (Global Shift + 2-Pass RBF + Neighbor Anchors)"]
    G --> H["Step C2: stage4b_v4_straight_snap (Sparse Laplacian + Straightening)"]
    H --> I["Step C3: resolve_locked_overlaps (p.difference Clipping vs BFS Neighbors)"]
    I --> J["Step D: export_village_outputs (.kml + .json.gz + V4 Audit CSV)"]
    J -->|v5_pipeline.py| K["V5 Post-Audit: Shared Planar Check, Validation, Seam Audit, v5_reports/"]
    J -->|06_package_master_deliverables.py| L["Master KML, KMZ, OGC GPKG + 117 Village KMLs"]
    L -->|07_export_per_gat_kmls.py| M["51,924 Gat KMLs + 5,084 Public KMLs + Landholder CSVs"]
```

---

## 2. Stage-by-Stage Technical Trace

| Stage | Input Datasets | Script & Function | Algorithm & Key Parameters | Output | Dependencies | Failure / Propagation Risks |
|---|---|---|---|---|---|---|
| **1. Data Ingestion** | Maharashtra BhuNaksha REST API | `extraction_engine.py` (`GeodeticTransformer`) | Polls village plots & 7/12 owners; converts `EPSG:32643` → `EPSG:4326` | `03_Processed_GIS/soilpilot_cadastral.sqlite` (`85,386` fields) | `requests`, `sqlite3` | Missing split Gats & unnumbered roads/canals (`~10%` avg missing area in Baramati) |
| **2. BFS Ordering** | SQLite `centroid_lon/lat` | `05_run_all_baramati_117.py` (`_compute_bfs_and_neighbors`) | Bbox overlap (`pad_deg=0.012`), BFS rooted at `Malegaon_Khurd` (`272500130317870000`) | Ordered 117-village queue + adjacency list | `sqlite3`, `baramati_village_mapping.py` | Sequential order determines which village clips which (`resolve_locked_overlaps`) |
| **3. WMS Recovery** | SQLite rings + live BhuNaksha WMS (`def`, `tan`, `plt`) | `alignment_core.py:211` (`recover_missing_wms_polygons`) | `cv2.dilate(3x3)` + `cv2.findContours`; template-matches plot labels | `SPLIT_GAT_RECOVERED` (`1,380`) + `UNNUMBERED_WMS_PARCEL` (`5,084`) | `requests`, `cv2`, `shapely` | 1-2 px raster inflation; mixed provenance (vector vs raster contours) |
| **4. Satellite Patch** | Village WGS84 bbox (`pad=0.0028°`) | `geo_utils.py:120` (`download_satellite_patch`) | Google `mt0..mt3` (`lyrs=s`); `z19` if span `<=4200 m`, else `z18` | RGB mosaic (`SatellitePatch`) | `requests`, `PIL` | Single-date tiles; no acquisition timestamp; 1-3 m tile orthorectification variance |
| **5. GeoAI Detection** | RGB mosaic + 240 m ROI mask | `bund_features.py:244,400` (`predict_v3_fields_numpy`) | 24 hand-crafted features + V4 MLP (`p_bund`) + heuristic `c_wall`, `c_int`, `c_wat` | 4 float32 probability maps | `cv2`, `numpy` | Confuses crop rows & tree shadows with permanent bunds |
| **6. Coarse + TPS Warp** | UTM polygons + 4 maps + BFS neighbor anchors | `alignment_core.py:1304` (`stage4a_v4_corridor_tps`) | Coarse `[-145,+145]` grid (`(-24,+18)` prior) + 2-pass TPS (`245 m -> 125 m`) | Warped UTM polygon list | `scipy.interpolate.RBFInterpolator` | Upstream neighbor errors propagate via `anchor_raw_utm`/`anchor_aligned_utm` |
| **7. Straight-Seam Snap** | Warped polygons + `p_bund`/`c_wall` | `alignment_core.py:579,1474` (`stage4b_v4_straight_snap`) | Clusters vertices (`r=1.4 m`), densifies (`12 m`), sparse CSR Laplacian snap (`max_snap=15 m`, `opp_ratio=0.40`), chord straightens (`straight_tol=5 m`) | Snapped UTM polygons | `scipy.sparse`, `cKDTree`, `cv2` | `opp_ratio=0.40` clamps narrow roads to 4–6 m; corners weakened (`0.70x`) |
| **8. Overlap Clipping** | Snapped polygons + locked neighbor union | `alignment_core.py:1505` (`resolve_locked_overlaps`) | Geometric `p.difference(locked_union)` | Clipped UTM polygons + `seam_trimmed_ha` | `shapely.ops.unary_union` | **Destructive:** trimmed **533.53 Ha** across Baramati (up to `-7.25%` village area loss) |
| **9. Village Export** | Clipped polygons + owners + `eval_score` | `alignment_core.py:1555` (`export_village_outputs`) | `make_valid`, UTM->WGS84 (`round(7)`), writes 4-folder KML & `.json.gz` | `outputs/baramati_117_villages/*`, V4 Audit CSV | `shapely`, `gzip`, `json` | `eval_score` uses same `p_bund`/`c_wall` field as alignment (circular) |
| **10. V5 Post-Audit** | V4 `.json.gz` + SQLite + `final_gat_mmkh.kmz` | `v5_pipeline.py` | Evaluates independent/topology/seam/distortion metrics & per-Gat statuses | `outputs/v5_reports/*` | `v5_validation.py`, `v5_seam_network.py`, `v5_gat_topology.py` | Default batch run audited V4 geometries rather than re-warping all 117 from raw space |
| **11. Master & Per-Gat Export** | 117 `.json.gz` + SQLite owners | `06_package_master_deliverables.py`, `07_export_per_gat_kmls.py` | Builds Master KML/KMZ/GPKG + `51,924` Gat KMLs + `247,988` CSV rows | `New_Aligned_Baramati_Boundaries/`, `Baramati_Aligned_Gat_Data/` | `sqlite3`, `shapely`, `zipfile` | No GPKG spatial R-tree index generated |

---

## 3. Sequential Error Propagation Analysis (`VERIFIED`)

In `05_run_all_baramati_117.py:155-217` (`_build_locked_neighbor_constraints`), any completed village with `method == "AI_V4_STRAIGHT_SEAM_TPS"` becomes both:
1. **Centroid TPS anchors** (`weight 3x` via `kr in range(3)` at `alignment_core.py:1431`) pulling the next BFS village toward its border, and
2. **Hard clipping geometry** (`resolve_locked_overlaps` at `alignment_core.py:1505`) deleting any overlapping area from the downstream village.

Because BFS order is fixed by SQLite bounding boxes (`pad_deg = 0.012`), changing traversal order changes which village's border wins and which village loses area (`VERIFIED`).
