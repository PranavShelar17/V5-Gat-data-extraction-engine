# Phase 4 Acceptance Report — ACIS V6 Raw GIS Foundation Sign-Off

**Date:** 2026-12-14  
**Overall Engineering Verdict:** **ACCEPTED FOR PHASE 4 RAW GIS BASELINE** (`41 / 41` automated tests passing; `117 / 117` villages & `51,922` raw parcels deterministically persisted & verified; **Positional Ground Accuracy remains UNVERIFIED pending Phase 5 GCP acquisition**).

---

## 1. Passed Checks

### A. Automated Software & Database Regression (`pytest -v`: `41 / 41 PASSED in 16.90 s`)

| Suite Scope | Tests Passed | Verification Summary |
|---|---:|---|
| Phase 3 DB Foundation, Integrity & Validation | `9 / 9` | PK/FK/CHECK constraints, read-only SQLite SHA check, PII redaction, updated `0002_phase4_planar_topology` schema & `17` GIST indexes |
| Phase 4.1–4.7 NO-MOVE Computational GIS Engine | `25 / 25` | Dynamic UTM (`32643`/`32644`), 13 quality checks, `NO-MOVE` canonical graph (`snap_precision_m=0`), M:N overlap faces, edge-derived adjacency, gap/overlap/sliver separation, `13/13` V5 seam forensics |
| Phase 4.8 Migration, Persistence & Exporters | `4 / 4` | Ephemeral `89a5bd3ca9f4` <-> `0002_phase4_planar_topology` downgrade/re-upgrade cycle preserving sentinel records, rollback-isolated FK & idempotency checks, `10`-layer multi-format GPKG/GeoJSON/KML/KMZ/JSON/CSV round-trip validation |
| Phase 4.9 Taluka Invariants, Rollback & Benchmark | `3 / 3` | Live 117-village DB count/invariant assertion, mid-village rollback zero-leak test, `FAILED -> SUCCEEDED` restart test, JSON/CSV artifact & SQLite SHA-256 checks |

### B. 16-Capability Phase 4 Acceptance Matrix (`11_TESTING_AND_ACCEPTANCE_FRAMEWORK.md`)

| # | Capability | Observed Status | Evidence |
|---|---|---|---|
| 1 | Raw geometry quality | **PASS** | `40,176` issues classified across `51,922` valid + `9` rejected inputs (`Chandgudewadi 369` `-99.9%` mismatch caught); `RAW_BHUNAKSHA` unmutated |
| 2 | Shared vertex detection | **PASS** | `99,875` canonical vertices; `max_input_vertex_shift_m == 0.0` across all `117` villages |
| 3 | Shared edge detection | **PASS** | `151,460` edges (`110,884` internal shared, `34,690` village perimeter); `0` duplicate `edge_hash` per run |
| 4 | Graph construction | **PASS** | `117 / 117` villages succeeded; `0` dangling edges; `21` crossings & `31` high-degree junctions flagged |
| 5 | Face relationships | **PASS** | `53,007` faces -> `53,270` M:N rows cleanly separating `PARCEL_FACE`, `OVERLAP_FACE` (`262`), and `ENCLOSED_GAP_FACE` (`1,050`) |
| 6 | Parcel adjacency | **PASS** | `116,335` edges + `6,331` vertex-touches separated cleanly from `3` near-misses & `243` isolated parcels |
| 7 | Gap detection | **PASS** | `1,050` enclosed voids (`8` micro, `19` slivers, `682` large uncovered corridors = `1,255.73 Ha` total) |
| 8 | Overlap detection | **PASS** | `258` internal overlap pairs (`70.595 Ha` planar footprint, `227` duplicates) detected without clipping |
| 9 | Sliver classification | **PASS** | `3` degenerate shards separated cleanly from `752` legitimate small parcels (`0` deleted) |
| 10 | Village seam detection | **PASS** | `307 / 307` seams persisted (`12,924` segments); captures `13 / 13` V5 fails & reconciles `477 = 307 + 170` CSV rows |
| 11 | Dynamic CRS transform | **PASS** | Baramati resolved dynamically to `EPSG:32643`; eastern Maharashtra `79°E` verified to select `EPSG:32644` |
| 12 | Deterministic repeatability | **PASS** | Full 117-village + seam Pass 2 rerun verified `117 / 117` identical `run_id` & `run_hash` (`0` mismatches) |
| 13 | Database persistence & GIST | **PASS** | `506 MB` DB cleanly queried via PostGIS `&&` bbox (`614` edges in `Malegaon_Khurd` in `1.79 ms`); `0` FK orphans |
| 14 | Transaction rollback | **PASS** | Verified in `test_phase4_9_transaction_rollback_and_failed_run_restart` (`0` leaked rows after simulated exception) |
| 15 | Processing restart | **PASS** | Verified both in unit test (`FAILED` run replaced cleanly) and live restart after `task-1538` cancellation (`pass1_reused_existing = 1` reused idempotently) |
| 16 | Benchmark & export QA | **PASS** | All `10 / 10` priority villages (`Pinglewasti`, `Malegaon_Khurd`, `Karhati`, etc.) passed `24 / 24` read-back checks each (`240 / 240`, `0` PII) |

