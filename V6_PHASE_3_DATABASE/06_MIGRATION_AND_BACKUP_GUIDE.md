# 06 — Migration, Backup & Isolated Restore Guide

**Status:** **Tested and passed**

---

## 1. Alembic Migration Workflow (Windows PowerShell)

All schema changes flow exclusively through Alembic inside `acis_v6\backend`:

```powershell
cd "c:\Users\Admin\Desktop\gat data exction as per taluk\acis_v6\backend"
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe history
.\.venv\Scripts\alembic.exe upgrade head
```

- **Current Applied Revision:** `89a5bd3ca9f4` (`0001_initial_acis_v6_schema`, `head`)
- **System Table Protection:** `migrations/env.py` excludes `spatial_ref_sys`, `layer`, `topology`, and the `topology`/`tiger` schemas so Alembic autogenerate never drops PostGIS system objects.

---

## 2. Backup & Isolated Restore Procedure (Verified on `acis_v6_stage_a.dump`)

### Create Backup
```powershell
docker exec acis_v6_postgis pg_dump -U acis_admin -d acis_v6 -Fc -f /backups/acis_v6_manual_backup.dump
```
Saved locally on disk at `acis_v6\database\backups\`.

### Verify Restore Safely in Isolation (Never Overwrite `acis_v6`!)
```powershell
docker exec acis_v6_postgis createdb -U acis_admin acis_v6_restore_test
docker exec acis_v6_postgis pg_restore -U acis_admin -d acis_v6_restore_test --no-owner --exit-on-error /backups/acis_v6_stage_a.dump
docker exec acis_v6_postgis psql -U acis_admin -d acis_v6_restore_test -c "SELECT COUNT(*) FROM parcels;"
docker exec acis_v6_postgis dropdb -U acis_admin acis_v6_restore_test
```

**Verified Test Output (`2026-12-12`):**
- Restored cleanly into temporary DB `acis_v6_restore_test` with zero restore errors (`--exit-on-error`).
- Verified counts matched `acis_v6` (`restored_parcels = 15`, `restored_versions = 15`, `restored_owners = 103`), then dropped `acis_v6_restore_test`.
