# Phase 5.5 Readiness Report — 8-Axis Holdout Validator, Triage & Visual QA Exports

**Date:** 2026-12-15  
**Prerequisites Verified (`Phases 5.1 – 5.4`):**
- **Regression Suite:** **`63 passed in 18.19s`** (`0` failed, `0` skipped)
- **Pre-Phase 5.4 Verified Dump:** `acis_v6_pre_phase5_4_20261215.dump` (`189,522,618` bytes, SHA-256 `E48A8C0DBFA...FE479771`)
- **PostGIS Candidate State (`acis_v6`):**
  - `RAW_BHUNAKSHA`: `51,922` valid immutable baseline geometries (`1bd15dcc...75ddb437` SQLite untouched)
  - `CANDIDATE_ALIGNED`: **`51,922`** valid `AI_ALIGNED` geometries (`0` foldovers, `0` new overlaps, `0` new gaps, `0.0 m` shared-edge mismatch, `100%` adjacency preservation, `0` `HUMAN_APPROVED`)
  - `validation_results`: **`117 / 117`** rows (`VISUALLY_ALIGNED = 114`, `NEEDS_REVIEW = 3`, `VERIFIED = 0`, `indep_check_count = 0`)

---

## 1. Key Findings & Priorities Handed Off to Phase 5.5

1. **Zero-Leakage Audit Validation Already Proved (`Malegaon_Khurd`):** Held-out `AUDIT` evaluation (`n = 25`, `9.624 m` median / `43.576 m` p95 visual error) provides an honest baseline; Phase 5.5 (`validator.py`) should emit parcel-level `ValidationResult` triage scores (`NEEDS_REVIEW` parcel ranking across top `5–10%` highest-risk Gats, flagging `1,512` >5% area Gats, `Malegaon_Khurd`, `Morgaon`, `Sherewadi`, `Ambi_Khurd Gat 801`, plus the `3` rigid-fallback villages `Chandgudewadi`, `Jalgaon_Supe`, `Dorlewadi`) for focused surveyor pinning.
2. **Independent `CANDIDATE_ALIGNED` vs `RAW_BHUNAKSHA` Visual QA Exports:** Phase 5.5 should generate per-village review KML/KMZ/GeoPackage visual bundles (overlaying Raw Yellow, Candidate Cyan/Green, Validated vs Wide-Void-Rejected WMS Corridors, Ambiguous Canopy/Disagreement review lines, and Displacement vectors without modifying `RAW_BHUNAKSHA`).
3. **Quarantined Border Seams Ready for Phase 5.6 Reconciliation:** Because Phase 5.4 solved each village independently (keeping `75` `CONFLICT_FLAGGED` seams unmerged and up to `94.1 m` differential drift across neighbors), Phase 5.5 QA triage must inspect border seam steps cleanly ahead of Phase 5.6 constrained joint `lsqr` seam adjustment on clean `PENDING` borders.
4. **RTK / QGIS Field Control Acquisition Needed for `VERIFIED` Status:** Until independent survey control points (`RTK_GNSS`/`SURVEY_RECORD`) or spread perimeter QGIS pins are ingested (`ground_control_points`), Phase 5.5 must preserve `UNVERIFIED_NO_GCP` / `UNVERIFIED_VISUAL_BASEMAP_ONLY` epistemic markings cleanly across all dashboards and `human_reviews` queues.

---

## 2. Approval Request

Phase 5.4 is complete across all **117 / 117 Baramati villages** (`51,922` valid `CANDIDATE_ALIGNED` parcels, `63 / 63` pytest passing). **Do you approve proceeding with ACIS V6 Phase 5.5 (`Per-Parcel Validation, Priority Review Queueing & Candidate Comparison Exporter Suite`)?**