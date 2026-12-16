# ACIS V6 Subphase 6.2 — API Integration Report

## 1. Integrated Endpoints

| Endpoint | Consumer | Auth / Role | Verified Behavior |
|---|---|---|---|
| `POST /api/v1/auth/login` | `/login` | Public | Issues HMAC bearer token; zero default credentials in UI |
| `GET /api/v1/auth/me` | `AuthProvider` | `ALL_ROLES` | Validates active session on reload |
| `POST /api/v1/auth/logout` | `AppShell` | `ALL_ROLES` | Revokes `jti` on sign-out |
| `GET /api/v1/dashboard/summary` | `/dashboard` | `ALL_ROLES` | Live PostgreSQL aggregation + `district_id`, `taluka_id`, `village_id`, `status_filter`, `gat_search` filters (`401` when unauthenticated) |
| `GET /api/v1/admin/audit-logs` | `/admin/audit` | `qa_approver`, `admin` | Read-only audit trail (`403` for other roles) |
| `GET /api/v1/admin/health` | `/admin/settings` | `admin` | DB/PostGIS/Alembic/secret status (`403` for non-admin) |

## 2. CORS Configuration
- `app/main.py` enables `CORSMiddleware` strictly for `http://127.0.0.1:3000` and `http://localhost:3000` (`GET`, `POST`, `PATCH`, `OPTIONS`).
