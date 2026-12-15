# 03 — Stage C Self-Intersection Rejection Plan

**Audit Date:** 2026-12-14  
**Policy Rule:** **Strict Non-Destructive Rejection (`0` auto-repairs, `0` coordinate changes)**

---

## 1. Schema Check for `PARTIAL` Batch Status (`Verified`)

Checked `acis_v6/backend/app/models/ingestion.py` (`ck_ingestion_batches_ingestion_status_valid`) and live PostgreSQL `pg_constraint`:
- Allowed statuses: `'STARTED'`, `'STAGED'`, `'IMPORTED'`, **`'PARTIAL'`**, `'FAILED'`.
- **`PARTIAL` is already supported cleanly** with zero schema changes needed! Each of the `9` affected villages will finish with batch status **`PARTIAL`** (accepting all valid parcels while rejecting its `1` invalid parcel into `ingestion_rejections`), and the other `108` villages will finish with **`IMPORTED`**.

---

## 2. All 9 Verified Self-Intersecting Source Parcels (`?mode=ro` Check)

Although SQLite flagged `is_valid_geom = 1` on all `51,931` rows, strict Shapely OGC `is_valid` detected **exactly `9` `Ring Self-intersection` geometries** (`54.1059 Ha` total, **`141` linked owner rows**):

| `sqlite field_id` | Village Code | English Name | Marathi Name | `gat_no` | Linked Owners | Raw Area (`Ha`) | Exact OGC Defect (`explain_validity`) |
|---:|---|---|---|---|---:|---:|---|
| `1730` | `272500130317080000` | `Naroli` | `नारोळी` | `113` | `6` | `16.7038` | `Ring Self-intersection[74.4338285 18.3263943]` |
| `13407` | `272500130317270000` | `Shirsuphal` | `शिर्सुफ़ळ` | `179` | `9` | `8.0475` | `Ring Self-intersection[74.5740247 18.3341507]` |
| `15326` | `272500130317290000` | `Parwadi` | `पारवडी` | `835` | `1` | `1.0618` | `Ring Self-intersection[74.6689586 18.2983344]` |
| `20754` | `272500130317440000` | `Tandulwadi` | `तांदुळवाडी` | `253` | `5` | `1.2649` | `Ring Self-intersection[74.583264 18.1832969]` |
| `22030` | `272500130317460000` | `Tardoli` | `तरडोली` | `352` | `20` | `11.4378` | `Ring Self-intersection[74.3199913 18.2477304]` |
| `31737` | `272500130317670000` | `Vadgaon_Nimbalkar` | `वडगांव निंबाळकर` | `83` | `9` | `5.8331` | `Ring Self-intersection[74.3750883 18.1448826]` |
| `32950` | `272500130317710000` | `Hol` | `होळ` | `6` | `6` | `4.6163` | `Ring Self-intersection[74.3421325 18.0965223]` |
| `35186` | `272500130317780000` | `Nimbut` | `निंबुत` | `292` | `5` | `1.5540` | `Ring Self-intersection[74.2380804 18.1208656]` |
| `44959` | `272500130318070000` | `Vanjarwadi` | `वंजारवाडी` | `24` | `80` | `3.5867` | `Ring Self-intersection[74.622842 18.1947847]` |

---

## 3. Rejection & Owner-Linkage Safety Rule

1. **No Auto-Repair / No Coordinate Mutation:** `make_valid()` or vertex edits will **not** be run in Stage C. Original rows stay intact in `soilpilot_cadastral.sqlite`.
2. **Full Traceability (`ingestion_rejections` + JSON):** Each rejected feature stores `source_feature_ref = "sqlite:fields:<field_id>"`, `village_ref`, `gat_ref`, `reason_code = "INVALID_GEOMETRY"`, exact `Ring Self-intersection[lon lat]`, and `raw_wkt_excerpt` (`PII excluded`), plus an archived `_rejected.json` per affected village.
3. **Referential Integrity of the `141` Linked Owners:** Because `parcel_owners.parcel_id` has a strict `NOT NULL` Foreign Key to `parcels`, owners of rejected parcels are **not** inserted as orphans (`parcel_owners` stays `247,866` across `51,922` valid parcels). Those `141` owners remain safely in SQLite and will link cleanly once their `9` parent geometries are reviewed and corrected by a GIS engineer in QGIS/PostGIS during Phase 7.
