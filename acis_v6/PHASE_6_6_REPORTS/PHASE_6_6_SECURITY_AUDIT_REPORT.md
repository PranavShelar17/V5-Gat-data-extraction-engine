# ACIS V6 Subphase 6.6 — Security Audit Report

- **Arbitrary Code/SQL Execution Blocked:** Only the 4 allowlisted `DiagnosticJobType` literals are accepted; no user-supplied functions, SQL, or shell paths are permitted.
- **Read-Only Diagnostic Guarantee:** `diagnostics.py` executes `SELECT` queries only and writes exclusively to `processing_jobs` and `audit_logs` (`read_only_geometry=True`).
- **Error & PII Hygiene:** Exceptions in tasks/brokers are sanitized (`{type(exc).__name__}: ...`) without stack traces or credentials; zero `parcel_owners` fields queried.
- **Redis Binding:** `docker-compose.yml` binds Redis strictly to `127.0.0.1:6379`.
