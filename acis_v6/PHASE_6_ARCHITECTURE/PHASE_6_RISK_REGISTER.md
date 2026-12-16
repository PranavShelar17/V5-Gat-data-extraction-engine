# ACIS V6 Phase 6 — Risk Register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| **R-01** | Live deployment started with `0` `users` or default `ACIS_AUTH_SECRET` | High (if unaddressed) | Critical | Subphase 6.1 fails closed in non-dev mode and adds admin provisioning CLI/API |
| **R-02** | Misinterpreting visual `CANDIDATE_ALIGNED` as survey-verified | Medium | High | Explicit `UNVERIFIED_NO_GCP` banners; `VERIFIED` requires held-out `RTK_GNSS`/`SURVEY_RECORD` |
| **R-03** | Loading `51,922` parcels via GeoJSON crashes browser/API | High (without MVT) | High | Enforce PostGIS `ST_AsMVT` vector tiles (`z=8..20`) and cap GeoJSON search (`<=100`) |
| **R-04** | Accidental 7/12 owner PII exposure in new search/export APIs | Medium | Critical | Explicit Pydantic response schemas excluding `parcel_owners`; automated PII CI checks |
| **R-05** | `148` pre-existing overlap expansions & `75` seam conflicts auto-clipped | Low | High | Preserve Phase 4/5 no-clipping rule; require explicit human 7/12 arbitration |
| **R-06** | Long-running analysis/export jobs block FastAPI event loop | Medium | Medium | Move batch analysis & exports to Redis + Celery worker in Subphase 6.6 |
