# ACIS V6 Phase 6 — Testing & Acceptance Plan

## 1. Mandatory Verification Layers

1. **Regression Protection (`>= 79` existing pytest tests):** Every Phase 6 subphase must keep all Phase 3–5 tests passing with `0` skipped and `0` relaxed assertions.
2. **Live Multi-Role RBAC Integration Suite (Addressing Phase 5.9 Gap):** Using isolated test users (or rollback transactions), verify **all 5 roles** (`viewer`, `operator`, `gis_engineer`, `qa_approver`, `admin`) against live FastAPI endpoints for both `200`/`201` allowed actions and `403` forbidden actions.
3. **Vector Tile & Spatial Performance Tests:** Verify `/api/v1/tiles/{layer}/{z}/{x}/{y}.pbf` returns valid MVT protobuf within target latency (`< 250 ms` p95 at zoom 14–18) and never leaks `parcel_owners`.
4. **Epistemic & PII Guardrail Tests:** Automated assertions that `VERIFIED` remains `0` when `RTK_GNSS`/`SURVEY_RECORD` count is `0`, `RAW_BHUNAKSHA` cannot be mutated, and `holder_name`/`khata_no` never appear in any API response or export file.
5. **Frontend E2E Tests (Playwright):** Login, Dashboard KPIs, MapLibre layer toggle + identify, Review Workbench role-gated buttons, Admin user management.
6. **Backup & Migration Rollback Tests:** Every Alembic migration (`0003`, `0004`) must pass `upgrade` + `downgrade` + `pg_dump -Fc` + isolated restore verification before touching `acis_v6`.
