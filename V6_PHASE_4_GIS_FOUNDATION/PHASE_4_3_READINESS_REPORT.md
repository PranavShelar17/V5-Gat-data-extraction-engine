# Phase 4.3 Readiness Report — Geometry Quality Engine

**Prerequisite:** Phase 4.2 (`raw_geometry.py`) verified & passing (`18 / 18`)  
**Target Module for Phase 4.3:** `acis_v6/backend/app/gis/geometry_quality.py` (`Module 2` from `03_GEOMETRY_QUALITY_ENGINE_DESIGN.md`)

---

## 1. Proposed Implementation Plan for Phase 4.3

1. Build non-destructive **`evaluate_village_geometry_quality(dataset: RawVillageDataset, config: QualityConfig | None = None)`** inspecting all 13 documented checks cleanly without modifying `RAW_BHUNAKSHA`:
   - `INVALID_POLYGON`, `SELF_INTERSECTION` (including loading `RejectedRawRecord` items from `dataset.rejected_records`!), `EMPTY_GEOMETRY`, `DUPLICATE_GEOMETRY`, `DUPLICATE_GAT_ID`, `UNEXPECTED_GEOM_TYPE`, `ZERO_AREA_GEOMETRY`, `EXTREMELY_SMALL_POLYGON` (`< 10 m²` `HIGH`, `10–100 m²` `MEDIUM`), `UNEXPECTED_MULTIPART`, `COORDINATE_OUTLIER`, `SUSPICIOUS_AREA_CHANGE` (`measured_area` vs `recorded_area_ha`), `INVALID_OR_SPIKE_RING` (consecutive duplicate vertices, `< 0.01 m` zero-length segments, `< 1°` needle spikes), and `UNUSUAL_INTERNAL_HOLES`.
2. Emit structured `GeometryQualityIssue` records with `(village_code, parcel_id, gat_no, issue_category, severity, source_geom_version_id, metric_value, diagnostic_msg, recommended_action)` plus aggregate `VillageQualityReport` counts.
3. Add comprehensive automated unit tests with synthetic corrupted geometries + controlled read-only benchmark runs against `Ambi_Khurd` (`Gat 801` `0.026 m²`), `Chandgudewadi` (`Gat 369/370` `-99.9%` area discrepancy), `Naroli` (`Gat 113` self-intersection), and `Malegaon_Khurd`.

---

## 2. Approval Request

Phase 4.2 is complete and verified. **Do you explicitly approve proceeding with Phase 4.3 (`Geometry Quality Engine`) implementation?**
