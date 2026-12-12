# 00 — Phase 3 Initial Inspection Report
## ACIS V6 Local Database Foundation, PostGIS Setup & Geospatial Data Ingestion

**Date:** 2026-12-11  
**Step Executed:** Phase 3 — Steps 1 & 2 (Read-Only Repository & Environment Inspection)  
**Scope Safety Status:** Read-only inspection only. Zero existing source files, V5/V6 algorithms, databases, or deliverables modified.

---

## 1. Git & Workspace State

| Item | Verified Value |
|---|---|
| **Workspace Path** | `c:\Users\Admin\Desktop\gat data exction as per taluk` |
| **Git Branch** | `main` (tracking `v5/main`) |
| **HEAD Commit** | `27fae0a` (*"feat: SoilPilot V6 shared-arc planar graph, multi-date persistence, and vertex solver"*) |
| **Previous Commits** | `90f8ae9` (V5 engine), `1c4c137` (Pune District initial commit) |
| **Uncommitted / Untracked** | Only `V6_PHASE_1_AUDIT/` (13 docs) and `V6_PHASE_2_ARCHITECTURE/` (16 docs); zero modified tracked files |
| **`acis_v6/` Folder** | Does **not** exist yet (`Test-Path acis_v6` = `False`) |

---

## 2. Phase 1 & Phase 2 Reference Documents Inspected

All 10 required baseline documents were verified present and reviewed:
1. `V6_PHASE_1_AUDIT/MASTER_AUDIT_REPORT.md`
2. `V6_PHASE_1_AUDIT/12_PHASE_2_READINESS_REPORT.md`
3. `V6_PHASE_2_ARCHITECTURE/MASTER_V6_ARCHITECTURE_BLUEPRINT.md`
4. `V6_PHASE_2_ARCHITECTURE/04_V6_DATABASE_DESIGN.md`
5. `V6_PHASE_2_ARCHITECTURE/09_BACKEND_API_AND_FRONTEND_ARCHITECTURE.md`
6. `V6_PHASE_2_ARCHITECTURE/10_DATA_INGESTION_AND_GCP_STRATEGY.md`
7. `V6_PHASE_2_ARCHITECTURE/11_V5_V6_MIGRATION_STRATEGY.md`
8. `V6_PHASE_2_ARCHITECTURE/12_V6_QUALITY_AND_ACCEPTANCE_FRAMEWORK.md`
9. `V6_PHASE_2_ARCHITECTURE/13_V6_IMPLEMENTATION_ROADMAP.md`
10. `V6_PHASE_2_ARCHITECTURE/15_PHASE_3_READINESS_REPORT.md`

*Additional database artifacts inspected read-only:*
- `SoilPilot_Pune_District_Data/10_Documentation/postgis_schema_soilpilot.sql` (114 lines; defines `districts`, `talukas`, `villages`, `fields`, `field_owners`, `extraction_logs`, and `v_soilpilot_farm_boundaries` — lacks geometry versioning, planar topology, GCP, boundary evidence, seam, job, validation, review, and RBAC tables).
- `.gitignore` (excludes `*.sqlite`, `.venv/`, `**/.venv/`, large `.zip`/`.gpkg`/`.kmz` deliverables, `data_cache/`; does **not** yet list `.env` or `acis_v6/database/backups/`).

---

## 3. Local Machine, Software & Environment Availability

