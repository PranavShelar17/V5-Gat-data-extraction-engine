# 07 — Stage B Completion Report (`Malegaon_Khurd`)

**Phase / Stage:** ACIS V6 Phase 3, Stage B (Complete Single-Village Import)  
**Status:** **Completed & Verified (`IMPORTED`)** — Stopped cleanly before Stage C (`117` Baramati villages)

---

## 1. Executive Outcome

- **Imported Scope:** Strictly `Malegaon_Khurd` (`माळेगांव खुर्द`, `village_code = 272500130317870000`, `giscode = RVM2513272500130317870000`).
- **Counts Verified:** `222 / 222` parcels, `222 / 222` valid `RAW_BHUNAKSHA` dual-CRS (`4326` + `32643`) geometry versions, `1,640 / 1,640` protected `parcel_owners` rows, `0` rejections, `2.408 s` runtime.
- **Stage A Preserved:** `Anjangaon` remains intact (`15` parcels, `15` raw versions, `103` owners).
- **Backup Created:** `acis_v6_pre_stage_b_20261212_163308.dump` (`122,195 bytes`, SHA-256 `3C2CB5D2...F2107`).
- **Source Untouched:** `soilpilot_cadastral.sqlite` SHA-256 identical before and after (`1bd15dcc...d8ac75ddb437`).
- **Automated Tests:** `8 / 8 passed in 2.07 s` (including idempotent re-run verification).

---

## 2. Warnings & Pre-Stage-C Note

- **Legacy CRS Warning Deduplication:** Batch JSON currently lists one warning string per polygon (`47 KB` for `222` parcels). Deduplicating warning patterns before running Stage C (`51,931` parcels) is recommended to keep summary JSON small.
- **Scope Compliance:** Zero alignment, warping, snapping, clipping, GeoAI inference, V4/V5/V6 code edits, schema alterations, or GitHub pushes occurred. Other `115` unimported Baramati villages remain outside `acis_v6` awaiting Stage C approval.

---

## 3. Approval Gate for Stage C

Execution has **stopped cleanly** after Stage B verification. Proceed to **Stage C** (`117` Baramati villages — remaining `115` full villages + remaining parcels of `Anjangaon`: `51,931` total SQLite fields, `248,007` owner rows) **only after explicit user approval**.
