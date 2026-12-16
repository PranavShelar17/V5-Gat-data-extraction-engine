# ACIS V6 Subphase 6.6 — GCP & Survey Control Report

- **Service:** `acis_v6/backend/app/services/survey_control.py` (`validate_survey_import_dry_run`, `compute_independent_validation_metrics`).
- **Source Separation:** `RTK_GNSS` and `SURVEY_RECORD` are survey-grade eligible; `BENCHMARK_KMZ`, `QGIS_PIN`, `OSM_INTERSECTION`, `IMAGERY_REFERENCE`, and `OTHER` are strictly non-survey visual/reference sources.
- **Role Separation:** `FIT` / `VALIDATE` / `AUDIT` conflicts (same `point_id` or `< 0.5 m` across roles) are quarantined automatically.
- **Verified Live Counts:** `139` `BENCHMARK_KMZ` (`86 FIT`, `28 VALIDATE`, `25 AUDIT`), `0` `RTK_GNSS`/`SURVEY_RECORD`; RMSE/Mean/Median/P95/Max remain `null` (`Not available`).