| Component | Status | Verified Version / Details | Notes |
|---|---|---|---|
| **Operating System** | Available | Microsoft Windows 11 Pro (`10.0.26300`, Build `26300`) | Healthy |
| **Hardware Resources** | Available | `31.69 GB` RAM (`17.1 GB` free), `306.93 GB` free on `C:` | Ample capacity for Docker + PostGIS |
| **Docker CLI & Compose** | Installed | Docker `29.7.2`, Docker Compose `v5.5.1` | Found at `C:\Users\Admin\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe` |
| **Docker Desktop App** | Installed (Stopped) | `Docker Desktop.exe` present; WSL2 distro `docker-desktop` is `Stopped` (`Version 2`) | Daemon pipe `//./pipe/dockerDesktopLinuxEngine` not active until started |
| **Native PostgreSQL** | Not Installed | No PostgreSQL service, `psql`, `pg_ctl`, `Program Files\PostgreSQL`, or Registry entry found; port `5432` free | Zero port conflict; `dsm_soil_health` does not exist locally |
| **PostGIS** | Not Installed | No local Postgres/PostGIS instance running yet | Will be provided cleanly via pinned Docker image `postgis/postgis:16-3.4` |
| **GDAL / OGR** | Installed via QGIS | `C:\Program Files\QGIS 3.44.15\bin\ogrinfo.exe` & `QGIS 4.2.2\bin\ogrinfo.exe` (`GDAL 3.13.3`) | Also QGIS `4.2.3` installed; GDAL CLI available without extra OS install |
| **System Python** | Installed | Python `3.14.7` (default) and Python `3.11.9` (`py -3.11`) | Neither has SQLAlchemy/GeoAlchemy2/Alembic/psycopg installed |
| **Existing Alignment `.venv`** | Installed | `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/.venv` (Python `3.11.9`) | Contains `numpy==2.4.6`, `pyproj==3.7.2`, `scipy==1.17.1`, `shapely==2.2.0` — lacks `sqlalchemy`, `geoalchemy2`, `alembic`, `psycopg`, `fastapi`, `pydantic` |

---

## 4. Existing Data Sources & Format Inventory

Recursive workspace scan (excluding `.venv/` and `.git/`):

| Format | Count / Path | Notes & Quality Hazards |
|---|---|---|
| **`.sqlite`** | `2` files | **Active:** `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` (`126,197,760 B` / `120.35 MB`). **Stale Hazard:** `SoilPilot_Pune_District_Data/soilpilot_cadastral.sqlite` (`0 B` empty file — must be rejected by ingestion checks). |
| **`.kml`** | `114,930` files | Per-village and per-Gat KML exports across `Baramati_Aligned_Gat_Data/`, `kml of baramati/`, `Pune_District_Gat_Data/`, etc. |
| **`.geojson`** | `8,373` files | Village exports in `Pune_District_Gat_Data/` (`Baramati`, `Indapur`, `Junnar`). |
| **`.kmz`** | `7` files | Master KMZs + `Pinglewasti` / dated deliverables. *(Note: `final_gat_mmkh.kmz` path referenced by V5/V6 scripts points outside workspace to `.gemini/brain/7ed02b22...`)* |
| **`.gpkg`** | `4` files | Master Baramati GeoPackages (audit noted missing `gpkg_rtree_index`). |
| **`.shp` / `.tif`** | `0` files | No Shapefiles or GeoTIFFs currently in repo (raster tiles are JPEG/PNG in `data_cache/`). Ingestion framework will still support SHP & TIFF metadata safely. |

### Read-Only SQLite Inspection (`soilpilot_cadastral.sqlite`)
- **Tables Verified:** `districts` (1), `talukas` (13), `villages` (1,903), `fields` (85,386), `field_owners` (364,113), `extraction_logs` (667), `village_extraction_progress` (1,903).
- **CRS Verification (`CRITICAL`):**
  - Every row in `fields` (`85,386 / 85,386`) stores `source_crs = 'EPSG:32643'` as metadata, **while the actual geometry column `geometry_wkt_wgs84`** stores longitude/latitude coordinates in **`EPSG:4326`** (e.g., `MULTIPOLYGON(((74.5136465 18.1335315, ...)))`, centroid `74.5135678, 18.1336938`).
  - **Baramati Projected CRS Decision:** Baramati (`lon 74.21..74.71°E`, `lat 18.05..18.39°N`) and western/central Maharashtra lie squarely within **UTM Zone 43N (`EPSG:32643`)**. V6 ingestion must record `stored_crs = EPSG:4326` and `native_projected_crs = EPSG:32643` explicitly via `pyproj` (instead of overwriting `geom_wgs84` or mislabeling `EPSG:4326` coordinates as `EPSG:32643`), populating both `geom_wgs84` (`4326`) and `geom_utm` (`32643`).
- **Sensitive PII Confirmed:** `field_owners` holds `holder_name` and `khata_no` for `364,113` rows — must be isolated from logs, sample outputs, reports, and LLM prompts.

---

## 5. Conflicts / Gaps Between Phase 2 Design & Actual Environment

