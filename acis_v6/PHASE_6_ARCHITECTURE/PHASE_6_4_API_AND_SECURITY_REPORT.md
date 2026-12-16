# ACIS V6 Subphase 6.4 — API & Security Report

- **RBAC:** All 4 new `GET` endpoints enforce `require_roles(*ALL_ROLES)` (`401` when unauthenticated).
- **SQL Injection & Input Validation:** Parameterized SQLAlchemy `text()` bindings (`' OR 1=1 --` safely returns `0` matches), strict Pydantic query regex & pagination caps (`limit<=200` / `<=100`).
- **PII Exclusion:** Zero `parcel_owners` queries; verified `holder_name` and `khata_no` absent from all search & detail responses (`pii_excluded: true`).
