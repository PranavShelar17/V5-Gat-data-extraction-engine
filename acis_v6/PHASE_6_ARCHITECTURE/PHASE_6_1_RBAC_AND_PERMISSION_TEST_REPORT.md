# ACIS V6 Subphase 6.1 — RBAC & Security Verification Report

**Test File:** `acis_v6/backend/tests/test_phase6_1_security_and_rbac.py`  
**Isolation:** Uses nested savepoints (`db.commit = db.flush` + `savepoint.rollback()`); `0` live users or review decisions modified.

---

## 1. Five-Role RBAC & Security Test Matrix

| Test Scenario | `viewer` | `operator` | `gis_engineer` | `qa_approver` | `admin` | Result |
|---|---|---|---|---|---|---|
| `GET /api/v1/auth/me` & `/review/dashboard` | `200` | `200` | `200` | `200` | `200` | **PASS** |
| `GET /api/v1/admin/users` | `403` | `403` | `403` | `403` | `200` | **PASS** |
| `POST /api/v1/admin/users` (privilege escalation) | `403` | `403` | `403` | `403` | `201` | **PASS** |
| `GET /api/v1/admin/health` | `403` | `403` | `403` | `403` | `200` | **PASS** |
| `GET /api/v1/admin/audit-logs` | `403` | `403` | `403` | `200` | `200` | **PASS** |
| `DELETE /api/v1/admin/audit-logs` | — | — | — | — | `405` | **PASS** |

## 2. Security Controls Verified (`81/81` Pytest Pass)
- Missing, dev-default, or `< 32`-char `ACIS_AUTH_SECRET` in `production` raises `RuntimeError`.
- Invalid credentials (`401`), missing token (`401`), expired token (`401`), tampered signature (`401`), revoked token via `/auth/logout` (`401`), and deactivated user (`401`) all pass.
- Duplicate username (`409`), invalid role `superuser` (`422`), last-admin deactivation block (`409`), password reset (`200` + no `password_hash`), and SQLi string (`' OR 1=1 --` -> `200` with `0` matches) all pass.
