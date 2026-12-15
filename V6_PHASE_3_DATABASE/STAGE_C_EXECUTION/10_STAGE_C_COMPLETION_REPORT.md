# 10 — Stage C Baramati 117-Village Migration Completion Report

**Completion Date:** 2026-12-14  
**Database:** `acis_v6` (`acis_v6_postgis`, PostgreSQL `16.4`, PostGIS `3.4.3`, `127.0.0.1:5436`, Alembic `89a5bd3ca9f4`)  
**Migration Script:** `acis_v6/backend/scripts/run_stage_c_baramati_117.py`  
**Overall Status:** **COMPLETE & VERIFIED — Stopped Cleanly Prior to Phase 4**

---

## 1. Execution & Reconciliation Totals

| Category | Verified Count / Metric | Breakdown |
|---|---|---|
| **Villages Reconciled** | **`117 / 117`** | `108` `IMPORTED` + `9` `PARTIAL`, **`0` `FAILED`** (`100%` unique `village_name_en` & `village_name_mr`; `Anjangaon` normalized; `0` Indapur/Junnar rows) |
| **Baramati Source Parcels (`fields`)** | **`51,931`** | Read via SQLite `?mode=ro` (`taluka_code = '13'`) |
| **Already Existing Parcels (Stage A/B)** | **`237`** | `15` `Anjangaon` + `222` `Malegaon_Khurd` (`237 / 237` exact `source_hash` matches, untouched) |
| **Newly Imported Parcels** | **`51,685`** | `+285` remaining in `Anjangaon` + `+51,400` across remaining `115` villages |
| **Total Accepted Parcels (`parcels`)** | **`51,922`** | `237` existing + `51,685` new (`0` duplicates) |
| **Rejected Invalid Parcels** | **`9`** | `9` `Ring Self-intersection` polygons stored strictly in `ingestion_rejections` (`0` auto-repairs, `0` silent drops) |
| **Geometry Versions (`RAW_BHUNAKSHA`)** | **`51,922`** | `51,922` `is_current = TRUE`, **`0` `HUMAN_APPROVED`** |
| **Baramati Source Owners (`field_owners`)** | **`248,007`** | Total source rows across `51,931` SQLite fields |
| **Owners Imported & Reconciled (`parcel_owners`)** | **`247,866`** | `1,743` existing + `246,123` new; **`141` owners** linked to the `9` rejected parcels safely withheld (zero orphans) |
| **Ingestion Batches Recorded** | **`121`** | `2` Stage A/B (`IMPORTED`) + `117` Stage C (`108` `IMPORTED`, `9` `PARTIAL`) + `2` Stage C idempotent retry verification (`IMPORTED`) |
| **Primary Stage C Runtime** | **`317.34 seconds`** | `117` independent per-village `session_scope()` transactions (`0` rollbacks/failures) |

---

## 2. Geometry, CRS & Idempotency Verification

- **PostGIS Validity (`51,922` rows):** `0` `NOT ST_IsValid`, `0` `ST_IsEmpty`, `0` out-of-Baramati-bounds (`lon 74.0–75.0°E, lat 17.9–18.6°N`), `total_utm_area_ha = 123,509.2702 Ha` (`EPSG:32643`).
- **CRS Provenance Preserved:** All `51,685` Stage C geometry rows store both `"declared_crs_raw": "EPSG:32643"` and `"interpreted_crs": "EPSG:4326"` inside `metadata_json`, with deduplicated CRS summary warnings (`crs_warning_counts`). *Reminder: Valid raw geometry does **not** verify ground positional accuracy.*
- **Duplicate & Hash Conflict Verification:** `0` duplicate `(village_id, gat_no, parcel_kind, plot_id_norm)` keys, `0` duplicate `(parcel_id, stage, source_hash)` versions, `0` orphan owners, `0` hash conflicts.
- **Live Idempotent Retry Test (`0.35 s`):** Re-running `Anjangaon` (`300`) + `Malegaon_Khurd` (`222`) processed `522` source rows with **`new = 0`, `existing = 522`, `rejected = 0`, `owners+ = 0`**, leaving global counts unchanged (`51,922 / 247,866`).

