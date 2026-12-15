# Satellite Imagery Registry Report (Phase 5.2)

**Date:** 2026-12-15  
**Registry Version:** `v6_phase5_imagery_registry_1.0`  
**Audit Output Artifact:** [phase5_2_imagery_registry_audit.json](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/phase5_2_imagery_registry_audit.json)

---

## 1. Local Imagery Inventory & Unsupported / Missing Assets

Read-only workspace inventory across the repository and `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/data_cache/`:

| Source / Format | On-Disk Location | Verified Count | Registry Treatment |
|---|---|---:|---|
| Google Satellite cached XYZ JPGs (`g_s_{z}_{x}_{y}.jpg`) | `data_cache/tiles/` | **`143,101`** (`z18`: `74,208`, `z19`: `68,893`) | Indexed into `imagery_sources` (`218` village mosaics) |
| ESRI World Imagery cached XYZ JPGs (`esri_wi_{z}_{x}_{y}.jpg`) | `data_cache/tiles_esri/` | **`2,665`** (`z18`: `1,435`, `z19`: `1,230`) | Indexed into `imagery_sources` (`25` village overlaps) |
| BhuNaksha WMS raster cache | `data_cache/wms/` | `467` tiles | **Not mixed into satellite registry** (cadastral map raster reserved for Phase 5.3) |
| Standalone GeoTIFF / JP2 / VRT files | Entire workspace (`REPO_ROOT`) | **`0`** (`[]`) | GeoTIFF pipeline implemented & verified synthetically; no on-disk GeoTIFF scenes exist |

> **Important Note on Formats:** `audit_geotiff_imagery()` supports `.tif`/`.tiff` GeoTIFFs (and companion `.tfw`/`.prj`/`.rpb`/`.meta.json`), while `audit_cached_tile_mosaic_for_village()` handles Web Mercator XYZ `.jpg`/`.png` caches. Other proprietary/wavelet formats (`.jp2`, `.ecw`, etc.) are explicitly rejected (`ValueError`) rather than silently mishandled.

---

## 2. Indexed `acis_v6.imagery_sources` Coverage Across 117 Baramati Villages

Running `run_phase5_2_imagery_audit.py --verify-idempotency` registered **`243`** village-level `(provider, zoom)` mosaic records (`65.97 s` runtime; Pass 2 idempotency on `Malegaon_Khurd` + `Pinglewasti` reused `7 / 7` records with `0` duplicates inserted):

| Provider Tag (`imagery_sources.provider`) | Zoom | Resolution (`resolution_m`) | Villages / Assets Indexed | Dated Rows (`acquisition_date IS NOT NULL`) | Coverage Breakdown across 117 Baramati Villages |
|---|---:|---:|---:|---:|---|
| `GOOGLE_SATELLITE_CACHED` | `18` | `~0.5674` | **`117`** | **`0`** | **`117 / 117` villages at `100.0%` parcel coverage** (`0` partial) |
| `GOOGLE_SATELLITE_CACHED` | `19` | `~0.2837` | **`101`** | **`0`** | `35` at `100%`, `66` partial (`0.0%`–`93.55%`, incl. `14` touching only `240 m` outer buffer), `16` have `0` `z19` tiles |
| `ESRI_WORLD_IMAGERY_CACHED` | `18` | `~0.5674` | **`16`** | **`0`** | `2` at **`100.0%`** (`Malegaon_Khurd` `1,050/1,050`, `Pinglewasti` `300/300`), `14` partial border overlap (`0.0%`–`56.95%`); **`101` villages missing (`0` tiles)** |
| `ESRI_WORLD_IMAGERY_CACHED` | `19` | `~0.2837` | **`9`** | **`0`** | `1` at **`100.0%`** (`Pinglewasti` `1,092/1,092`), `8` partial (`0.0%`–`53.06%`); **`108` villages missing (`0` tiles)** |

---

## 3. Metadata Completeness & Honest Gap Disclosure

Each of the `243` persisted entries records full structured metadata inside `audit_logs` (`action = 'PHASE5_IMAGERY_REGISTRY_AUDIT'`) plus compact spatial extents in `imagery_sources`:

| Registry Attribute | Status on Cached `GOOGLE` / `ESRI` Basemaps | Value Persisted (Zero Fabrication) |
|---|---|---|
| **Provider & Source URI** | Present | `GOOGLE_SATELLITE_CACHED` (`local_cache://tiles/village_.../z..`) / `ESRI_WORLD_IMAGERY_CACHED` (`local_cache://tiles_esri/village_.../z..`) |
| **Satellite / Sensor ID** | Missing in XYZ JPEGs | Recorded explicitly as `UNKNOWN_XYZ_MOSAIC` (`MISSING_SENSOR_ID` flag set) |
| **Acquisition Date** | Missing (`0 / 25` sampled JPEGs had EXIF) | Recorded explicitly as PostgreSQL **`NULL`** (`UNAVAILABLE_IN_XYZ_JPEG_TILES`) |
| **Spatial Resolution (GSD)** | Computed from Web Mercator grid | `~0.5674 m/px` (`z18`), `~0.2837 m/px` (`z19`) |
| **Original CRS & Model** | Known by Slippy Tile spec | `EPSG:3857` (`WEB_MERCATOR_XYZ_SPHERICAL_GRID`) |
| **Dimensions, Extent & Coverage** | Computed per village mosaic | Exact pixel dims, `EPSG:4326` `footprint_wgs84` `POLYGON`, `available/expected` tiles, `%` parcel intersection |
| **Cloud Coverage & Image Quality** | Cloud metadata unavailable (`None`); pixel quality measured | `cloud_coverage_pct = NULL`; empirical NoData/corrupt/sharpness checks computed & stored |
| **Orthorectification / RPC** | Unavailable (`0` RPCs) | `rpc_available = false`, `orthorectification_status = 'UNVERIFIED_THIRD_PARTY_BASEMAP_MOSAIC'` |
| **License & Usage Terms** | No commercial license file bundled | `LOCAL_CACHED_VISUAL_BASEMAP_ONLY_VERIFY_PROVIDER_TERMS_NO_REDISTRIBUTION` (`MISSING_COMMERCIAL_LICENSE_FILE` flag) |
| **Checksum & Provenance** | Computed deterministically | Per-mosaic `SHA-256` manifest over sorted `(tx, ty, name, size)` + anchor tile SHA-256s in `audit_logs.after_hash` |
