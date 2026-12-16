# ACIS V6 Phase 5 Known Issues & Epistemic Limitations Register

**Audit Date:** `2026-12-16`  
**Scope:** Baramati Taluka (`117` villages, `51,922` `SQLITE_GAT` parcels)

---

## 1. Epistemic Hierarchy (Strict Separation of Claims)

ACIS V6 strictly separates five distinct technical/legal states and **never conflates them**:

1. **Geometric Validity (`ST_IsValid`):** `51,922 / 51,922` `RAW_BHUNAKSHA` and `531 / 531` `CANDIDATE_ALIGNED v2` polygons are valid in both `EPSG:32643` and `EPSG:4326`. (`6` `v1` polygons failed `EPSG:4326` and were remediated in `v2`.)
2. **Topological Consistency:** Shared-vertex deformation preserved `0.0000 m` shared-edge gap and `0` lost neighbors across `v2` proposals, with `0` disjoint parcel collisions (`NEW_OVERLAP_INDUCED = 0`).
3. **Visual Correspondence:** `139` `BENCHMARK_KMZ` visual correspondences in `Malegaon_Khurd` (`86` `FIT`, `28` `VALIDATE`, `25` `AUDIT`) and multi-date imagery/WMS corridors guide alignment only (`UNVERIFIED_VISUAL_BASEMAP_ONLY` / `UNVERIFIED_NO_GCP`).
4. **Independent Positional Accuracy (`VERIFIED`):** **`0 / 51,922` parcels** are currently survey-verified because **`0` `RTK_GNSS` or `SURVEY_RECORD` checkpoints exist in `acis_v6`**. **No parcel may be claimed as survey-accurate or legally authoritative.**
5. **Human Approval (`HUMAN_APPROVED`):** **`0 / 51,922` parcels** are approved; **`6,829` reviews remain `PENDING`**.

---

## 2. Active Known Issues & Operational Workload Register

| ID | Issue / Limitation | Live Count | Impact & Required Action |
|---|---|---:|---|
| **KI-01** | Zero `RTK_GNSS` / `SURVEY_RECORD` ground control | `0` survey GCPs (`0` `VERIFIED`) | Ingest independent survey checkpoints before any `VERIFIED` certification or legal claim. |
| **KI-02** | `PRE_EXISTING_OVERLAP_EXPANSION` | `148` parcels (`77` raw pairs) | Legacy BhuNaksha stacked/overlapping Gats (`DUPLICATE_COVERAGE`) scaled during warping; requires human 7/12 arbitration (never auto-clipped). |
| **KI-03** | Unarbitrated `CONFLICT_FLAGGED` village seams | `75` seams (`858` border Gats) | Cross-village raw BhuNaksha overlaps (up to `15.8225 Ha`); quarantined as `PENDING` until revenue-record arbitration. |
| **KI-04** | Total human review workload | `6,829` `PENDING` rows | `6,754` parcel reviews (`219` `P0_CRITICAL`, `710` `P1_HIGH`, `5,825` `P2_MEDIUM` incl. `v2`) + `75` seams awaiting Phase 6 review UI workflow. |
| **KI-05** | Missing imagery acquisition dates | Cached Google/ESRI XYZ tiles | Cached tile timestamps are not treated as verified satellite acquisition dates; cross-provider agreement is not absolute accuracy. |
| **KI-06** | Pre-existing `< 5 cm` corners/shards | `62` parcels (`4` shards `< 10 m²`) | Preserved intentionally; all `62` already have valid `EPSG:4326` geometry. |
| **KI-07** | Zero seeded live `users` accounts | `0` rows in `users` | Secure admin/operator accounts must be provisioned via `hash_password()` before enabling live UI logins in Phase 6. |
