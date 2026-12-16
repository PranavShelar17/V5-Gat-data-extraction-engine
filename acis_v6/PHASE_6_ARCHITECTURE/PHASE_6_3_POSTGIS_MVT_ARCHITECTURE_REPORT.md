# ACIS V6 Subphase 6.3 — PostGIS MVT Architecture Report

## 1. Vector Tile Pipeline Design
- **Projection & Clipping:** Existing `geom_wgs84` (`EPSG:4326`) and `shared_geom_utm` (`EPSG:32643`) are transformed to Web Mercator (`EPSG:3857`) **on the fly during `SELECT` only**; stored geometries are never modified or re-saved.
- **Bounding-Box First Filtering:** Every query computes `ST_Transform(ST_TileEnvelope(:z, :x, :y), 4326)` and filters `g.geom_wgs84 && b.env_4326 AND ST_Intersects(...)` before simplification and `ST_AsMVTGeom(..., 4096, 64, true)`.
- **Zoom-Adaptive Simplification:** `z < 11 -> 15.0 m`, `11 <= z < 13 -> 4.0 m`, `z >= 13 -> 0.0 m` (`ST_SimplifyPreserveTopology`).
- **Supported Layers:** `villages`, `raw`, `v1`, `v2`, `approved`, `seams`.
- **Stable Feature IDs & Zero PII:** Uses `p.parcel_id` (`villages`: `village_id`, `seams`: `seam_id`) and strictly excludes `parcel_owners`.
