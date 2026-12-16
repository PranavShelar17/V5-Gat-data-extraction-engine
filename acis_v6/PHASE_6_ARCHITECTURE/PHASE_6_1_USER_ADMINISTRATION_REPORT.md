# ACIS V6 Subphase 6.1 — User Administration Report

## 1. Implemented Endpoints (`app/api/admin.py`)

| Method | Endpoint | Role | Behavior & Safeguards |
|---|---|---|---|
| `POST` | `/api/v1/auth/logout` | `ALL_ROLES` | Revokes caller's `jti` (`token_revocations` if migrated + `audit_logs` + cache) |
| `GET` | `/api/v1/admin/users` | `admin` | Paginated (`limit<=200`), filterable by `role`/`is_active`; excludes `password_hash` |
| `GET` | `/api/v1/admin/users/{user_id}` | `admin` | Returns `UserOut`; `404` if missing; excludes `password_hash` |
| `POST` | `/api/v1/admin/users` | `admin` | Validates username/role/password (`>=8` chars); `409` on duplicate; logs `USER_CREATED` |
| `PATCH` | `/api/v1/admin/users/{user_id}` | `admin` | Updates `email`, `role`, `is_active`; **blocks last-admin demotion/deactivation (`409`)**; logs `USER_UPDATED` |
| `POST` | `/api/v1/admin/users/{user_id}/deactivate` | `admin` | Deactivates user; **blocks last active admin (`409`)** |
| `POST` | `/api/v1/admin/users/{user_id}/reactivate` | `admin` | Reactivates user |
| `POST` | `/api/v1/admin/users/{user_id}/reset-password` | `admin` | Hashes with `scrypt`, requires `reason`, logs `USER_PASSWORD_RESET` without secret |
| `GET` | `/api/v1/admin/audit-logs` | `qa_approver`, `admin` | Read-only paginated audit trail; zero edit/delete routes |
| `GET` | `/api/v1/admin/health` | `admin` | DB, PostGIS, Alembic rev, `auth_secret_configured`, `active_admin_count` (no secrets) |
