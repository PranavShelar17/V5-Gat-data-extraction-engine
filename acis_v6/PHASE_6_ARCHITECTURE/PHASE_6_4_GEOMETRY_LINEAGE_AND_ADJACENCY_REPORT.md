# ACIS V6 Subphase 6.4 — Geometry Lineage & Adjacency Report

- **Version Lineage:** Displays all `parcel_geometry_versions` (`RAW_BHUNAKSHA`, `CANDIDATE_ALIGNED v1`, `CANDIDATE_ALIGNED v2`, and `HUMAN_APPROVED` only when genuine records exist — currently `0`) with `area_sqm`, `area_change_pct`, `is_valid_geom`, `source_authority`, and `source_hash`.
- **Adjacency & Topology:** Reads `parcel_adjacencies` (`SHARED_EDGE`, `VERTEX_TOUCH`, `OVERLAP`, `NEAR_MISS`, `shared_boundary_len_m`, `is_cross_village`), `geometry_quality_issues`, and `topology_issues` without auto-clipping or proximity guessing.
- **Map Integration:** `MapWorkspace.tsx` supports `?village_id=...&parcel_id=...`, sets parcel layers to `minzoom: 12`, highlights selected parcels, and links directly to `/parcels/[id]`.
