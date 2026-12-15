# 08 — Stage C Measurable Acceptance Criteria

Stage C cannot be declared complete until **every criterion below passes verified post-execution queries**:

| Validation | Measurable Acceptance Requirement | Verification Method |
|---|---|---|
| **1. Village Scope** | All `117 / 117` Baramati source villages reconciled (`108` `IMPORTED` + `9` `PARTIAL`, `0` `FAILED`), `0` Indapur/Junnar rows added, both `village_name_en` and `village_name_mr` cleanly populated (`Anjangaon` normalized) | SQL `GROUP BY` on `villages` & `ingestion_batches` |
| **2. Source Parcel Reconciliation** | `51,931` source fields = `51,922` accepted parcels (`237` pre-existing + `51,685` net new) + `9` rejected parcels | Cross-check `acis_v6` vs read-only SQLite |
| **3. Owner Reconciliation** | `248,007` source owners = `247,866` imported `parcel_owners` (`1,743` pre-existing + `246,123` net new) + `141` un-imported safely alongside the `9` rejected invalid parcels | Exact SQL sum & owner-to-parcel count match |
| **4. Zero Duplicate Imports** | `0` duplicate `(village_id, gat_no, parcel_kind, plot_id_norm)` in `parcels`; `0` duplicate `(parcel_id, stage, source_hash)` in `parcel_geometry_versions`; `0` duplicate `parcel_owners` | SQL `GROUP BY ... HAVING COUNT(*) > 1` |
| **5. Raw Geometry Integrity** | All `51,922` `RAW_BHUNAKSHA` geometries match unmodified SQLite coordinates (`source_hash` SHA-256 identical) and pass `ST_IsValid` + `NOT ST_IsEmpty` | PostGIS `ST_IsValid` & WKB hash verification |
| **6. CRS Validation & Provenance** | `0` out-of-Baramati-bounds polygons; `geom_wgs84` (`4326`) & `geom_utm` (`32643`) populated; `metadata_json` retains both `declared_crs_raw` and `interpreted_crs`; deduplicated CRS summary warnings | PostGIS bbox query + JSON report inspection |
| **7. Self-Intersection Rejection** | Exactly `9` known self-intersecting parcels logged in `ingestion_rejections` (`reason_code = 'INVALID_GEOMETRY'`) + JSON diagnostic files, zero auto-repairs, zero silent drops | `SELECT COUNT(*) FROM ingestion_rejections` |
| **8. Owner Referential Safety & PII** | `0` orphaned `parcel_owners`; zero `holder_name` or `khata_no` in console logs, `ingestion_batches`, `ingestion_rejections`, or JSON files | SQL `LEFT JOIN` + PII string scan |
| **9. Independent Village Transactions** | All `117` villages processed in separate per-village transactions with `117` Stage C `ingestion_batches` rows (`119` total including Stage A/B) | Check `ingestion_batches` count & statuses |
| **10. Retry & Idempotency** | Rerunning a completed village (e.g. `Malegaon_Khurd` & `Anjangaon`) inserts `0` duplicate parcels, `0` versions, `0` owners, and flags `0` hash conflicts | Live idempotent verification + `pytest` |
| **11. Stage A & Stage B Preserved** | Original `15` Stage A (`Anjangaon`) and `222` Stage B (`Malegaon_Khurd`) rows maintain identical `parcel_id`, `source_hash`, and owner counts | SQL comparison against Stage B baseline |
| **12. Original SQLite Untouched** | Post-Stage-C SHA-256 equals `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437` | File hash verification |
| **13. Backup & Isolated Restore** | Both pre-Stage-C and post-Stage-C `.dump` archives pass SHA-256 + `pg_restore` into isolated `acis_v6_restore_test` + clean drop | `pg_dump` / `pg_restore` test logs |
| **14. Governance & No Alignment** | `0` rows in `HUMAN_APPROVED`, `0` V4/V5/V6 alignment code edits, `0` GeoAI runs, `0` pushes without separate approval, `pytest` `100%` passing | SQL `stage='HUMAN_APPROVED'` + `git status` |
