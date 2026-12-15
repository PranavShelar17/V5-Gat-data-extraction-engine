# Phase 4.1 Environment & GIS Compatibility Validation

**Environment Inspected:** `acis_v6/backend/.venv` (Python `3.11.9`, Windows 11 Pro)  
**Legacy V5 `.venv` Status:** `SoilPilot_Pune_District_Data/05_AI_Ground_Alignment/.venv` **completely untouched** (timestamp unchanged `2026-11-26`).  
**Packages Installed During Phase 4.1:** **`0`** (zero unnecessary packages installed).

---

## 1. Verified Installed Core Packages & Underlying C Libraries

| Python Package | Version | Underlying Engine / Version | Role in Phase 4 | Need More Packages? |
|---|---|---|---|---|
| `shapely` | `2.2.0` | **GEOS `3.14.1`** | `unary_union`, `polygonize`, `STRtree` (`dwithin` & `intersects`), OGC validity, morphometrics | **Ready (Built-in)** |
| `pyproj` | `3.7.2` | **PROJ `9.5.1`** | Dynamic UTM projections (`EPSG:4326 <-> 32643 / 32644`) | **Ready (Built-in)** |
| `pyogrio` | `0.13.0` | **GDAL `3.12.4`** | Fast vector I/O for GPKG (with R-tree index), GeoJSON, Shapefile | **Ready (Built-in)** |
| `numpy` | `2.4.6` | — | Vectorized coordinate arrays & compactness math | **Ready (Already Installed)** |
| `SQLAlchemy` | `2.0.59` | — | ORM & pooled transactional DB sessions | **Ready** |
| `GeoAlchemy2` | `0.17.1` | — | PostGIS `Geometry` WKB/EWKB mapping | **Ready** |
| `psycopg` + binary | `3.2.13` | libpq | PostgreSQL 16 driver | **Ready** |
| `alembic` | `1.20.1` | — | Schema migration tracking (Phase 4.8) | **Ready** |
| `fastapi` | `0.168.0` | Starlette `1.10.0` | Future API routers & health checks | **Ready** |
| `pytest` | `8.4.2` | anyio `4.16.0` | Automated unit & integration suite | **Ready** |

### Packages Evaluated & Confirmed Unnecessary Right Now
- **`geopandas` (`NOT installed`):** Unnecessary overhead while `pyogrio` + `shapely 2.2.0` handle GeoPackage/GeoJSON/Shapefile streaming natively without pulling `pandas`.
- **`networkx` (`NOT installed`):** Pure stdlib `collections.deque` BFS handles connected components cleanly (`< 15` lines); `networkx` remains optional only if advanced cycle-basis analysis is later requested.
- *(System Note: QGIS `GDAL 3.13.3` CLI `ogrinfo.exe` also remains available outside `.venv`.)*

---

## 2. Live Compatibility Test Results (`test_shapely_pyproj_pyogrio_postgis_compatibility`)

1. **PostGIS `3.4.3` <-> Shapely `2.2.0` Round-Trip:** Loaded real `RAW_BHUNAKSHA` sample parcel (`geom_wgs84` + `geom_utm`) read-only from `acis_v6` (`127.0.0.1:5436`) -> `is_valid=True`, area delta `< 0.05 m²`.
2. **PyProj `3.7.2` vs Stored PostGIS `EPSG:32643`:** Forward-projected sample `geom_wgs84` -> `geom_utm`; area agreement **`< 0.001 m²`** (`< 1e-3`). Dynamic `resolve_utm_epsg` confirmed `74.513E -> 32643` and `79.088E -> 32644`.
3. **Pyogrio `0.13.0` (`GDAL 3.12.4`) GeoPackage Spatial Index:** Exported `MultiPolygon` test layer to temp `.gpkg` and verified SQLite `rtree_*` spatial index tables were automatically generated.
