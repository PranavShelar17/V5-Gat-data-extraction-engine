# 07 — Stage C Storage & Performance Estimate (Data-Driven)

**Baseline Measured On:** `acis_v6` Stage B (`2` villages, `237` parcels, `237` geometry versions, `1,743` owners -> `18,969,059 bytes` / `18 MB`)  
**Host Disk Space Available (`C:`):** `303.37 GB` free (`237.61 GB` used)

---

## 1. Why the Preliminary Estimate (`250–350 MB`) Needed Measurement

- Measured WKT string lengths in `soilpilot_cadastral.sqlite` (`51,931` Baramati rows):
  - Stage A+B `237` parcels averaged **`676.4` WKT chars/polygon**.
  - All `51,931` Baramati parcels average **`388.1` WKT chars/polygon** (`57.4%` of Stage A/B complexity; max `28,163` chars).
- Using actual measured PostgreSQL bytes from `pg_stat_user_tables` and `pg_relation_size`:
  - `parcel_geometry_versions` (`237` rows): `311,296 B` heap + `122,880 B` TOAST/meta (`~1,832 B/row` before scaling; **`~1,052 B/row`** scaled to `388.1` WKT chars) + `114,688 B` across `7` indexes (`4 GIST` + `3 B-tree`).
  - `parcel_owners` (`1,743` rows): `303,104 B` heap + `40,960 B` overhead (`~197 B/row`) + `155,648 B` across `3` B-tree indexes (`~89 B/row`).
  - `parcels` (`237` rows): `40,960 B` heap + `24,576 B` overhead (`~276 B/row`) + `81,920 B` across `4` B-tree indexes.

---

## 2. Itemized Post-Stage-C Storage Projection (`51,922` Accepted Parcels, `247,866` Owners)

| Component | Measured Projection (`Complexity-Adjusted`) | Conservative Upper Bound (`Unadjusted Stage B Rate`) | Notes |
|---|---:|---:|---|
| **Base + `spatial_ref_sys` + empty tables** | `~18.0 MB` | `~18.0 MB` | Already allocated (`7.32 MB` `spatial_ref_sys`) |
| **1. Parcel Table (`parcels`, heap)** | `~11–14 MB` | `~15 MB` | `~51,922` rows |
| **2. Geometry Version Data (`parcel_geometry_versions`, heap + TOAST dual `geom_wgs84` + `geom_utm`)** | `~55–65 MB` | `~95–110 MB` | WKB + PostGIS bounding box + TOAST for complex rings |
| **3. Owner Table (`parcel_owners`, heap)** | `~48–52 MB` | `~52 MB` | `~247,866` rows (7/12 text fields) |
| **4. GIST Spatial Indexes (`4` on `parcel_geometry_versions` + `1` on `villages`)** | `~14–18 MB` | `~20 MB` | Includes partial `WHERE is_current = TRUE` GISTs |
| **5. B-Tree Indexes (`parcels`, `parcel_geometry_versions`, `parcel_owners`, `ingestion_batches`)** | `~35–42 MB` | `~45 MB` | `10` active populated B-tree indexes |
| **6. Ingestion Batches (`119` rows) & Rejections (`9` rows)** | `< 0.5 MB` | `< 0.5 MB` | Deduplicated CRS summaries (`< 1 KB/village`) |
| **7. Transaction / WAL / Autovacuum Peak Overhead** | `~40–60 MB` | `~80 MB` | Transient WAL segments & page fill factor |
| **8. Temporary Staging & JSON Reports (`acis_v6/data/`)** | `< 2 MB` | `< 5 MB` | `117` tiny batch summaries + `9` rejection JSONs |
| **9. Backup Storage (`pre_stage_c` + `post_stage_c` `.dump`)** | `~35–55 MB` | `~70 MB` | Compressed PostgreSQL `pg_dump -Fc` |
| **Estimated Steady-State Live DB Size (`acis_v6`)** | **`~185–215 MB`** | **`~245–265 MB`** | Comfortably `< 350 MB` preliminary estimate |
| **Estimated Peak Disk Usage (DB + WAL + Backups)** | **`< 350 MB`** | **`< 450 MB`** | `< 0.15%` of **`303.37 GB` free space on `C:`** |

---

## 3. Runtime & Batching Strategy

- **Measured Stage B Throughput:** `222` parcels + `1,640` owners in **`2.408 s`** (`~92 parcels/s`, including SQLite reads, `pyproj` transforms, and per-row ORM flushes).
- **Projected Stage C Runtime (`117` independent village transactions):**
  - Baseline ORM loop: **`~8.5–10.5 minutes`** across `51,931` fields (`~4–5 s` average per village).
  - With per-village in-memory prefetch of existing `(gat_no, parcel_kind, plot_id_norm)` keys & `source_hash` before inserting new rows (avoiding `~100k` redundant single-row `SELECT`s while keeping `1` clean `session_scope()` transaction per village): **`~2.5–4.5 minutes`** total with **zero compromise to transaction safety or idempotency**.
