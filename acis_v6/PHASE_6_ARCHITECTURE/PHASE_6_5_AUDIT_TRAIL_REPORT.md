# ACIS V6 Subphase 6.5 — Audit Trail Report

- **Review Audit History:** `/review` ("Audit & Review History" tab) displays read-only `audit_history` returned by `GET /api/v1/review/parcels/{parcel_id}` alongside `GET /api/v1/admin/audit-logs` (`qa_approver` / `admin` only).
- **Immutability & Privacy:** Zero edit/delete audit routes; zero `password_hash`, secrets, or `parcel_owners` PII exposed.
