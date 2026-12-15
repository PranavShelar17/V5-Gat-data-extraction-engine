# 05 — Stage C Village-by-Village Transaction Architecture

**Design Standard:** **117 Villages = 117 Independent Transaction Scopes (`session_scope()`)**

---

## 1. Village Metadata Completeness Verification

Cross-checking all `117` Baramati villages (`taluka_code = '13'`) across SQLite and `SoilPilot_Pune_District_Data/baramati_village_mapping.py`:
- **Canonical Village Keys:** `117` unique `village_code` values matched `1:1` with `117` unique `giscode` identifiers.
- **Marathi Names (`village_name_mr`):** `117 / 117` present in SQLite, `0` NULL/blank values, `117` distinct names (no machine translation needed).
- **English Names (`village_name_en`):** `117 / 117` mapped cleanly in `BARAMATI_VILLAGE_NAMES`, `117` distinct names (`0` missing, `0` collisions).
- **Canonical Taluka Row:** All `117` villages attach cleanly to existing `talukas` row (`taluka_code = '13'`, `district_id = 1`).

---

## 2. Per-Village Execution Flow (Gate B)

When Gate B begins, `run_stage_c_baramati_117.py` processes each of the `117` `village_code` values sequentially inside an independent `with session_scope() as session:` block:

1. **Resolve Metadata:** Look up `(village_code, giscode, village_name_mr)` from read-only SQLite + `village_name_en` from `BARAMATI_VILLAGE_NAMES` (failing loudly if either is missing).
2. **Reconcile Village Record:** Ensure one canonical `Village` row per `giscode` / `village_code` (normalizing Stage A `Anjangaon`'s `village_name_en`).
3. **Validate All Village Features:** Check `(village, gat_no)` uniqueness, Shapely validity (`parse_and_validate_geometry`), and explicit dual-CRS conversion (`EPSG:4326` <-> `EPSG:32643`).
4. **Reject Self-Intersections Strictly:** Isolate invalid rings (`9` across `9` villages) into `ingestion_rejections` without coordinate edits or orphan owners.
5. **Idempotent Insert of New Records:**
   - Pre-existing parcels (`15` Anjangaon + `222` Malegaon_Khurd): verify exact `source_hash` match (`0` conflicts), skip duplicate inserts, record `already_existing_count`.
   - New parcels (`51,685` parcels, `246,123` owners): insert `Parcel`, `ParcelGeometryVersion (stage='RAW_BHUNAKSHA', version_no=1, is_current=True)` with `declared_crs_raw` + `interpreted_crs` in `metadata_json`, and PII-protected `ParcelOwner` rows.
6. **Per-Village Post-Insert Verification Before Commit:** Check `ST_IsValid` & `ST_IsEmpty` on inserted village geometries and match exact `accepted + rejected == total_source_fields` before committing `session_scope()`.
7. **On Failure:** Roll back **only** that village's transaction, log error cleanly (no PII), keep all prior committed villages intact, and allow resumable retry via idempotent rerun.
8. **Checkpoint Manifest:** Emit a per-village summary table (`JSON` / log) tracking `IMPORTED`, `PARTIAL`, or `FAILED` status for all `117 / 117` villages.
