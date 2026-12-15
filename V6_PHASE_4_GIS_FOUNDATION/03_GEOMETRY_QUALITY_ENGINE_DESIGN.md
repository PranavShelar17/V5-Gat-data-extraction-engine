# 03 — Module 2: Geometry Quality Engine Design

**Target Package:** `acis_v6/backend/app/gis/geometry_quality.py`  
**Implementation Stage:** **Phase 4.3**

---

## 1. Architecture Goals

Validates every `RawParcelContext` non-destructively (zero auto-repairs on `RAW_BHUNAKSHA`) and logs structured issues mapped to `(village_code, parcel_id, gat_no, issue_category, severity, geom_version_id, diagnostic_msg, recommended_action)`.

---

## 2. Comprehensive Issue Detection Matrix (All 13 Required Checks)

| # | Check Category | Detection Method (`Shapely 2.2` / `PyProj`) | Severity | Empirical Baramati Calibration | Recommended Review Action |
|---|---|---|---|---|---|
| 1 | `INVALID_POLYGON` | `not geom.is_valid` + `explain_validity(geom)` | `CRITICAL` | `9` rows already in `ingestion_rejections` | `MANUAL_QGIS_RING_FIX` |
| 2 | `SELF_INTERSECTION` | Parse `Ring Self-intersection` / `Self-intersection` from `explain_validity` | `CRITICAL` | Covers all `9` SQLite rejections (`Naroli 113` etc.) | `MANUAL_VERTEX_UNCROSS` |
| 3 | `EMPTY_GEOMETRY` | `geom is None or geom.is_empty` | `CRITICAL` | `0` in `acis_v6` post-Stage-C | `RECHECK_SOURCE_RECORD` |
| 4 | `DUPLICATE_GEOMETRY` | Normalized `SHA-256(normalize(geom_utm).wkb)` grouping within village & neighbors | `HIGH` | Catches identically digitized Gats (`e.g. MMKH`) | `DEDUPLICATE_CADASTRAL_CLAIM` |
| 5 | `DUPLICATE_GAT_ID` | Check normalized `(village_id, gat_no)` across kinds / plot IDs | `HIGH` | Detects split/duplicate Gat numbering | `VERIFY_SPLIT_OR_7_12` |
| 6 | `UNEXPECTED_GEOM_TYPE` | Reject non-Polygon/MultiPolygon before graph build | `CRITICAL` | Ensures polygon partition consistency | `EXCLUDE_FROM_PLANAR_FACES` |
| 7 | `ZERO_AREA_GEOMETRY` | `area_sqm <= 0.0` or ring signed area `== 0` | `CRITICAL` | `0` post-Stage-C (`> 0` check) | `REJECT_DEGENERATE_FEATURE` |
| 8 | `EXTREMELY_SMALL_POLYGON` | Configurable thresholds: `< 10 m²` (`HIGH`), `10–100 m²` (`MEDIUM`) | `HIGH/MED` | `4` rows `< 10 m²` (`Ambi_Khurd 801 = 0.026 m²`, `Chandgudewadi 369/370`) | `INSPECT_COLLAPSED_OR_UTILITY_PARCEL` |
| 9 | `UNEXPECTED_MULTIPART` | Non-contiguous `MultiPolygon` (`len(geoms) > 1`, components separated) | `MEDIUM` | `0` in Baramati raw SQLite; critical for future talukas | `VERIFY_LEGITIMATE_SPLIT_PARCEL` |
| 10 | `COORDINATE_OUTLIER` | Vertex outside resolved village extent `+ 5 km` buffer OR outside UTM zone corridor | `CRITICAL` | Guards corrupted lon/lat swaps / rogue vertices | `VERIFY_SOURCE_PROJECTION` |
| 11 | `SUSPICIOUS_AREA_CHANGE` | Compare `measured_area_sqm / 10000` vs `recorded_area_ha` (`> 25%` `MEDIUM`, `> 75%` `CRITICAL`) | `MED/CRIT` | Catches `Chandgudewadi 369` (`0.0008 Ha` vs `0.80 Ha` = `-99.9%`) immediately! | `AUDIT_7_12_VS_MAP_GEOMETRY` |
| 12 | `INVALID_OR_SPIKE_RING` | Duplicate consecutive vertices, zero-length segments (`< 0.01 m`), or sharp `< 1°` needle spikes | `LOW/MED` | Prevents downstream sliver generation | `REVIEW_DIGITIZATION_SPIKE` |
| 13 | `UNUSUAL_INTERNAL_HOLES` | `len(interiors) > 0` or narrow nested cutout (`hole_area < 250 m²`) | `MEDIUM` | `0` in Baramati raw SQLite | `CHECK_UNMAPPED_WELL_OR_ENCLAVE` |

---

## 3. Experimental Candidate Repairs (Strictly Isolated)

If a QA diagnostic checks whether a `Ring Self-intersection` is trivially fixable, any diagnostic `make_valid()` output runs **only in-memory or in an explicit `EXPERIMENTAL_CANDIDATE` non-authoritative diagnostic report**, never updating `RAW_BHUNAKSHA`, and requiring `qa_approver` sign-off before any Phase 7 correction stage.