### Exact `9` Rejected Self-Intersecting Parcels (`ingestion_rejections`)
1. `sqlite:fields:1730` — `Naroli` (`Gat 113`) — `Ring Self-intersection[74.4338285 18.3263943]` (`6` source owners withheld)
2. `sqlite:fields:13407` — `Shirsuphal` (`Gat 179`) — `Ring Self-intersection[74.5740247 18.3341507]` (`9` owners)
3. `sqlite:fields:15326` — `Parwadi` (`Gat 835`) — `Ring Self-intersection[74.6689586 18.2983344]` (`1` owner)
4. `sqlite:fields:20754` — `Tandulwadi` (`Gat 253`) — `Ring Self-intersection[74.583264 18.1832969]` (`5` owners)
5. `sqlite:fields:22030` — `Tardoli` (`Gat 352`) — `Ring Self-intersection[74.3199913 18.2477304]` (`20` owners)
6. `sqlite:fields:31737` — `Vadgaon_Nimbalkar` (`Gat 83`) — `Ring Self-intersection[74.3750883 18.1448826]` (`9` owners)
7. `sqlite:fields:32950` — `Hol` (`Gat 6`) — `Ring Self-intersection[74.3421325 18.0965223]` (`6` owners)
8. `sqlite:fields:35186` — `Nimbut` (`Gat 292`) — `Ring Self-intersection[74.2380804 18.1208656]` (`5` owners)
9. `sqlite:fields:44959` — `Vanjarwadi` (`Gat 24`) — `Ring Self-intersection[74.622842 18.1947847]` (`80` owners)

---

## 3. Storage Growth, Backup Verification & Automated Tests

- **Database Size (`VACUUM ANALYZE`):** Grew from **`18 MB` (`18,969,059 B`)** pre-Stage-C to **`162 MB` (`170,045,923 B`)** post-Stage-C:
  - `parcel_geometry_versions`: `71 MB` (`54 MB` heap/TOAST + `15 MB` across `4` GIST + `3` B-tree indexes)
  - `parcel_owners`: `58 MB` (`48 MB` heap + `11 MB` across `3` B-tree indexes)
  - `parcels`: `15 MB` (`7.2 MB` heap + `7.8 MB` indexes)
  - Host disk free space (`C:`): **`300.46 GB` free**
- **Pre-Stage-C Backup + Isolated Restore:** `acis_v6_pre_stage_c_20261214_094818.dump` (`367,215 B`, SHA-256 `9474D7D1...568BBA64`) -> restored cleanly (`2` villages, `237` parcels, `1,743` owners) -> dropped.
- **Post-Stage-C Backup + Isolated Restore:** `acis_v6_post_stage_c_20261214_095538.dump` (`32,071,569 B`, SHA-256 `E1A15401...4A2C3307`, `240` TOC entries) -> restored cleanly into `acis_v6_restore_test` (`v=117, p=51922, gv=51922, o=247866, rej=9`) -> dropped cleanly.
- **SQLite Read-Only Checksum:** Unchanged before and after (`1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437`).
- **Automated Test Suite (`pytest -v`):** **`9 / 9 passed in 2.11 s`** (`0` failures, `0` skipped, `0` warnings).

---

## 4. Remaining Warnings, Unresolved Items & Phase 4 Gate

1. **Unresolved Data Items:** `9` self-intersecting SQLite polygons + `141` linked owner rows remain outside `parcels` in `ingestion_rejections` pending human review/repair in QGIS during Phase 7; `418` accepted parcels have `recorded_area_ha = NULL` in SQLite source.
2. **Legacy Metadata Mismatch Warning:** Deduplicated under `LEGACY_CRS_MISMATCH_DEGREES_IN_PROJECTED` (`summary_json` stays compact).
3. **Protection & Scope Compliance:** Zero V4/V5/V6 alignment changes, zero warping/snapping/clipping/GeoAI runs, zero Indapur/Junnar data imported, and zero GitHub commits pushed.
4. **Phase 3 Complete — Next Approval Gate:** Stage C raw migration of all `117` Baramati villages into ACIS V6 is complete. Execution has **stopped cleanly** awaiting separate approval before starting **Phase 4** (or pushing Stage C code updates to GitHub).
