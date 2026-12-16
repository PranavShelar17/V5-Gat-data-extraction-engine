# ACIS V6 Subphase 6.3 — Tile API Validation Report

## 1. Endpoints & Contract

| Method | Endpoint | Auth | Response |
|---|---|---|---|
| `GET` | `/api/v1/tiles/{layer}/{z}/{x}/{y}.mvt` | `ALL_ROLES` | `application/vnd.mapbox-vector-tile`, `Cache-Control: private, max-age=60`, `X-ACIS-PII-Excluded: true` |
| `GET` | `/api/v1/tiles/{layer}/{z}/{x}/{y}.pbf` | `ALL_ROLES` | Alias for `.mvt` |
| `GET` | `/api/v1/tiles/villages/{village_id}/bounds` | `ALL_ROLES` | JSON `{village_id, village_code, village_name_en, bbox}` |

## 2. Verified Validation Checks (`test_phase6_3_vector_tiles.py`)
- Unauthenticated tile request -> `401 Unauthorized`.
- Disallowed layer (`parcel_owners`, `' OR 1=1 --`) -> `400 Bad Request`.
- Out-of-range zoom (`z=7`, `z=21`) and out-of-bounds XYZ (`x=999999` at `z=14`) -> `400 Bad Request`.
- Live Baramati tiles (`raw`, `v1`, `villages`) -> `200 OK` with valid non-empty MVT bytes and zero `holder_name`.
- `approved` (`0` live records) and Pacific Ocean `(14, 0, 0)` -> `200 OK` with `b""` (empty MVT).
