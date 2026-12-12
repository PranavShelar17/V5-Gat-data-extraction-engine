# 03 — Stage B Import Report (`Malegaon_Khurd`)

**Execution Script:** `acis_v6/backend/scripts/run_stage_b_malegaon_khurd.py`  
**Batch ID:** `cf97a41c-9b25-4177-b93a-1cb773a8d204`  
**Status:** `IMPORTED`  
**Execution Timestamp:** `2026-12-12 16:33:47` (local) / `11:03:44 UTC`  
**Runtime:** `2.408 seconds`

---

## 1. Execution Counts

| Metric | Count | Notes |
|---|---|---|
| **Target Filter** | `village_code = '272500130317870000'` | Strict single-village filter |
| **Total Features Read** | `222` | Read-only SQLite extraction |
| **Accepted Features** | `222` | Zero drops |
| **Rejected Features** | `0` | Recorded zero rejections in `ingestion_rejections` |
| **Parcels Created (`parcels`)** | `222` | Identity `(village_id, gat_no, 'SQLITE_GAT', '')` |
| **Geometry Versions Created** | `222` | `stage = 'RAW_BHUNAKSHA'`, `source_authority = 'AUTHORITATIVE_VECTOR'` |
| **7/12 Owner Rows Imported** | `1,640` | Inserted solely into `parcel_owners`; zero PII in logs/JSON |
| **PII-Free Summary Report** | `acis_v6/data/reports/cf97a41c-9b25-4177-b93a-1cb773a8d204_summary.json` | Verified `"pii_exposed_in_report": false` |

---

## 2. Database Totals Before vs. After Stage B

| Table | Before Stage B (Stage A Baseline) | After Stage B | Change |
|---|---|---|---|
| `villages` | `1` (`Anjangaon`) | `2` | `+1` (`Malegaon_Khurd`) |
| `parcels` | `15` | `237` | `+222` |
| `parcel_geometry_versions` | `15` | `237` | `+222` (`RAW_BHUNAKSHA`) |
| `parcel_owners` | `103` | `1,743` | `+1,640` |
| `ingestion_batches` | `1` | `2` | `+1` |
| `ingestion_rejections` | `0` | `0` | `0` |
