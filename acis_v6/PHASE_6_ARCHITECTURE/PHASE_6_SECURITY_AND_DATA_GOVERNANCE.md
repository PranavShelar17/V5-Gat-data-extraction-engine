# ACIS V6 Phase 6 — Security & Data Governance Plan

## 1. Authentication & Secret Management Audit Findings

- **Verified:** `app/core/auth.py` uses `hashlib.scrypt` (`n=16384, r=8, p=1`) with 16-byte random salt and HMAC-SHA256 signed bearer tokens.
- **Gap Found:** `users` table has `0` rows, and `auth.py` falls back to `_DEFAULT_DEV_SECRET` if `ACIS_AUTH_SECRET` is unset. There is no logout/token revocation table and no user-admin API.
- **Required Phase 6 Hardening:**
  1. Fail closed on startup if `ENVIRONMENT != 'local_dev'` and `ACIS_AUTH_SECRET` is missing or matches the dev default.
  2. Add `jti` (token ID) + `token_revocations` for explicit logout and role-change invalidation.
  3. Add rate limiting on `POST /api/v1/auth/login` and strong password policy (`>= 12` chars for production accounts).

---

## 2. RBAC Data-Access Matrix

| Resource / Action | `viewer` | `operator` | `gis_engineer` | `qa_approver` | `admin` |
|---|---|---|---|---|---|
| Dashboard, Geo Explorer, Map Tiles, Imagery | Read | Read | Read | Read | Read |
| Parcel Comparison (`RAW`/`v1`/`v2`) | Read | Read | Read | Read | Read |
| Reject / Request Investigation | Deny | Allow | Allow | Allow | Allow |
| Approve & Promote / Rollback / Pin GCP | Deny | Deny | Allow | Allow | Allow |
| Trigger Analysis Jobs / Upload RTK GCP | Deny | Deny | Allow | Allow | Allow |
| Generate PII-Free Exports | Deny | Allow | Allow | Allow | Allow |
| Audit Logs | Deny | Deny | Deny | Read | Read |
| User Provisioning & System Health | Deny | Deny | Deny | Deny | Full |
| `parcel_owners` (7/12 PII) | **Excluded** | **Excluded** | **Excluded** | **Excluded** | **Excluded from general UI/exports** |

---

## 3. Governance & Threat Controls

- **SQL Injection:** Strict SQLAlchemy parameterized ORM/Core queries (`ST_AsMVT` layer names validated against an explicit allowlist).
- **File Uploads (RTK/Survey CSV/GeoJSON):** Extension + MIME + max-size validation, `defusedxml` for KML/KMZ, schema validation before DB write.
- **Backup & Recovery:** Automated scheduled `pg_dump -Fc` with `pg_restore --list` verification and checksum logging.
