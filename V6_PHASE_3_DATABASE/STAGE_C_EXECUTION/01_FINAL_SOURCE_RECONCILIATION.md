# 01 — Final Stage C Source Reconciliation (`acis_v6` vs. SQLite)

**Audit Date:** 2026-12-14  
**Gate Status:** **Gate A — Read-Only Inspection & Reconciliation Only (Zero DB Writes Executed)**  
**Container Verified:** `acis_v6_postgis` (`postgis/postgis:16-3.4`, `127.0.0.1:5436`, healthy)  
**PostgreSQL / PostGIS / Alembic:** PostgreSQL `16.4`, PostGIS `3.4.3`, `postgis_topology 3.4.3`, Alembic `89a5bd3ca9f4 (head)`

*(Documentation Note: Reference folder `V6_PHASE_3_DATABASE/STAGE_C_READINESS/` does not exist; prior readiness review is stored at `V6_PHASE_3_DATABASE/STAGE_C_READINESS_REVIEW.md` and was inspected.)*

---

## 1. Source Integrity (`soilpilot_cadastral.sqlite` — Read-Only `?mode=ro`)

| Metric | Verified Value |
|---|---|
| **Source File** | `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` (`126,197,760 bytes`) |
| **Verified SHA-256** | `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437` *(unchanged from Stage A/B)* |
| **Target Filter** | `taluka_code = '13'` (Baramati Taluka only — Indapur & Junnar excluded) |
| **Baramati Villages** | `117` (`117` unique `village_code`, `117` unique `giscode`, `0` blank Marathi names, `117 / 117` unique English mappings in `BARAMATI_VILLAGE_NAMES`) |
| **Baramati Source Parcels (`fields`)** | `51,931` (`MultiPolygon`, `0` empty, `0` blank `gat_no`, `0` duplicate keys, `418` nullable `recorded_area_ha = NULL`) |
| **Baramati Source Raw Area (`SUM(area_sqm)`)** | `123,592.5513 Ha` (`123,538.4454 Ha` valid + `54.1059 Ha` across `9` self-intersecting polygons) |
| **Baramati Source 7/12 Owners (`field_owners`)** | `248,007` (`141` linked to the `9` invalid parcels; `247,866` linked to `51,922` valid parcels) |

---

## 2. Live `acis_v6` Database Reconciliation

| Scope | Villages | Parcels (`parcels`) | Raw Geom Versions | Linked Owners (`parcel_owners`) | Batches | Rejections |
|---|---:|---:|---:|---:|---:|---:|
| **Live DB Total (`acis_v6` Today)** | **`2`** | **`237`** | **`237`** | **`1,743`** | **`2`** | **`0`** |
| — Stage A (`Anjangaon`, `272500130317510000`) | `1` *(partially loaded)* | `15` of `300` | `15` | `103` of `1,614` | `1` | `0` |
| — Stage B (`Malegaon_Khurd`, `272500130317870000`) | `1` *(complete)* | `222` of `222` | `222` | `1,640` of `1,640` | `1` | `0` |
| **SQLite Baramati Source Total** | **`117`** | **`51,931`** | — | **`248,007`** | — | — |
| **Strict Geometry Rejections (`Ring Self-intersection`)** | *(inside 9 villages -> `PARTIAL`)* | **`9`** | `0` inserted | **`141`** *(un-imported safely alongside invalid parent parcel)* | — | **`9`** |
| **Remaining Valid Additions Needed in Stage C** | **`+115` new villages** | **`+51,685` net new** (`+285` in Anjangaon + `+51,400` in 115 villages) | **`+51,685` net new** | **`+246,123` net new** (`+1,511` in Anjangaon + `+244,612` in 115 villages) | **`+117` per-village batches** | **`+9`** |
| **Expected Post-Stage-C Total (`acis_v6`)** | **`117`** | **`51,922`** | **`51,922`** | **`247,866`** | **`119`** *(2 prior + 117)* | **`9`** |

*(Verification Note: Every single one of the `237` existing `(village_code, gat_no)` rows in `acis_v6` was cross-checked hash-for-hash against SQLite: `237 / 237` match exact `WKB` SHA-256 and `legacy_sqlite_field_id`, with `0` conflicts.)*
