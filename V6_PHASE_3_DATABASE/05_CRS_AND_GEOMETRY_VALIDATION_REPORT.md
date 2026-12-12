# 05 — CRS and Geometry Validation Report

**Status:** **Tested and passed**

---

## 1. Legacy SQLite CRS Discovery & Resolution

- Inspection of `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` proved all `85,386` rows in `fields` contain `source_crs = 'EPSG:32643'` metadata, while `geometry_wkt_wgs84` actually holds geographic longitude/latitude coordinates in **`EPSG:4326`** (Baramati extent `lon ~74.21–74.71°E`, `lat ~18.05–18.39°N`).
- **Baramati Metric CRS Decision:** UTM Zone 43N (**`EPSG:32643`**) covers `72°E–78°E` in the northern hemisphere, making it the exact projected CRS for metric area/length calculations in Pune District.

## 2. Explicit Validation & Transformation Rules (`crs_validator.py`)

1. **No Blind `EPSG:4326` Fallback:** `parse_crs_explicit()` rejects missing or unparseable CRS metadata (`CrsValidationError`).
2. **Coordinate-Unit Cross-Check:** `coordinates_match_crs()` catches degree coordinates (`60..95E, 5..40N`) mislabeled with projected EPSG codes and rejects them unless an explicit `allow_declared_legacy_wkt_crs="EPSG:4326"` bridge is passed by the legacy SQLite reader (recording an audit warning in `summary_json`).
3. **Maharashtra Geographic Envelope Check:** Rejects points outside `lon 72..81.5°E, lat 15..22.8°N`.
4. **Dual-CRS Storage:** `shapely.transform(..., Transformer.from_crs(..., always_xy=True))` stores `geom_wgs84` (`SRID=4326`) and `geom_utm` (`SRID=32643`) simultaneously with sub-millimeter round-trip precision verified in `pytest`.

## 3. Geometry & Identifier Checks (`geometry_validator.py`)

- Rejects `NULL` geometry, blank WKT, `EMPTY` geometry, non-polygon geometries (`Point`/`LineString`), invalid geometries (self-intersections/bowties detected via `shapely.is_valid` + `explain_validity`), `area <= 0`, missing `village_code`, missing `gat_no`, and intra-batch duplicate `(village, gat_no, parcel_kind, plot_id)` keys.
- All rejected records are persisted to PostgreSQL `ingestion_rejections` and `acis_v6/data/rejected/<batch_id>_rejected.json` (with zero PII).
