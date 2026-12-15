# 04 — Idempotency & Duplicate Reconciliation Analysis

**Audit Date:** 2026-12-14  
**Scope:** Full parcel-by-parcel reconciliation of existing Stage A + Stage B records (`237` rows) against SQLite (`51,931` rows).

---

## 1. Hash-Level Reconciliation Findings (`237 / 237` Exact Match)

Cross-checking all `237` `(village_code, gat_no)` records currently stored in `acis_v6` (`parcels` + `parcel_geometry_versions` + `parcel_owners`) against read-only `soilpilot_cadastral.sqlite`:

| Check Category | Expected | Verified Result | Status |
|---|---|---|---|
| **Existing DB Keys Matched in SQLite** | `237` | `237` (`15` Anjangaon + `222` Malegaon_Khurd) | **PASS** |
| **Exact `WKB` SHA-256 Hash Matches** | `237` | **`237`** | **PASS** |
| **Changed Source Hashes (Hash Conflicts)** | `0` | **`0`** | **PASS** |
| **Legacy `field_id` Lineage Conflicts** | `0` | **`0`** | **PASS** |
| **Owner Count Mismatches on Existing Parcels** | `0` | **`0`** (`103` + `1,640` exact) | **PASS** |
| **Duplicate Candidates Within SQLite (`117` villages)** | `0` | **`0`** (`uq_parcels_identity` clean) | **PASS** |

---

## 2. Gaps Identified & Safe Remediation Before Gate B

Inspecting `pipeline.py` and live DB state uncovered two concrete improvements required in the Stage C runner during Gate B execution (zero DB modifications done now):

1. **Distinguish `already_existing` vs `newly_imported` vs `hash_conflict` in Batch Metrics:**
   - Currently `geometry_versions.py:create_geometry_version()` returns `existing_same` silently when `(parcel_id, stage, source_hash)` already exists, while `pipeline.py` increments `accepted += 1` without separating `newly_imported_count` from `already_existing_count`, and without raising/flagging if an existing `(parcel_id, 'RAW_BHUNAKSHA')` row ever has a *different* `source_hash`!
   - **Gate B Fix:** Return a status flag `(row, created: bool)` or explicitly check existing `(parcel_id, 'RAW_BHUNAKSHA')` before insert:
     - Same `source_hash` -> count as `already_existing` (skip insert, preserve existing version & owners untouched).
     - Different `source_hash` on `RAW_BHUNAKSHA` -> log a `LINEAGE_HASH_CONFLICT` rejection/halt instead of silently bumping `version_no = 2`.
2. **Stage A `Anjangaon` English Name Cleanup:**
   - Stage A stored `village_name_en = 'अंजनगांव'` for `272500130317510000` (`village_id = 1`).
   - During `Anjangaon`'s Gate B transaction, update `villages.village_name_en = 'Anjangaon'` (from `BARAMATI_VILLAGE_NAMES`) while keeping `village_name_mr = 'अंजनगांव'` and keeping its `15` existing parcels + `103` existing owners untouched, inserting only the remaining `285` parcels and `1,511` owners cleanly.
