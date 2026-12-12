# 06 — Database & Dataset Audit

## 1. SQLite Database Audit (`VERIFIED` via Read-Only URI Query)

- **Active Database:** `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` (`126,197,760 bytes` / `120.35 MB`)
- **Stale Duplicate Warning (`VERIFIED`):** `SoilPilot_Pune_District_Data/soilpilot_cadastral.sqlite` exists at `0 bytes` (empty file). Any V6 script must reject 0-byte DB paths.

### Table Inventory & Quality Metrics

| Table | Row Count | PK / Unique Keys | Foreign Keys | Geometry / Spatial Notes | Verified Data Quality |
|---|---|---|---|---|---|
| `districts` | 1 | `district_id` (PK), `district_code` (UNIQUE) | — | Pune (`27`) | Clean |
| `talukas` | 13 | `taluka_id` (PK), `(district_id, taluka_code)` | `district_id` | All 13 Pune talukas seeded | Clean |
| `villages` | 1,903 | `village_id` (PK), `giscode` (UNIQUE) | `taluka_id` | BhuNaksha `giscode` identifiers | Clean |
| `fields` | 85,386 | `field_id` (PK), `(village_id, gat_no)` | `village_id` | `geometry_wkt_wgs84` (`TEXT` WGS84 WKT), `source_crs` defaults `'EPSG:32643'` (misleading—stored geometry is `EPSG:4326`), `centroid_lat/lon`, `bbox_wgs84` | `0` missing WKT; `0` `is_valid_geom=0`; `0` `area_sqm<=0`; **`1,785` NULL `recorded_area_ha`** |
| `field_owners` | 364,113 | `owner_record_id` (PK) | `field_id` | Personal landholder records (protected—excluded from audit details) | `0` missing `holder_name`; `0` missing `khata_no` |
| `extraction_logs` | 667 | `log_id` (PK) | — | API status logs (`BhuNaksha_MH_REST`) | Historical logs |
| `village_extraction_progress` | 1,903 | `progress_id` (PK), `village_id` (UNIQUE) | `village_id` | Taluka progress tracker | Clean |

### Taluka Field Coverage in SQLite (`VERIFIED`)
- **Baramati (`13`):** `117` villages, `51,931` fields (Extent: `lon 74.2105..74.7112`, `lat 18.0475..18.3912`)
- **Indapur (`14`):** `141` villages seeded, `33,439` fields extracted
- **Junnar (`01`):** `184` villages seeded, `16` fields extracted
- **Remaining 10 Pune talukas:** `0` fields extracted

---

## 2. Spatial Dataset & Lineage Inventory

| Stage / Lineage | Location | Format & CRS | Feature / File Scope | Quality Notes |
|---|---|---|---|---|
| **Original Source** | `03_Processed_GIS/soilpilot_cadastral.sqlite` | SQLite WKT (`EPSG:4326`) | `85,386` fields (`51,931` Baramati) | Authoritative BhuNaksha vector extraction, **but** missing ~10% area (split Gats & unnumbered roads/canals) and carries ~48 m+ survey datum/sheet warps |
| **Original Village Exports** | `Pune_District_Gat_Data/{Baramati,Indapur,Junnar}/` | GeoJSON, KML, CSV (`EPSG:4326`) | `929` files | Direct per-village exports (`Baramati` 704 files, `Indapur` 219, `Junnar` 6) |
| **Manual Benchmark** | `final_gat_mmkh.kmz` (user upload referenced in `05_run_all_baramati_117.py:45`) | KMZ (`EPSG:4326`) | `225` named + `17` unnamed polygons (`215` unique after dedup) | Contains 7 duplicate Gat numbers (`100, 126, 142, 152, 212, 102, 23`) and `Gat 62` `248.4 m` outlier vs. SQLite |
| **Intermediate Checkpoints** | `05_AI_Ground_Alignment/outputs/baramati_117_villages/` | `.kml` + `.json.gz` (`EPSG:4326`) | `117` villages (`58,398` polygons) | Combines `SQLITE_GAT` (`51,934`), `SPLIT_GAT_RECOVERED` (`1,380`), `UNNUMBERED_WMS_PARCEL` (`5,084`) |
| **Satellite & Road Cache** | `05_AI_Ground_Alignment/data_cache/` | JPEG/PNG tiles (`EPSG:3857`) | Google `z18/z19`, ESRI `z18` | No imagery acquisition dates recorded in metadata |
| **Final Master Deliverables** | `kml of baramati/New_Aligned_Baramati_Boundaries/`, `Baramati_Aligned_Gat_Data/`, `Baramati_V5_Aligned_2026-12-10/` | KML, KMZ (`18.18 MB`), GPKG (`62.12 MB`), CSV (`52.55 MB`) | `117` villages, `58,398` polygons (`135,418.12 Ha` union), `51,924` Gat KMLs, `247,988` landholder rows | GPKG lacks spatial R-tree index (`gpkg_rtree_index`); `v5_reports/` logs `9,442` overlaps and `17,222` gaps |
| **Validation / Spreadsheets** | `07_Excel_Reports/` (7), `08_Data_Validation/` (2) | `.xlsx`, `.pdf` | District/village reports | Supporting audit spreadsheets |
| **Empty Placeholders** | `01_Original_Authorised_Data/`, `05_Shapefiles/` | Empty dirs | `0` files | Unused legacy directories |

---

## 3. Critical Database Gaps for V6

1. **No Versioned Geometry Lineage:** Original, intermediate, aligned, and approved geometries are overwritten in `.json.gz` files rather than versioned in PostGIS (`original_geom`, `aligned_geom`, `approved_geom` with `version_id` & `provenance`).
2. **No Spatial Indexing in SQLite/GPKG:** SQLite stores geometry as plain WKT text (`TEXT`), requiring full Python parsing per query.
3. **No GCP / Imagery Metadata Tables:** `10_Documentation/postgis_schema_soilpilot.sql` models `fields` and `field_owners` well, but lacks `ground_control_points`, `imagery_scenes`, `village_seams`, `validation_runs`, and `audit_reviews` tables required for V6.
4. **Hardcoded External User-Upload Path:** `05_run_all_baramati_117.py:45` references `C:\Users\Admin\.gemini\antigravity\brain\7ed02b22...\media_1795669823894_9ab0de4c.kmz` outside the repository—must be ingested into the canonical V6 reference archive.
