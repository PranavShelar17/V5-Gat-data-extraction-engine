# ACIS V6 Phase 5.8 Approval Workflow & Security Report
## Authentication, RBAC Authorization, Input Validation & PII Exclusion

**Auth Module:** [auth.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/core/auth.py)  
**Test Verification:** [test_phase5_8_review_api_and_ui.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/tests/test_phase5_8_review_api_and_ui.py)

---

## 1. Authentication & Role-Based Access Control (RBAC)

- **Password Storage:** `scrypt` (`N=16384, r=8, p=1`) with per-user 16-byte cryptographic salt (`hash_password` / `verify_password`).
- **Token Verification:** HMAC-SHA256 signed bearer tokens (`create_access_token` / `decode_access_token`), cross-checked on every request against live `users.is_active = True`. Unauthenticated, expired, tampered, or inactive-user requests fail with `401 Unauthorized`.
- **RBAC Matrix Verified by ASGI Tests:**

| Endpoint / Action | `viewer` | `operator` | `gis_engineer` / `qa_approver` / `admin` |
|---|---|---|---|
| `GET /api/v1/review/dashboard`, `/queue`, `/parcels/{id}` | Allowed (`200`) | Allowed (`200`) | Allowed (`200`) |
| `POST .../action` (`REJECT`, `REQUEST_INVESTIGATION`) | Blocked (`403`) | Allowed (`200`) | Allowed (`200`) |
| `POST .../action` (`APPROVE`, `PIN_GCP`) | Blocked (`403`) | Blocked (`403`) | Allowed (`200`) |
| `POST .../rollback` | Blocked (`403`) | Blocked (`403`) | Allowed (`200`) |

---

## 2. Input Validation, Duplicate Guard & PII Protection

- **Pydantic Validation:** `ReviewActionRequest` enforces `action` literal, `selected_version_no` (`1 | 2`), mandatory `reason` (`5..1000` chars), and bounded WGS84 pin coordinates (`lon in [72.0, 81.5]`, `lat in [15.5, 22.5]`).
- **Duplicate Transition Guard:** `APPROVE`, `REJECT`, and `PIN_GCP` require `hr.decision == 'PENDING'`; any repeat attempt raises `409 Conflict` unless explicitly rolled back first.
- **PII Exclusion Verified:** `parcel_owners` (`holder_name`, `khata_no`) is never joined or serialized in any Phase 5.8 SQL query or Pydantic schema. Isolated test seeded `TOP_SECRET_FARMER_NAME_999` / `KHATA_888777` and verified `0` occurrences across `/api/v1/review/dashboard`, `/queue`, and `/parcels/{id}`.
