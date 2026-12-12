# 02 — Pre-Stage B Backup Verification Report

**Timestamp:** `2026-12-12 16:33:08`  
**Container:** `acis_v6_postgis` (`127.0.0.1:5436`)  
**Database Backed Up:** `acis_v6` (Stage A baseline: `1` village, `15` parcels, `15` geometry versions, `103` owners)

---

## 1. Backup Artifact Details

| Field | Verified Value |
|---|---|
| **Backup File Path** | `acis_v6/database/backups/acis_v6_pre_stage_b_20261212_163308.dump` |
| **Format** | PostgreSQL Custom Compressed Archive (`pg_dump -Fc`) |
| **File Size** | `122,195 bytes` |
| **SHA-256 Checksum** | `3C2CB5D20CF6D09E4E48CD121012EF7CB3D172EB7F81093F7F1A5811975F2107` |
| **Archive TOC Check (`pg_restore --list`)** | `240` valid archive entries listed without error |
| **Existing Stage A Backup Modified?** | `No` — `acis_v6_stage_a.dump` preserved untouched |

---

## 2. Database Storage Growth During Stage B

- **Before Stage B (`acis_v6`):** `17 MB`
- **After Stage B (`acis_v6`):** `18 MB` (`+1 MB`)
- **Host Drive Free Space (`C:`):** `305.94 GB` free before Stage B (`> 305 GB` free after)
