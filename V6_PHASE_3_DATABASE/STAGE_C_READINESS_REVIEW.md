# Stage C Pre-Execution Readiness Review (All 117 Baramati Villages)

**Review Date:** 2026-12-12  
**Status:** **CRS Warning Resolved & Full 117-Village Read-Only Scan Complete — Stage C Execution Strictly Held Pending Approval**

---

## 1. CRS Warning Resolution (`Completed & Tested`)

### Problem Found During Stage B
In `Malegaon_Khurd` (`222` parcels), `coordinates_match_crs()` embedded each polygon's bounding box (`geom.bounds`) inside `CrsTransformResult.warning`. As a result, `ingest_feature_batch()` stored `222` unique strings inside `summary_json["crs_warnings"]` (`47 KB`). At Stage C scale (`51,931` parcels), this would have generated `51,931` repeated warning strings (`~11 MB` JSON bloat inside every batch report and PostgreSQL `JSONB` row).

### Fix Implemented (`crs_validator.py` & `pipeline.py`)
1. `coordinates_match_crs()` now returns both a detailed coordinate-bounded error reason (used **only** when rejecting invalid records via `CrsValidationError`) and a canonical summary key (`LEGACY_CRS_MISMATCH_DEGREES_IN_PROJECTED`).
2. `ingest_feature_batch()` tracks exact counts in `crs_warning_counts` while deduplicating `crs_warnings` to **1 clean message (`< 300 bytes`)** regardless of batch size.
3. Verified via automated test `test_crs_warning_deduplication_in_batch` (`2` mismatched parcels -> `1` deduplicated warning with `count = 2`).

---

## 2. Read-Only Pre-Stage-C Audit of All 51,931 Baramati SQLite Rows

Scanned all rows in `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` (`?mode=ro`, `taluka_code = '13'`) before loading a single Stage C record:

| Check Across All 117 Baramati Villages | Verified Result | Readiness Impact |
|---|---|---|
| **Villages** | `117` | `117 / 117` covered in `baramati_village_mapping.py` (`BARAMATI_VILLAGE_NAMES`) |
| **Total Parcels (`fields`)** | `51,931` (all `MultiPolygon`) | Stage A (`15`) + Stage B (`222`) = `237` already loaded; `51,694` net new |
| **Total Owners (`field_owners`)** | `248,007` | `1,743` already loaded; `246,264` net new (`parcel_owners` PII-isolated) |
| **Duplicate `(village_code, gat_no)`** | `0` | Clean identity uniqueness |
| **Blank / Missing `gat_no`** | `0` | Clean identifiers |
| **Empty Geometries (`ST_IsEmpty`)** | `0` | Zero empty geometries |
| **WGS84 Geographic Extent** | `lon 74.209918..74.711504`, `lat 18.046577..18.391423` | `0` out-of-Baramati-bounds geometries (`100%` valid `EPSG:32643` UTM Zone 43N targets) |
| **Consistent Legacy `source_crs` Tag** | `100%` `'EPSG:32643'` (`51,931` rows) | Resolved uniformly by deduplicated warning handler |
| **Null `recorded_area_ha`** | `418` (`0.8%`) | Safe — column is nullable in PostgreSQL (`parcels.recorded_area_ha`) |
| **Invalid Geometries (`NOT shapely.is_valid`)** | **`9` Ring Self-Intersections (`0.017%`)** | **Important Finding:** SQLite flagged `is_valid_geom = 1` on these `9` rows, but strict Shapely validation catches them! |

### The 9 Invalid Baramati Polygons Detected Pre-Import (`Ring Self-intersection`)
Stage C's non-silent validator (`parse_and_validate_geometry`) will safely isolate these `9` records into `ingestion_rejections` (`status = 'PARTIAL'`) rather than inserting corrupted `RAW_BHUNAKSHA` rings or silently dropping them:

| `sqlite field_id` | Village Code | Village Name | `gat_no` | Approx Area (`sqm`) | Validity Defect |
|---|---|---|---|---|---|
| `1730` | `272500130317080000` | `Naroli` | `113` | `167,038.16` | `Ring Self-intersection[74.4338285 18.3263943]` |
| `13407` | `272500130317270000` | `Shirsuphal` | `179` | `80,474.85` | `Ring Self-intersection[74.5740247 18.3341507]` |
| `15326` | `272500130317290000` | `Parwadi` | `835` | `10,618.38` | `Ring Self-intersection[74.6689586 18.2983344]` |
| `20754` | `272500130317440000` | `Tandulwadi` | `253` | `12,648.52` | `Ring Self-intersection[74.583264 18.1832969]` |
| `22030` | `272500130317460000` | `Tardoli` | `352` | `114,377.90` | `Ring Self-intersection[74.3199913 18.2477304]` |
| `31737` | `272500130317670000` | `Vadgaon_Nimbalkar` | `83` | `58,331.03` | `Ring Self-intersection[74.3750883 18.1448826]` |
| `32950` | `272500130317710000` | `Hol` | `6` | `46,162.68` | `Ring Self-intersection[74.3421325 18.0965223]` |
| `35186` | `272500130317780000` | `Nimbut` | `292` | `15,540.00` | `Ring Self-intersection[74.2380804 18.1208656]` |
| `44959` | `272500130318070000` | `Vanjarwadi` | `24` | `35,867.23` | `Ring Self-intersection[74.622842 18.1947847]` |

---

## 3. Infrastructure, Performance & Stage C Execution Design

| Readiness Parameter | Assessment | Recommendation Before Running Stage C |
|---|---|---|
| **Disk & Memory** | `C:` has `~305.9 GB` free; `acis_v6` currently `18 MB`; est. full Baramati PostGIS + `GIST` footprint `~250–350 MB` | **Ready** (ample capacity) |
| **Runtime & Batching** | Stage B (`222` parcels) took `2.41 s` (`~9.4 min` if run single-batch) | **Execute Village-by-Village (117 transactions)** with English name mapping (`BARAMATI_VILLAGE_NAMES`), allowing clean per-village commits and idempotent resume |
| **Mandatory Pre-Stage-C Backup** | `pg_dump -Fc` snapshot prior to Stage C start | Create timestamped `acis_v6_pre_stage_c_*.dump` immediately before run |
| **Handling the 9 Self-Intersections** | Currently rejected cleanly to `ingestion_rejections` | Confirm whether you want Stage C to **reject these 9 rows to `ingestion_rejections` for manual QGIS review** (Strict default — recommended) rather than auto-running `make_valid` at import time |

---

## 4. Final Readiness Verdict

- **CRS Warning Bug:** **Resolved & Tested** (`9 / 9` pytest cases pass).
- **117-Village Source Health:** **Audited Read-Only** (`51,922` clean valid polygons + `9` known self-intersections identified upfront).
- **Live `acis_v6` Database:** **Untouched at Stage B** (`2` villages, `237` parcels, `1,743` owners). Stage C remains **paused awaiting your future approval**.
