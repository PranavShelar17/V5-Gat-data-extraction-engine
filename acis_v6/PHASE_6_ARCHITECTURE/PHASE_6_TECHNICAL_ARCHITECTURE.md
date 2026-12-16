# ACIS V6 Phase 6 — Technical Architecture

**Architecture Style:** Modular Monolith API + Spatial PostGIS Core + Vector Tile Streaming + Next.js GIS Frontend + Async Worker Queue.

---

## 1. Current vs Target Architecture

### Existing (Phase 5.9 Baseline)
- **Database:** Single Docker container `acis_v6_postgis` (`postgis/postgis:16-3.4`) on `127.0.0.1:5436`.
- **Backend:** FastAPI (`app/main.py` v0.5.8) serving 8 HTTP routes + static `review_ui.html`.
- **Processing:** Synchronous CLI scripts in `acis_v6/backend/scripts/`.

### Target Phase 6 Architecture (Current Pilot Scale: 117 Villages / 51,922 Parcels)
```text
+-------------------------------------------------------------------+
|  Next.js 15 (App Router, TypeScript, Tailwind CSS, MapLibre GL)   |
|  - Dashboard, Geo Explorer, Map Workspace, Review Workbench, Admin|
+---------------------------------+---------------------------------+
                                  | HTTPS / JSON + MVT (.pbf)
                                  v
+-------------------------------------------------------------------+
|  FastAPI Backend (Python 3.11, SQLAlchemy 2, GeoAlchemy2, PyProj) |
|  - Auth & RBAC Middleware (fail-closed ACIS_AUTH_SECRET)          |
|  - Geography, Parcel, Review, GCP, Analysis, Export, Admin APIs   |
|  - PostGIS ST_AsMVT Vector Tile Server                            |
+----------------+----------------------------------+---------------+
                 |                                  |
                 v                                  v
+--------------------------------+   +------------------------------+
| PostgreSQL 16 + PostGIS 3.4.3  |   | Redis 7 + Celery Worker      |
| (acis_v6, GiST spatial index)  |   | (Analysis & Async Exports)   |
+--------------------------------+   +------------------------------+
```

---

## 2. Vector Tiles vs GeoJSON Strategy

- **Rule:** Never load all `51,922` parcels in a single GeoJSON response.
- **Map Rendering (Zoom 8–18):** Serve Mapbox Vector Tiles (`application/vnd.mapbox-vector-tile`) directly from PostGIS using `ST_AsMVTGeom` + `ST_AsMVT` with GiST spatial index filtering (`ST_Intersects(geom_wgs84, ST_TileEnvelope(z,x,y))`), returning only `parcel_id`, `gat_no`, `parcel_kind`, `stage`, `version_no`, and `review_status` (zero PII).
- **Detail Inspection:** Use GeoJSON only for single-parcel / immediate-neighbor queries (`GET /api/v1/review/parcels/{parcel_id}` or viewport-capped `<= 500` features).

---

## 3. Background Processing Architecture

- **Existing Hook:** `processing_jobs` table already has `job_id`, `scope_type`, `scope_id`, `celery_task_id`, `status`, `started_at`, `finished_at`, `runtime_sec`, `error_log`.
- **Pilot Deployment:** Add Redis 7 + 1 Celery worker container in `docker-compose.yml` for long-running Phase 4/5 analysis jobs, bulk GPKG/KMZ/PDF exports, and RTK accuracy batch calculations. Keep all Phase 4/5 Python modules (`app/gis/*`, `app/alignment/*`) unmodified and invoked as library calls.

---

## 4. Future Maharashtra-Scale Architecture (`500+` Villages / `500k+` Parcels)

1. **Tile Caching:** Nginx / Varnish or Redis MVT tile cache keyed by `(layer, z, x, y, village_version_etag)`.
2. **Read Replicas:** Route read-only map tiles, dashboard aggregations, and exports to a PostgreSQL streaming read replica.
3. **Partitioning:** Range/list partition `boundary_evidence` (`483k` rows/taluka) and `planar_edges` by `district_id` or `taluka_id` when onboarding additional districts.
4. **Object Storage:** Store generated export bundles (`GPKG`, `KMZ`, `PDF`) and satellite raster COGs in S3/MinIO with signed download URLs.
