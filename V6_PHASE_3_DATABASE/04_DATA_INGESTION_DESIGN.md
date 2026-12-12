# 04 — Safe Data Ingestion Design & Stage B Plan

**Date:** 2026-12-12  
**Status:** Modular multi-format ingestion framework **Implemented & Tested (Stage A Passed)**; Stage B (full village) & Stage C (117 villages) **Awaiting User Approval**.

---

## 1. Format Support Matrix

| Format | Reader Implementation | Mechanism | Verification Status |
|---|---|---|---|
| **SQLite** | `app/ingestion/sqlite_reader.py` | Strictly `file:...?mode=ro` URI + 0-byte guard + PII isolation | **Tested and passed** (live read-only test on `soilpilot_cadastral.sqlite`, SHA-256 unchanged) |
| **KML** | `app/ingestion/vector_readers.py` | Safe `defusedxml.ElementTree` parser (`EPSG:4326` per OGC KML 2.2) | **Tested and passed** |
| **KMZ** | `app/ingestion/vector_readers.py` | `zipfile` + `defusedxml` extraction | **Tested and passed** |
| **GeoJSON** | `app/ingestion/vector_readers.py` | Explicit `crs` property or `pyogrio.read_info` | **Tested and passed** |
| **Shapefile** | `app/ingestion/vector_readers.py` | `pyogrio` GDAL/OGR driver | **Tested and passed** |
| **GeoPackage** | `app/ingestion/vector_readers.py` | `pyogrio` GDAL/OGR driver | **Tested and passed** |
| **TIFF Metadata** | `app/ingestion/vector_readers.py` + `register_tiff_metadata` | `tifffile` tag/GeoKey inspection into `imagery_sources` | **Tested and passed** |

---

## 2. Stage A Sample Import Results (`COMPLETED`)

- **Command Executed:** `python scripts/run_stage_a_sample.py`
- **Batch ID:** `2b5954e1-daea-4976-81e0-5951fda43df8` (`IMPORTED`)
- **Features Processed:** `15` sample Baramati features (`Anjangaon`, `village_code=272500130317510000`, `giscode=RVM2513272500130317510000`)
- **Accepted / Rejected:** `15 accepted`, `0 rejected`
- **Database Rows Verified:** `villages=1`, `parcels=15`, `parcel_geometry_versions=15` (`15 / 15` `ST_IsValid`), `parcel_owners=103`
- **Legacy SQLite Integrity:** SHA-256 identical before and after import (`True`)

---

## 3. Proposed Stage B Representative-Village Import Plan (**Requires Approval**)

Per Section 9 & Step 12, Stage B imports **one complete Baramati village** before considering the 117-village taluka batch:

| Candidate | SQLite Fields | 7/12 Owner Rows | Raw Area (Ha) | Why Suitable |
|---|---|---|---|---|
| **Option 1 (Recommended): `Malegaon_Khurd` (`माळेगांव खुर्द`, `272500130317870000`)** | `222` | `1,640` | `14,972.3` (`area_sqm` sum /10000) | Has both authoritative SQLite records (`222` fields) and external visual reference `final_gat_mmkh.kmz` for future Phase 5–10 validation. |
| **Option 2: `Pinglewasti` (`पिंगळेवस्ती`, `272500130317970000`)** | `77` | `369` | `2,060.47` | Small, fast village matching existing Phase 2 `Pinglewasti` V6 prototype outputs. |

*Stage B will NOT run until you confirm which candidate village to import.*