1. **Directory Layout Alignment:** Phase 2 (`11_V5_V6_MIGRATION_STRATEGY.md`) sketched `acis_v6/gis_processing/...`, whereas Phase 3 Section 7 specifies a clean backend-first foundation (`acis_v6/backend/app/{core,database,models,schemas,services,ingestion,validation,api}/`, `acis_v6/backend/{migrations,tests,requirements.txt}`, `acis_v6/database/{docker-compose.yml,init,backups,README.md}`, `acis_v6/data/{staging,rejected,reports}`, `acis_v6/docs`, `acis_v6/.env.example`). Phase 3 will implement the Section 7 layout while keeping clean package seams for Phase 4+ GIS modules.
2. **Entity vs. Table Count (`18` vs `19`):** Phase 2 `04_V6_DATABASE_DESIGN.md` numbers 18 entities, where Item 18 groups **`users & audit_logs`** together. Separating them properly yields **19 PostgreSQL tables** (plus optional `ingestion_batches`/`validation_logs` audit metadata to support Section 6 staging & rejection tracking). This will be formally reconciled in Step 4 (`01_DATABASE_SCHEMA_REVIEW.md`).
3. **Python Package Isolation:** Existing `05_AI_Ground_Alignment/.venv` runs Python `3.11.9` and must remain untouched so V5/V6 scripts stay intact. Phase 3 should create a dedicated virtual environment `acis_v6/backend/.venv` using Python `3.11.9` (`py -3.11 -m venv`) for maximum binary wheel stability across GeoAlchemy2/Shapely/PyProj/Psycopg.
4. **Docker Daemon State:** Docker Desktop is installed (`29.7.2`) but not running. Starting Docker Desktop is required before creating the local PostgreSQL 16 + PostGIS 3.4 container.

---

## 6. Proposed Implementation Sequence (After Approval)

1. **Step 3–4 (Next Gate):** Obtain user approval for Docker Desktop startup + isolated `acis_v6` DB + dedicated `acis_v6/backend/.venv`; complete `01_DATABASE_SCHEMA_REVIEW.md` (all 19 tables, FKs, constraints, PII rules, ER diagram).
2. **Step 5–7:** Create `acis_v6/` foundation, `.env.example`, `.gitignore` rules, `database/docker-compose.yml` (`postgis/postgis:16-3.4-alpine` or `postgis/postgis:16-3.4`), start Docker Desktop, launch `acis_v6` PostgreSQL container on localhost (`127.0.0.1:5432`), verify `postgis` & `postgis_topology`.
3. **Step 8:** Initialize `acis_v6/backend/.venv`, configure SQLAlchemy 2 + GeoAlchemy2 + Psycopg 3 + Alembic, review and apply initial migration.
4. **Step 9–11:** Build modular ingestion pipeline (`SQLite RO`, `KML/KMZ`, `GeoJSON`, `SHP`, `GPKG`, `TIFF metadata`), explicit `pyproj` CRS validation (`4326 <-> 32643`), geometry/ID validation, and run **Stage A** on a small sample (`~20` records) + test isolated backup & restore on a temporary test database (`acis_v6_restore_test`).
5. **Step 12–14:** Present Stage B representative-village plan for approval; finalize automated pytest suite and all 11 reports in `V6_PHASE_3_DATABASE/`.

---

## 7. Risks & Decisions Requiring User Confirmation

- **Decision 1 (Local DB Choice):** Confirm **Option A — Docker Desktop (`postgis/postgis:16-3.4` pinned image, local-only `127.0.0.1:5432`)** instead of installing native Windows PostgreSQL. *(Recommended: cleaner, zero OS clutter, already installed on PC).*
- **Decision 2 (Docker Startup & Dedicated Venv):** Approve starting Docker Desktop and creating a fresh virtual environment inside `acis_v6/backend/.venv` (Python `3.11.9`) so the existing `05_AI_Ground_Alignment/.venv` stays untouched.
- **Decision 3 (Schema Refinement):** Approve splitting Phase 2 Item 18 (`users & audit_logs`) into separate `users` and `audit_logs` tables (plus `ingestion_runs` / `ingestion_rejections` staging tables for non-silent ingestion tracking in Step 4).
