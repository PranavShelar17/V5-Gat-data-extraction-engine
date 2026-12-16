# ACIS V6 Subphase 6.6 — Frontend Report

- **New Pages:**
  - `/survey-gcp` (`acis_v6/frontend/src/app/survey-gcp/page.tsx`): Displays `RTK / Survey` (`0`), `Visual Refs` (`139`), `Eligible VALIDATE` (`0`), `Not available` for missing accuracy metrics, `FIT`/`VALIDATE`/`AUDIT` table, and Dry-Run Survey Import Validator.
  - `/analysis` (`acis_v6/frontend/src/app/analysis/page.tsx`): Diagnostic job submission (`TALUKA` or single `VILLAGE`), status/progress table, result summary JSON, sanitized errors, and Cancel button.
- **Navigation:** Added `Survey / GCP` and `Async Analysis` to `AppShell.tsx`.
- **Build:** `tsc --noEmit` + `next build` passed (`16/16` routes).
