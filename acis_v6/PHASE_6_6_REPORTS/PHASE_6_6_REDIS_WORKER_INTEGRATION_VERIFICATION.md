# ACIS V6 Subphase 6.6 — Redis & Celery Live Integration Verification

**Date:** `2026-12-16`  
**Overall Live Worker Result:** **BLOCKED / FAILED AT WORKER STARTUP** (Zero unapproved edits made)

---

## 1. Verification Results Summary

| Check | Result | Details |
|---|---|---|
| 1. Redis reachable & healthy | **PARTIAL / PORT CONFLICT** | `acis_v6_redis` failed to bind `6379` (`Bind for 0.0.0.0:6379 failed: port is already allocated` by `agridrone_redis`). Existing Redis `7.4.11` on `127.0.0.1:6379` responded `REDIS_PING: True`. Stopped `acis_v6_redis` container was removed cleanly. |
| 2. Celery worker connects to Redis | **FAILED** | `kombu.exceptions.VersionMismatch: Redis transport requires redis-py versions 6.1.0 or later. You have 5.3.1` |
| 3–8. Live enqueue / QUEUED→RUNNING→SUCCEEDED / Failure / Retry | **NOT RUN** | Blocked because the live Celery worker could not connect to Redis without upgrading `redis` (`>=6.1.0`). |
| 9–10. Protected DB & PII Integrity | **PASS (UNCHANGED)** | `('0002_phase4_planar_topology', 117, 51922, 51922, 531, 0, 6829, 247866, 139, 1150, 1150, 0)` before & after. |

---

## 2. Exact Commands & Captured Errors

### Command 1 — Start `acis_v6_redis`
```powershell
docker compose -f "acis_v6\database\docker-compose.yml" up -d redis
```
**Output:**
```text
Error response from daemon: failed to set up container networking: driver failed programming external connectivity on endpoint acis_v6_redis (...): Bind for 0.0.0.0:6379 failed: port is already allocated
```
**Existing Redis check on `127.0.0.1:6379`:** `REDIS_PING: True` (`Redis 7.4.11`, container `agridrone_redis`).

### Command 2 — Start Live Celery Worker
```powershell
$env:CELERY_TASK_ALWAYS_EAGER = "false"
python -m celery -A app.core.celery_app worker --pool=solo --loglevel=info
```
**Output:**
```text
[2026-12-16 15:38:15,599: CRITICAL/MainProcess] Unrecoverable error: VersionMismatch('Redis transport requires redis-py versions 6.1.0 or later. You have 5.3.1')
```

---

## 3. Before / After Database Counts

- **Before:** `('0002_phase4_planar_topology', 117, 51922, 51922, 531, 0, 6829, 247866, 139, 1150, 1150, 0)`
- **After:**  `('0002_phase4_planar_topology', 117, 51922, 51922, 531, 0, 6829, 247866, 139, 1150, 1150, 0)`

---

## 4. Required Approved Fixes Before Re-Running Live Worker Verification
1. Update `redis>=6.1.0,<7.0` in `acis_v6/backend/requirements.txt` and `acis_v6/backend/.venv` to satisfy `kombu 5.7.0`.
2. Assign an isolated host port (e.g., `127.0.0.1:6381:6379`) to `acis_v6_redis` in `acis_v6/database/docker-compose.yml` and `.env.example` so it does not collide with `agridrone_redis` (`6379`) or `agridrone_p4_redis` (`6380`).
