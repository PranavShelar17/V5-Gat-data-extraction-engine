# 14 — Infrastructure, Cost, Scalability & Security Governance

## 1. Infrastructure Sizing & Deployment Tiers

> **Honesty Note:** Exact monetary cloud pricing depends on vendor region, imagery licensing terms, and user GCP collection volume and is therefore not fabricated here; hardware sizing ranges are provided instead.

### Tier 1 — Baramati Pilot MVP (117 Villages, ~58k Polygons)
- **Compute:** Single workstation or cloud VM (**8–16 vCPU, 32–64 GB RAM**, SSD `>= 250 GB`) running Docker Compose (`PostgreSQL 16 + PostGIS 3.4`, `Redis`, `2–4 Celery workers`, `FastAPI`, `Next.js`).
- **GPU:** Optional for MVP (CPU handles multi-date persistence + `lsqr` seam solver comfortably; `117` villages take ~2–4 hours across 4 parallel workers once tiles are cached).
- **Storage:** PostGIS (`~2–5 GB` including versioned geometries + topology + 7/12 tables); Tile/Raster cache (`~30–60 GB` for Google + ESRI `z18/z19` Baramati tiles).

### Tier 2 — Pune District Production (13 Talukas, 1,903 Villages, ~850k–1M Polygons)
- **Compute:** Separate DB node (**16 vCPU, 64 GB RAM**, NVMe) + autoscaling worker nodes (**16–32 vCPU**) + **1× GPU (`16–24 GB VRAM`, e.g., L4/RTX 4090)** for U-Net/DeepLabV3+ training & tiled inference.
- **Storage:** PostGIS (`~30–50 GB` partitioned by `taluka_id`/`district_id`), S3/MinIO object storage for COGs, multi-date imagery archives, and exports (`~0.5–1 TB`).

### Tier 3 — Maharashtra Scale (36 Districts, >40,000 Villages, >20M Parcels)
- **Compute:** Managed PostgreSQL/PostGIS with district-level partitioning + read replicas for MVT tile serving; Kubernetes/ECS autoscaling Celery & GPU inference pools; regional multi-UTM handling (`EPSG:32643` Western/Central MH + `EPSG:32644` Eastern Vidarbha).
- **Imagery Licensing Note:** Production/commercial Maharashtra rollout **must** replace unauthenticated `mt0..mt3` Google tile scraping with licensed commercial/government imagery APIs (e.g., NRSC/Bhuvan, NIC, Sentinel-2, or licensed Maxar/Google Maps Platform) to avoid rate-limiting and Terms-of-Service blocks.

---

## 2. Security, RBAC & Data Governance

### A. Role-Based Access Control (RBAC)
- Enforce JWT authentication + per-endpoint RBAC (`viewer`, `operator`, `gis_engineer`, `qa_approver`, `admin`).
- Separate operational permissions: only `qa_approver` or `admin` can promote `CANDIDATE_ALIGNED` → `HUMAN_APPROVED` or override `HARD` GCP conflicts.

### B. Landholder (7/12) PII Protection
- `parcel_owners` (`364,113` rows of `holder_name`, `khata_no`) stored in an access-controlled table separate from geometry tables.
- **Strict Rules:**
  1. Never send `holder_name` or `khata_no` to external LLM APIs or agent prompt logs.
  2. Public/viewer MVT tiles and diagnostic reports expose only `parcel_id`, `gat_no`, area, and validation metrics—authorized 7/12 attributes are joined only for authenticated export workflows.

### C. Operational Integrity, Audit Trails & Backups
- **Immutable Audit Logs:** Every upload, GCP edit, job parameter change, geometry promotion, and human approval writes an immutable row in `audit_logs` (`user_id`, `timestamp`, `before_hash`, `after_hash`).
- **Secure Uploads:** File size limits, extension + magic-byte validation (preventing XXE in uploaded `.kml`/`.kmz` XML parsers via `defusedxml`), and sandboxed GDAL/Shapely parsing.
- **Backup & Recovery:** Daily automated `pg_dump` + continuous WAL archiving to encrypted object storage; versioned `parcel_geometry_versions` guarantees instant rollback to `RAW_BHUNAKSHA` or prior approved checkpoints.
