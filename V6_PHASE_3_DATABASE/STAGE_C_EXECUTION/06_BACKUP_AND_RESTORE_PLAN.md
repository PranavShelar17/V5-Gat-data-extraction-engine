# 06 — Stage C Backup & Recovery Plan

**Gate Status:** **Plan Verified Read-Only (No Database Writes Performed in Gate A)**

---

## 1. Existing Protected Backups Verified on Disk

| Backup File (`acis_v6/database/backups/`) | Size (`bytes`) | SHA-256 Checksum | `pg_restore --list` Entries | Preservation Rule |
|---|---:|---|---:|---|
| `acis_v6_stage_a.dump` | `122,195` | `8CEEFDBD3EECF593099CCE1E4D8EC704668B7F611B41FF691041837248A52C24` | `240` | **Never overwrite or delete** |
| `acis_v6_pre_stage_b_20261212_163308.dump` | `122,195` | `3C2CB5D20CF6D09E4E48CD121012EF7CB3D172EB7F81093F7F1A5811975F2107` | `240` | **Never overwrite or delete** |

---

## 2. Mandatory Gate B Pre-Import Backup & Isolated Restore Verification

Before the first Stage C village transaction begins in Gate B:

1. **Create Timestamped Pre-Stage-C Snapshot:**
   - Run `pg_dump -U acis_admin -d acis_v6 -Fc -f /backups/acis_v6_pre_stage_c_<YYYYMMDD_HHMMSS>.dump`.
   - Record path, byte size, and host-side SHA-256 checksum.
2. **Verify Archive Readability & Test Isolated Restore (`acis_v6_restore_test`):**
   - Run `pg_restore --list` confirming valid TOC entries.
   - Create temporary database `acis_v6_restore_test`, run `pg_restore --no-owner --exit-on-error`, and verify restored baseline counts match Stage B (`villages = 2`, `parcels = 237`, `parcel_geometry_versions = 237`, `parcel_owners = 1743`, `ingestion_batches = 2`, `alembic_version = '89a5bd3ca9f4'`).
   - Drop `acis_v6_restore_test` cleanly after verification.
3. **Hard Abort Condition:** If pre-import `pg_dump`, `pg_restore --list`, or isolated restore verification fails, **abort Gate B immediately** before writing any Stage C row.
4. **Post-Stage-C Verification Snapshot:** Once all `117` villages finish and pass validation, create `acis_v6_post_stage_c_<YYYYMMDD_HHMMSS>.dump` and verify isolated restore at full `51,922`-parcel scale.
