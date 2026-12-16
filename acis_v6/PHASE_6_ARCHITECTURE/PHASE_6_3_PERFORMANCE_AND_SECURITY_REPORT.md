# ACIS V6 Subphase 6.3 — Performance & Security Report

## 1. Measured PostGIS MVT Tile Performance (`Baramati Live DB`)

| Layer | Zoom | Tile `(x, y)` | Payload Size | Generation Time |
|---|---:|---|---:|---:|
| `villages` | `z=10` | `(723, 459)` | `6,840` bytes | `28.81 ms` |
| `seams` | `z=12` | `(2895, 1837)` | `5,044` bytes | `17.41 ms` |
| `raw` | `z=12` | `(2895, 1837)` | `203,680` bytes | `150.79 ms` |
| `raw` | `z=14` | `(11582, 7348)` | `10,920` bytes | `3.95 ms` |
| `v1` | `z=14` | `(11582, 7348)` | `11,061` bytes | `3.68 ms` |
| `v2` | `z=14` | `(11582, 7348)` | `429` bytes | `1.67 ms` |
| `raw` | `z=16` | `(46330, 29395)` | `1,492` bytes | `1.52 ms` |

## 2. Spatial Index Verification (`EXPLAIN ANALYZE`)
- Plan: `Index Scan using idx_parcel_geometry_versions_geom_wgs84 on parcel_geometry_versions g`
- Planning Time: `0.116 ms` | Execution Time: `0.277 ms` (`109` rows, `shared hit=148`).

## 3. Security Verification
- Parameterized SQL + strict `ALLOWED_TILE_LAYERS` allowlist prevents SQL injection (`' OR 1=1 --` -> `400`).
- `ALL_ROLES` RBAC enforced (`401` unauthenticated); zero `parcel_owners` fields queried or returned.
