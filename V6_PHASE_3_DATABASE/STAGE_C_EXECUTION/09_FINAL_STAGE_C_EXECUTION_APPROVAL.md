# 09 — Final Stage C Execution Approval Report

**Gate A Audit Date:** 2026-12-14  
**Execution Status:** **NO BULK IMPORT PERFORMED — STOPPED AT USER APPROVAL GATE**

---

## 1. Consolidated Pre-Execution Summary

| Item | Verified Gate A Value |
|---|---|
| **Target Scope** | **Baramati Taluka (`taluka_code = '13'`) only** — all `117` villages cleanly into `acis_v6` (`127.0.0.1:5436`), stage `RAW_BHUNAKSHA` (`EPSG:4326` + `EPSG:32643`) |
| **Source Villages Verified** | **`117`** unique `village_code` & `giscode`, `117 / 117` unique Marathi & English (`BARAMATI_VILLAGE_NAMES`) names |
| **Exact Source Parcel Count** | **`51,931`** (`fields`, `123,592.5513 Ha` raw, `418` with nullable `recorded_area_ha = NULL`) |
| **Exact Source Owner Count** | **`248,007`** (`field_owners`, stored PII-isolated in `parcel_owners`) |
| **Existing Live DB Reconciliation** | **`2` villages, `237` parcels, `237` geometry versions, `1,743` owners, `2` batches** (`Anjangaon` `15/300` parcels, `103/1,614` owners; `Malegaon_Khurd` `222/222` parcels, `1,640/1,640` owners) — **`237 / 237` exact `source_hash` matches (`0` conflicts)** |
| **Strict Self-Intersection Rejections** | **`9` `Ring Self-intersection` polygons (`54.1059 Ha`)** across `9` villages (`Naroli 113`, `Shirsuphal 179`, `Parwadi 835`, `Tandulwadi 253`, `Tardoli 352`, `Vadgaon_Nimbalkar 83`, `Hol 6`, `Nimbut 292`, `Vanjarwadi 24`), linked to **`141` source owners** cleanly excluded without orphan rows |
| **Expected Net New Stage C Inserts** | **`+115` new villages** (`+Anjangaon` name normalization `'अंजनगांव' -> 'Anjangaon'`), **`+51,685` new parcels & raw versions** (`+285` Anjangaon + `+51,400` in 115 villages), **`+246,123` new owners** |
| **Expected Post-Stage-C Live Totals** | **`117` villages (`108 IMPORTED` + `9 PARTIAL`), `51,922` accepted parcels & raw versions, `247,866` owners, `9` traceable `ingestion_rejections`, `119` total `ingestion_batches`** |
| **CRS Validation Readiness** | `100%` of `51,931` rows verified in Baramati WGS84 envelope (`lon 74.2099–74.7115°E, lat 18.0466–18.3914°N`); CRS warning deduplication fixed and verified (`9 / 9` pytest passing); Gate B will store both `declared_crs_raw` and `interpreted_crs` in `metadata_json` |
| **Backup & Recovery Plan** | Stage A (`122,195 B`) & Pre-Stage-B (`122,195 B`) backups intact; mandatory fresh timestamped `pg_dump -Fc` + isolated `acis_v6_restore_test` verification runs BEFORE Gate B inserts begin |
| **Measured Storage & Disk Plan** | Steady-state DB projected at **`~185–215 MB`** (`< 265 MB` upper bound), peak disk **`< 450 MB`** vs **`303.37 GB` free on `C:`** |
| **Original SQLite Checksum** | `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437` (`?mode=ro` read-only locked) |

---

## 2. Known Risks & Pre-Gate-B Actions Planned

1. **Per-Village Transaction Runtime & Hash-Conflict Guard:** Before executing Gate B across `117` independent village transactions, the Stage C script will prefetch existing `(gat_no, parcel_kind, plot_id_norm)` keys + `source_hash` per village (distinguishing `newly_imported`, `already_existing`, and `hash_conflict` explicitly) and normalize `Anjangaon`'s `village_name_en`.
2. **9 Invalid Polygons Left Un-Repaired:** `141` linked owner rows on those `9` invalid parcels stay safely in read-only SQLite until manual topological repair of the `9` polygons in Phase 7/QGIS review.
3. **Out of Scope Enforced:** Zero alignment, warping, snapping, overlap clipping, GeoAI runs, Indapur/Junnar imports, or unapproved GitHub pushes.

---

## 3. Required Gate B Approval Prompt

> **Stage C pre-execution review is complete. No bulk import has been performed. Do you explicitly approve importing the remaining Baramati cadastral data into ACIS V6?**
