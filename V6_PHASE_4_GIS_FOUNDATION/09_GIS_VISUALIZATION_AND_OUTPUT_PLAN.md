# 09 — Module 8: GIS Visualization & Review Output Plan

**Target Package:** `acis_v6/backend/app/gis/exporters.py`  
**Implementation Stage:** **Phase 4.8**  
**Output Directory Root:** `acis_v6/data/outputs/phase4_review/` *(never writes over SQLite, V5 outputs, or `data/staging/`)*

---

## 1. Required Output Formats

| Format | Tooling | Purpose |
|---|---|---|
| **GeoPackage (`.gpkg`)** | `pyogrio` (GDAL driver + R-tree spatial index!) | Primary QGIS multi-layer audit bundle (per-village & taluka summary GPKG) |
| **GeoJSON (`.geojson`)** | `pyogrio` / native GeoJSON (`EPSG:4326`) | Direct web rendering / future Next.js + MapLibre verification |
| **KML / KMZ (`.kml`, `.kmz`)** | Clean style-coded KML/zipped KMZ (`EPSG:4326`) | Google Earth inspection overlays (strictly **PII-free** — zero holder names!) |
| **JSON Diagnostics (`.json`)** | Structured machine-readable summaries | Reproducible audit logs & CI regression baselines |
| **CSV Quality Summaries (`.csv`)** | Spreadsheet-friendly village & issue tables | Non-technical QA triage tables (`Excel`/`LibreOffice`) |

---

## 2. All 10 Required Review Layers

Every complete village audit bundle exports strictly separated layers:
1. `01_raw_parcels` — Authoritative `RAW_BHUNAKSHA` parcel polygons (`gat_no`, `parcel_id`, `recorded_area_ha`, `measured_area_sqm`)
2. `02_validated_processing_copies` — Tag-annotated processing copies (`metric_epsg`, quality flag counts, compactness)
3. `03_shared_vertices` — Graph vertices (`vertex_id`, `degree`, `is_junction`, `is_border`)
4. `04_shared_edges` — Noded edges (`edge_id`, `left_parcel_id`, `right_parcel_id`, `length_m`, `is_dangling`, `edge_type`)
5. `05_parcel_adjacency` — Topological adjacency network centroids/links (`parcel_a_id`, `parcel_b_id`, `shared_boundary_len_m`, `adjacency_type`)
6. `06_internal_gaps` — Detected interior gaps (`GAP_SLIVER` vs `LARGE_UNCOVERED_GAP`, `area_sqm`)
7. `07_overlaps` — Detected intra-village & duplicate overlaps (`parcel_a`, `parcel_b`, `overlap_sqm`, `severity`)
8. `08_sliver_candidates` — Classified sliver & tiny-parcel candidates (`compactness`, `minor_width_m`, `area_discrepancy_pct`)
9. `09_village_seams` — Cross-village seam segments (`BORDER_OVERLAP`, `BORDER_GAP`, `SHARED_EDGE`, V5 reference diff)
10. `10_geometry_rejections` — Rejected raw records (`source_feature_ref`, `gat_ref`, `reason_detail`) reconstructed read-only from `ingestion_rejections` / SQLite WKT excerpt so QGIS reviewers can inspect the `9` invalid rings visually!
