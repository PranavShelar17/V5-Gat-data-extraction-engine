# ACIS V6 Subphase 6.5 — GCP & Survey Reference Report

- **Endpoint:** `GET /api/v1/review/gcp-summary` (read-only).
- **Verified Live Counts:** `rtk_survey_count = 0`, `visual_reference_count = 139` (`BENCHMARK_KMZ` `SOFT`: `86 FIT`, `28 VALIDATE`, `25 AUDIT`), `eligible_validate_count = 0`.
- **Survey Accuracy Metrics:** `rmse_m`, `mean_error_m`, `median_error_m`, `p95_error_m`, and `max_error_m` all return `null` and render as `"Not available"` in `/review` until independent `RTK_GNSS` or `SURVEY_RECORD` `VALIDATE` checkpoints exist.
