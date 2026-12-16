# ACIS V6 Phase 6 — Database Design & Migration Plan

**Current Revision:** `0002_phase4_planar_topology` (`27` domain tables, PostgreSQL `16.4`, PostGIS `3.4.3`).  
**Rule:** Reuse existing tables wherever possible. **Zero migrations executed during Phase 6 planning.**

---

## 1. Existing Tables Reused Without Structural Changes

- **Geography & Parcels:** `states` (`1`), `districts` (`1`), `talukas` (`1`), `villages` (`117`), `parcels` (`57,800`), `parcel_owners` (`247,866` — PII-isolated).
- **Versioned Geometry & Topology:** `parcel_geometry_versions` (`110,253`), `planar_graph_runs` (`118`), `planar_vertices` (`99,875`), `planar_edges` (`151,460`), `parcel_face_relationships` (`53,270`), `parcel_adjacencies` (`116,335`), `geometry_quality_issues` (`40,176`), `topology_issues` (`3,167`).
- **Seams, Evidence & Governance:** `village_seams` (`307`), `village_seam_segments` (`12,924`), `imagery_sources` (`243`), `boundary_evidence` (`483,133`), `ground_control_points` (`139`), `validation_results` (`52,039`), `human_reviews` (`6,829`), `processing_jobs` (`1,150`), `algorithm_configs` (`4`), `audit_logs` (`1,150`), `users` (`0`).

---

## 2. Proposed Additive Migrations (Requires Separate Approval Before Execution)

| Migration | Proposed Change | Justification |
|---|---|---|
| **`0003_phase6_auth_and_exports`** | 1. Add `token_revocations` (`jti`, `user_id`, `expires_at`)<br>2. Add `export_jobs` (`export_id`, `requested_by`, `format`, `scope_json`, `status`, `file_uri`, `sha256`, `created_at`)<br>3. Add `last_login_at`, `password_updated_at` on `users` | Supports explicit logout/token revocation, async PII-free export tracking, and user security auditing without altering spatial tables |
| **`0004_phase6_survey_attachments`** | Add `survey_control_batches` & optional `batch_id`/`metadata_json` on `ground_control_points` | Tracks RTK/GNSS & Total Station survey campaign provenance, instrument metadata, and file checksums separately from `BENCHMARK_KMZ` |
| **Index / Trigger Hardening (Optional in `0003`)** | Add `BEFORE UPDATE OR DELETE` immutability trigger on `audit_logs` and on `parcel_geometry_versions` where `stage = 'RAW_BHUNAKSHA'` | Enforces database-level immutability for audit logs and raw BhuNaksha geometries |
