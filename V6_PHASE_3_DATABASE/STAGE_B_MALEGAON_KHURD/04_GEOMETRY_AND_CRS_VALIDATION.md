# 04 — Stage B Geometry & CRS Validation Report (`Malegaon_Khurd`)

**Verification Date:** 2026-12-12  
**PostGIS Target Table:** `parcel_geometry_versions` (`stage = 'RAW_BHUNAKSHA'`)

---

## 1. CRS Audit & Dual Projection Handling

- **Legacy Metadata Detected:** SQLite `fields.source_crs` reports `'EPSG:32643'`, whereas `geometry_wkt_wgs84` contains geographic longitude/latitude degrees (`~74.49–74.54°E`, `~18.13–18.17°N`).
- **Explicit Resolution:** `crs_validator.py` caught the unit mismatch on all `222` features, logged explicit resolution warnings (`allow_declared_legacy_wkt_crs='EPSG:4326'`), recorded `source_crs_original = 'EPSG:4326'`, and projected cleanly via `pyproj` (`always_xy=True`) into `EPSG:32643` (UTM Zone 43N).

---

## 2. PostGIS Geometry & Coordinate Verification

| Metric | Stage A (`Anjangaon`, 15) | Stage B (`Malegaon_Khurd`, 222) | Combined (`237`) |
|---|---|---|---|
| **Invalid Geometries (`NOT ST_IsValid`)** | `0` | `0` | **`0`** |
| **Empty Geometries (`ST_IsEmpty`)** | `0` | `0` | **`0`** |
| **Out-of-Bounds WGS84 (`72..81.5E, 15..22.8N`)** | `0` | `0` | **`0`** |
| **UTM Zone 43N Easting Range (`m`)** | `445,924.95 – 447,615.28` | `446,532.15 – 450,919.97` | Valid Zone 43N |
| **UTM Zone 43N Northing Range (`m`)** | `2,013,098.46 – 2,017,679.07` | `2,005,042.81 – 2,008,882.95` | Valid Zone 43N |
| **Total UTM Area (`SUM(area_sqm)/10000`)** | `86.5990 Ha` | `1,051.1771 Ha` | `1,137.7761 Ha` |

**Engineering Observation:**
1. Comparing `Malegaon_Khurd` raw SQLite `fields.area_sqm` sum (`1,050.9877 Ha`) vs PostGIS `EPSG:32643` area (`1,051.1771 Ha`) shows `+0.018%` (`+0.19 Ha`) projection consistency.
2. Geometry validity (`222 / 222` valid) confirms clean structural encoding of `RAW_BHUNAKSHA`, **not** ground positional alignment (previous audits documented BhuNaksha survey distortion on `Malegaon_Khurd`; alignment belongs to Phase 5+).
3. `crs_warnings` in `summary_json` currently stores one string per parcel (`47 KB` for `222` parcels); before Stage C (`51,931` parcels), deduplicate warning patterns without per-polygon bounds to keep batch JSON reports compact.
