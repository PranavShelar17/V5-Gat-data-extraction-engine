# ACIS V6 Phase 5 Final Acceptance Report
## Complete Phase 5.1–5.9 Verification Against Acceptance Criteria

**Verification Timestamp:** `2026-12-16T06:52:42Z`  
**Pytest Acceptance Command:** `& "acis_v6\backend\.venv\Scripts\pytest.exe" -v acis_v6\backend\tests` -> **`79 passed in 20.15s`** (`0` failed, `0` skipped)

---

## 1. Baseline Count Reconciliation (117 Baramati Villages)

| Entity | Expected Count | Observed Live Count | Match / Explanation |
|---|---:|---:|---|
| **Villages** | `117` | **`117`** | Exact match (`117 / 117` reconciled) |
| **`RAW_BHUNAKSHA` (`v1`)** | `51,922` | **`51,922`** | Exact match (immutable `is_current = True`) |
| **`CANDIDATE_ALIGNED` `v1`** | `51,922` | **`51,922`** | Exact match (Phase 5.4 output preserved) |
| **`CANDIDATE_ALIGNED` `v2`** | `531` | **`531`** | Exact match (`98` villages; `0` invalid in `32643`/`4326`) |
| **`PENDING` Human Reviews** | `6,829` | **`6,829`** | Exact match (`6,754` parcel reviews + `75` seams; `0` non-`PENDING`) |
| **`HUMAN_APPROVED`** | `0` | **`0`** | Exact match (zero live auto-promotions) |
| **`VERIFIED` Survey Parcels** | `0` | **`0`** | Exact match (`0` `RTK_GNSS`/`SURVEY_RECORD` checkpoints) |

---

## 2. Phase 5 Acceptance Criteria Checklist

| Criterion | Verified Evidence | Status |
|---|---|---|
| All 117 villages reconciled | `117` villages, `52,039` `validation_results` (`117` village + `51,922` parcel) | **PASS** |
| RAW, `v1`, `v2` unchanged from baseline | `51,922` / `51,922` / `531` verified pre- and post-verification | **PASS** |
| `HUMAN_APPROVED` & `VERIFIED` remain `0` | `HUMAN_APPROVED = 0`, `VERIFIED = 0`, `survey_error_populated = 0` | **PASS** |
| No live human-review decisions modified | `human_reviews` `decision <> 'PENDING'` count = `0` | **PASS** |
| Source SQLite & MMKH checksums unchanged | SQLite `1bd15dcc...f437`, MMKH `9dca782e...0b60` | **PASS** |
| Zero PII exposure | `0` matches for `holder_name` / `khata_no` in DB notes, CSVs, exports, and API tests | **PASS** |
| Backup & isolated restore pass | `acis_v6_pre_phase5_9_20261216.dump` (`219,829,784` bytes, `328` TOC lines) restored cleanly to `acis_v6_restore_verify` | **PASS** |
| API smoke tests pass | Live `uvicorn` HTTP `200`/`401` checks + isolated RBAC/lifecycle ASGI tests pass | **PASS** |
| Full regression suite passes (`>= 79` tests) | **`79 / 79` passed**, `0` failed, `0` skipped | **PASS** |
| All 5 Phase 5.9 reports & `git status` verified | Verified below | **PASS** |

**Overall Phase 5 Status:** **ACCEPTED** (with explicit epistemic limitations documented in `PHASE_5_KNOWN_ISSUES_AND_EPISTEMIC_LIMITATIONS.md` — visual alignment is NOT survey-grade verification).
