# 05 — Stage B Database Integrity Report

**Verification Date:** 2026-12-12  
**Database:** `acis_v6` (`127.0.0.1:5436`, Alembic Revision `89a5bd3ca9f4`)

---

## 1. Relational, Topological & Lineage Integrity Checks

| Integrity Check | SQL / Assertion Executed | Observed Result | Status |
|---|---|---|---|
| **Stage A Preservation** | `SELECT COUNT(...) WHERE village_code='272500130317510000'` | `15` parcels, `15` raw versions, `103` owners | **PASS (Unchanged)** |
| **Stage B Exactness** | `SELECT COUNT(...) WHERE village_code='272500130317870000'` | `222` parcels, `222` raw versions, `1,640` owners | **PASS** |
| **Duplicate Parcel Keys** | `GROUP BY village_id, gat_no, parcel_kind, plot_id_norm HAVING COUNT(*) > 1` | `0` duplicates | **PASS** |
| **Duplicate Geometry Versions** | `GROUP BY parcel_id, stage, source_hash HAVING COUNT(*) > 1` | `0` duplicates | **PASS** |
| **Orphaned Owner Records** | `LEFT JOIN parcels ON parcel_id IS NULL` | `0` orphans | **PASS** |
| **Lifecycle Isolation** | `WHERE stage = 'HUMAN_APPROVED'` | `0` auto-promoted rows (`237` all `RAW_BHUNAKSHA`) | **PASS** |
| **Idempotent Rerun Protection** | `create_geometry_version(idempotent_same_hash=True)` | Returns existing row on identical `(parcel_id, stage, source_hash)` | **Tested in pytest** |
| **PII Masking Verification** | Inspected JSON summary & console logs (`cf97a41c...`) | Zero `holder_name` / `khata_no` exposed | **PASS** |
