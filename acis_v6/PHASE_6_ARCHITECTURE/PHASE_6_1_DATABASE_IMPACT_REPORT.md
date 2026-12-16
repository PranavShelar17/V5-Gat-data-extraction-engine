# ACIS V6 Subphase 6.1 — Database Impact Report

**Database:** `acis_v6` (`127.0.0.1:5436`, Alembic `0002_phase4_planar_topology`)  
**Migrations Applied:** **0** (`alembic upgrade` NOT executed)

---

## 1. Live Database Verification After All Tests

| Entity | Expected | Observed After Tests | Status |
|---|---|---|---|
| **Alembic Revision** | `0002_phase4_planar_topology` | `0002_phase4_planar_topology` | **UNCHANGED** |
| **Villages** | `117` | `117` | **UNCHANGED** |
| **`RAW_BHUNAKSHA`** | `51,922` | `51,922` | **UNCHANGED** |
| **Candidate `v1` / `v2`** | `51,922` / `531` | `51,922` / `531` | **UNCHANGED** |
| **`HUMAN_APPROVED`** | `0` | `0` | **UNCHANGED** |
| **`PENDING` Reviews** | `6,829` | `6,829` | **UNCHANGED** |
| **`parcel_owners`** | `247,866` | `247,866` | **UNCHANGED** |
| **`users` / `audit_logs`** | `0` / `1,150` | `0` / `1,150` | **UNCHANGED** |

---

## 2. Token Revocation & Proposed Migration `0003`

- **Why a dedicated `token_revocations` table is needed at production scale:** `audit_logs` (`1,150+` rows) is an append-only history table without a unique `(jti)` PK or `expires_at` TTL cleanup index, and an in-memory cache alone does not synchronize across multiple Uvicorn workers.
- **Current Behavior (Zero Migration Required Today):** `auth.py` detects whether `token_revocations` exists; until migrated, it safely persists `TOKEN_REVOKED` in `audit_logs` + `_REVOKED_JTI_CACHE`.
- **Prepared Draft (Requires Separate Approval):** `acis_v6/PHASE_6_ARCHITECTURE/PROPOSED_MIGRATIONS/0003_phase6_token_revocations.py` (kept outside `migrations/versions/` so existing Phase 3/4 `alembic upgrade head` tests remain unbroken until migration approval).
