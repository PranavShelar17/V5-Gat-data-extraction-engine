# 02 — Module 1: Raw Geometry Management Engine Design

**Target Package:** `acis_v6/backend/app/gis/raw_geometry.py`  
**Implementation Stage:** **Phase 4.2**

---

## 1. Responsibilities & Strict Non-Overwrite Mandate

Module 1 provides the single controlled entry point for loading, projecting, and creating immutable processing copies from PostGIS `RAW_BHUNAKSHA` records:

1. **Read-Only Fetch of `RAW_BHUNAKSHA`:** Queries `parcels` + `parcel_geometry_versions` (`stage = 'RAW_BHUNAKSHA'`) ordered deterministically by `(village_id, parcel_id)`.
2. **Immutable Processing Copies:** Returns detached Shapely / `RawParcelFeature` dataclasses containing `parcel_id`, `village_id`, `gat_no`, `parcel_kind`, `recorded_area_ha`, `source_hash`, `wgs84_geom`, `utm_geom`, `metric_epsg`, `recorded_area_sqm`, `measured_area_sqm`, and `source_crs_original`. Original `RAW_BHUNAKSHA` rows are **never updated or deleted**.
3. **Versioned Working Copies (`PROCESSING_COPY` / `PLANAR_RAW`):** Any candidate working copy generated downstream attaches to `algorithm_version`, `run_id`, and `created_at` metadata linking back to its exact `RAW_BHUNAKSHA.geom_version_id`.
4. **Adaptive Maharashtra UTM Zone Selection:** Never hardcodes `EPSG:32643`. Computes centroid longitude $\lambda$ per village/parcel (`zone = floor((lon + 180) / 6) + 1`, northern hemisphere `EPSG = 32600 + zone`):
   - `72°–78° E` (Pune/Baramati/Western MH) -> **`EPSG:32643`**
   - `78°–84° E` (Vidarbha/Marathwada east -> eastern MH) -> **`EPSG:32644`**
   All metric area, perimeter, edge length, gap, overlap, and seam calculations execute strictly in the resolved local UTM projection.

---

## 2. Core Data Structures & Flow

```python
@dataclass(frozen=True)
class RawParcelContext:
    parcel_id: int
    village_id: int
    village_code: str
    giscode: str
    gat_no: str
    parcel_kind: str
    geom_version_id: int
    source_hash: str
    source_crs_original: str
    metric_epsg: int
    geom_wgs84: BaseGeometry
    geom_utm: BaseGeometry
    measured_area_sqm: float
    perimeter_m: float
    recorded_area_ha: float | None
```

- **Lineage Verification Check:** On load, re-computes `SHA-256(geom_wgs84.wkb)` and asserts equality with stored `source_hash` (flagging silent storage drift immediately).
- **Empty / Rejection Inclusion (`Audit-Complete`):** Also provides `load_village_rejections(village_id)` reading `ingestion_rejections` so rejected raw polygons (like the `9` SQLite self-intersections) appear explicitly in quality audits and visualization layers.
