# 03 — Satellite Imagery Registration, Non-Dilated WMS & Multi-Date Evidence Design

**Database Targets:** `acis_v6.imagery_sources`, `acis_v6.boundary_evidence`, `acis_v6.parcel_geometry_versions` (`WMS_RECOVERED` stage strictly separated from `RAW_BHUNAKSHA`)

---

## 1. Satellite Tile Georeferencing Audit & Indexing (`app/alignment/imagery_registry.py`)

With **`143,101` Google Satellite tiles** (`z18`/`z19`) and **`2,665` ESRI World Imagery tiles** already cached locally:
1. **Tile Grid Indexing without Re-Downloading:** Index per-village footprints across cached Web Mercator `(z, x, y)` tiles (`EPS:3857` bounds -> WGS84 `footprint_wgs84` + UTM reprojection residual verification) into `imagery_sources`.
2. **Image Registration Verification Gate:**
   - Verify exact Web Mercator `tile2deg` / `deg2tile` center-of-pixel vs pixel-edge alignment against `EPSG:3857` -> `EPSG:32643` PyProj transform (`registration_residual_m`).
   - Flag cross-provider offset (`Google` vs `ESRI` cross-correlation shift `dx, dy` on stable paved road crossings) in `imagery_sources.registration_residual_m` **before** blending multi-date features—ensuring cadastral boundaries are never shifted simply to absorb an imagery tile mismatch!

---

## 2. Multi-Date Edge Persistence & Shadow Suppression (`app/alignment/boundary_evidence.py`)

Port and harden `v6_multidate_edges.py` into modular ACIS V6 components:
1. **Shadow & Canopy Down-Weighting Along Canals/Roads:** Compute Excess Green (`ExG = 2G - R - B`) + HSV low luminance (`V < 0.26`) canopy masks to attenuate tree-row shadow gradients (`0.25–0.65x`) so roadside avenues stop pulling corridor boundaries 3–8 m laterally.
2. **Multi-Source Persistence Combining Evidence Classes:**
   - Extract continuous `evidence_class` polylines (`FIELD_BUND`, `ROAD_CORRIDOR`, `CANAL_BANK`, `WALL_CURB`) with calibrated confidence scores (`[0, 1]`) and `persistence_score`.
   - Suppress periodic agricultural crop rows when only present in single-date imagery or failing cross-date persistence (`min(p_date1, p_date2)` / geometric mean).
   - Keep neural probability fields strictly tagged with `model_version` (`multidate_structural_v1` for CPU MVP; reserve PyTorch GPU `unet_v6` for production only after `>= 15` holdout-verified villages exist).

---

## 3. Non-Dilated WMS Corridor Recovery (`WMS_RECOVERED`)

Address the **`682` `LARGE_UNCOVERED_GAP` (`1,255.73 Ha`)** missing public road/canal voids observed in Phase 4.9:
- Port `extract_clean_wms_polygons_v6` (Zhang-Suen thinning + `cv2.distanceTransform` width estimation — **zero `3×3` dilation**) using cached `data_cache/wms/` tiles first.
- Store recovered road/canal polygons ONLY in `WMS_RECOVERED` (never overwriting `RAW_BHUNAKSHA`), tagged explicitly with `source_authority = 'RASTER_RECOVERED'`, and snap WMS corridor endpoints cleanly to `PLANAR_RAW` exterior vertices within `<= 3–5 m` during corridor-aware graph assembly.
