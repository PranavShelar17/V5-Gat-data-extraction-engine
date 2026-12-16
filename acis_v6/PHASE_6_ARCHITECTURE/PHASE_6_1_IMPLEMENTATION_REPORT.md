# ACIS V6 Subphase 6.1 — Implementation Report

**Date:** `2026-12-16`  
**Status:** **COMPLETE** (Stopped at Subphase 6.2 Approval Gate)  
**Test Suite:** **`81 passed in 20.36s`** (`79` Phase 3–5 regression + `2` new Subphase 6.1 suites, `0` failed, `0` skipped)

---

## 1. Files Modified & Created

### Modified Files
- `acis_v6/backend/app/core/config.py`: Added `auth_secret: SecretStr | None` (`ACIS_AUTH_SECRET`) and `auth_token_ttl_seconds`.
- `acis_v6/backend/app/core/auth.py`: Fail-closed production secret enforcement, `jti` token claim, `revoke_token()`/`is_token_revoked()`, live role/active verification, `AUDIT_READ_ROLES`, `ADMIN_ROLES`, generic `401`/`403` errors.
- `acis_v6/backend/app/main.py`: Added FastAPI `_lifespan` calling `validate_startup_auth_config()`, mounted `admin_router`, updated API version to `0.6.1`.

### Newly Created Files
- `acis_v6/backend/app/schemas/admin.py`: Strictly PII-free Pydantic schemas (`UserOut`, `UserCreateRequest`, `UserUpdateRequest`, `UserPasswordResetRequest`, `LogoutResponse`, `AuditLogListResponse`, `SystemHealthResponse`).
- `acis_v6/backend/app/services/admin_users.py`: User CRUD, `scrypt` password reset, last-admin protection, immutable audit-log listing, and system health snapshot.
- `acis_v6/backend/app/api/admin.py`: `POST /api/v1/auth/logout`, `/api/v1/admin/users*`, `GET /api/v1/admin/audit-logs`, `GET /api/v1/admin/health`.
- `acis_v6/backend/tests/test_phase6_1_security_and_rbac.py`: Isolated rollback-safe test suite covering secret hardening and full 5-role RBAC matrix.
- `acis_v6/PHASE_6_ARCHITECTURE/PROPOSED_MIGRATIONS/0003_phase6_token_revocations.py`: Unapplied Alembic migration draft for `token_revocations`.

---

## 2. Commands Executed & Git Status

- `pytest -v acis_v6\backend\tests` -> **`81 passed in 20.36s`**
- `git status --short`: Modified `auth.py`, `config.py`, `main.py`; untracked `admin.py`, `schemas/admin.py`, `services/admin_users.py`, `test_phase6_1_security_and_rbac.py`, `PHASE_6_ARCHITECTURE/`, and Phase 5.9 reports. Zero GitHub push.