---

## 2. Failed Checks

- **Pipeline / Code / Database Execution Failures:** **`0`** (all `117` villages, `307` seams, `10` export bundles, `41` pytest tests, and all DB integrity checks completed with zero errors).
- **Intentionally Preserved Source Record Rejections (`9` records):** `9` SQLite polygons with `Ring Self-intersection` remain strictly excluded from `RAW_BHUNAKSHA` (`51,922` valid out of `51,931` source rows) and preserved in `ingestion_rejections` (`Naroli 113`, `Shirsuphal 179`, `Parwadi 835`, `Tandulwadi 253`, `Tardoli 352`, `Vadgaon_Nimbalkar 83`, `Hol 6`, `Nimbut 292`, `Vanjarwadi 24`). No automatic geometry repair was performed.

---

## 3. Warnings

1. **Legacy Source CRS Header Warning (Inherited from Stage C, Non-Blocking):** SQLite `source_crs` headers declare `EPSG:32643` while stored `geometry_wkt_wgs84` contains geographic degrees (`EPSG:4326`); ACIS V6 records both and validates geography dynamically without corrupting coordinates.
2. **High `SUSPICIOUS_AREA_CHANGE` Alert Volume (`40,096` of `51,922` parcels):** `33,188` `CRITICAL` and `6,972` `MEDIUM` quality flags across all categories primarily reflect genuine divergence between 7/12 revenue areas (`recorded_area_ha`, Pot-Kharaba/hisas) and BhuNaksha polygon area—NOT malformed geometry. Must not be used to trigger blind automated geometry edits.
3. **Persistence Serialization Throughput Bottleneck:** ORM object creation (`add_all` + WKT text serialization) took `487.301 s` (~50.0% of Pass 1 compute+persist time vs `9.318 s` SQLite/PostGIS read and `370.464 s` Shapely graph construction). While easily fast enough for `117` Baramati villages (~16 min), statewide `~43,000`-village scaling will benefit from `psycopg` `COPY` or Core bulk inserts.
4. **Historical V5 Clipping Masking Warning (`7` Major Raw Seams):** `7` of `9` major inter-village raw overlaps (`52.0468 Ha`) reported false `seam_ok = True` in V5 because V5 clipped overlaps rather than surfacing them for revenue boundary adjudication.

---

## 4. Unverified Positional Accuracy (CRITICAL DISTINCTION)

| Accuracy Dimension | Verified Status | Evidence |
|---|---|---|
| Raw Vector Topological Consistency | **VERIFIED** | `0` dangles, exact canonical nodes/edges across `51,922` parcels, `200 / 307` consistent cross-village seams |
| **Positional Ground Accuracy (`RMSE`, `Median`, `P95`)** | **UNVERIFIED (`0 / 117` villages RTK-verified)** | `acis_v6.ground_control_points = 0`; `302 / 307` seams are `UNVERIFIED_NO_GCP`; `5 / 307` seams (`Malegaon_Khurd`) are `VISUAL_REFERENCE_ONLY_ONE_SIDE` (derived from `final_gat_mmkh.kmz` traced against satellite imagery, not physical RTK/GNSS survey pins) |

> **Governance Rule Confirmed:** Consistent raw planar topology does **not** mean BhuNaksha boundaries align with physical farm bunds. Prior Phase 1 / Phase 4 visual audits already established raw BhuNaksha sheets exhibit `~26–330 m` spatially varying offsets relative to Earth imagery.

---

## 5. Known Data Limitations & Outstanding Technical Risks

- Summarized in full inside [PHASE_4_KNOWN_ISSUES_AND_LIMITATIONS.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_4_GIS_FOUNDATION/PHASE_4_KNOWN_ISSUES_AND_LIMITATIONS.md) and gated before alignment inside [PHASE_5_READINESS_REPORT.md](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/V6_PHASE_4_GIS_FOUNDATION/PHASE_5_READINESS_REPORT.md):
  1. `0` Ground Control Points imported into `acis_v6.ground_control_points`.
  2. `258` internal overlap pairs (`70.595 Ha`, notably `Dorlewadi` `12.65 Ha`, `Pandare` `10.75 Ha`, `Undawadi_KP` `9.27 Ha`) and `13` inter-village overlap conflicts (`66.500343 Ha`, notably `Karhati <-> Jalgaon_Supe` `15.8225 Ha` and `Sayambachiwadi` cluster) cannot be resolved algorithmically without authoritative cadastral arbitration.
  3. `+P` / `+S` missing road/canal polygons exist in external WMS recovery rather than `SQLITE_GAT` (`682` large internal uncovered gaps totaling `1,255.73 Ha` across `1,050` voids + `32` wide `25–150 m` inter-village river/canal belts).
  4. Storage growth (`+320.11 MiB` for `1` raw stage across `1` taluka) implies stateful archiving/partitioning policy is needed prior to storing multiple alignment iterations statewide.
