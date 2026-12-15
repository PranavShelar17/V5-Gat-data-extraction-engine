# ACIS V6 Phase 5.6 WGS84 Reprojection Diagnostic Report
## Sub-Nanometer UTM Boundary Pinches & Dual-CRS Remediation

**Scope:** All `51,922` `SQLITE_GAT` parcels across `117` Baramati villages (`RAW_BHUNAKSHA` vs `CANDIDATE_ALIGNED v1` vs `CANDIDATE_ALIGNED v2`).

---

## 1. Root Cause of the 6 `WGS84_REPROJECTION_DEGENERACY` Failures

In `RAW_BHUNAKSHA` (`51,922` polygons), **`0`** geometries were invalid in either `EPSG:32643` or `EPSG:4326`.  
In `CANDIDATE_ALIGNED` `version_no = 1`, **`0`** geometries were invalid in `EPSG:32643`, yet **`6` polygons across `3` adjacent shared-boundary pairs** failed `ST_IsValid(geom_wgs84)` and GeoJSON `shapely.from_geojson().is_valid`:

- **Mechanism:** Phase 5.4's solver enforced `poly.is_valid` solely in `EPSG:32643`. On 3 shared boundary pairs, local vertex snapping / straightening produced a `180°` folded hairline spike where a shared vertex lay **`4.55e-12 m` to `4.96e-11 m`** (`0.0045–0.05` nanometers) away from the adjacent boundary segment. When nonlinearly reprojected from transverse Mercator (`EPSG:32643`) to geographic `EPSG:4326` (where IEEE-754 float64 precision at `74.3°E, 18.1°N` is `~1e-10 m`), the sub-nanometer gap collapsed across zero, creating a `Self-intersection` in WGS84 and GeoJSON.

---

## 2. Exact Before (`v1`) vs. After (`v2`) Dual-CRS Diagnostics

| Village | Gat No | `v1` UTM Valid | `v1` UTM Clearance (`m`) | `v1` WGS84 Valid | `v2` UTM Valid | `v2` UTM Clearance (`m`) | `v2` WGS84 Valid | `v2` Vertex Shift (`m`) | Area `Δ%` (`v1 -> v2`) |
|---|---|---|---:|---|---|---:|---|---:|---:|
| `Palshiwadi` | `307` | `True` | `3.967e-11` | **`False`** | `True` | `0.0977` | **`True`** | `0.1000` | `-0.0096%` |
| `Palshiwadi` | `308` | `True` | `3.967e-11` | **`False`** | `True` | `0.0977` | **`True`** | `0.1000` | `+0.1762%` |
| `Waghalwadi` | `1` | `True` | `4.554e-12` | **`False`** | `True` | `0.1000` | **`True`** | `0.1000` | `-0.0179%` |
| `Waghalwadi` | `2` | `True` | `4.555e-12` | **`False`** | `True` | `0.1000` | **`True`** | `0.1000` | `+0.0202%` |
| `Sangvi` | `1` | `True` | `4.961e-11` | **`False`** | `True` | `0.0977` | **`True`** | `0.1000` | `-0.0007%` |
| `Sangvi` | `3` | `True` | `4.961e-11` | **`False`** | `True` | `0.0977` | **`True`** | `0.1000` | `+0.0027%` |

- **Exact Pairwise Area Conservation:** Because each pinch vertex was displaced once on the **shared planar graph**, opposing area deltas match to `0.0001 m²` (`Palshiwadi 307 -0.4544 m²` / `308 +0.4544 m²`; `Waghalwadi 1 -6.6478 m²` / `2 +6.6478 m²`; `Sangvi 1 -0.1758 m²` / `3 +0.1757 m²`), confirming `0.0 m` shared-boundary gap and zero overlap creation.

---

## 3. Taluka-Wide Clearance Scan & Remaining `< 5 cm` Corners (`62`)

Scanning all `117` villages (`51,922` `CANDIDATE_ALIGNED v1` polygons) for `minimum_clearance < 0.05 m` identified `531` parcels remediated cleanly into `CANDIDATE_ALIGNED version_no = 2` across `101` villages (`0` invalid in UTM or WGS84) and `62` pre-existing `< 5 cm` corners/shards across `23` villages (such as `Ambi_Khurd Gat 801`, `0.026 m²`) that could not exceed `0.05 m` clearance within the strict `<= 1.0%` area-change cap — **all `62` of which already have `geom_wgs84.is_valid = True`** (`0` WGS84-invalid polygons remain in Baramati).
