# ACIS V6 Phase 5.5 Candidate Comparison Export Report
## Multi-Format Raw-vs-Candidate Bundles & Round-Trip Verification (117 Villages)

**Exporter:** [comparison_exporter.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/comparison_exporter.py) (`v6_phase5_comparison_exporter_1.0`)  
**Output Directory:** `acis_v6/data/outputs/phase5_comparison/`  
**Total Disk Footprint:** `117` village directories, **`1,287` files**, **`511,183,907` bytes** (`~487.5 MB`)  
**Read-Back Result:** **`117 / 117` village bundles passed**, **`1,872 / 1,872` checks passed**, **`0` failures** (`exports_failed = 0`, `total_export_readback_failures = 0`).

---

## 1. Per-Village Export Bundle Structure (`11` Files per Village = `1,287` Total)

Each village directory (`{village_name_en}_{village_code}/`) contains:

| Format / Path Pattern | Geometry CRS | Contents | Verified Attributes / Notice |
|---|---|---|---|
| `{Village}_phase5_comparison.gpkg` | `EPSG:32643` | 6 OGC GeoPackage layers | Written via `pyogrio.raw.write`; full spatial & lineage attributes (`parcel_id`, `gat_no`, `geom_version_id`, `cand_geom_ver_id`, `source_hash`, `accuracy_claim`). |
| `geojson/01_raw_bhunaksha_parcels.geojson` | `EPSG:4326` (`CRS84`) | Immutable `RAW_BHUNAKSHA` polygons | Original BhuNaksha parcel geometry. |
| `geojson/02_candidate_aligned_parcels.geojson` | `EPSG:4326` (`CRS84`) | Candidate aligned polygons | Candidate area/shift/status/priority/reason codes + `accuracy_claim`. |
| `geojson/03_priority_review_parcels.geojson` | `EPSG:4326` (`CRS84`) | Flagged subset (`tier != 'NONE'`) | Includes explainable triage score & truncated `240`-char rationale. |
| `geojson/04_displacement_vectors.geojson` | `EPSG:4326` (`CRS84`) | Centroid `dx_m`/`dy_m` shift lines | Emitted wherever `shift_m >= 0.05 m`. |
| `geojson/05_wms_corridors_and_uncertainty.geojson` | `EPSG:4326` (`CRS84`) | Non-dilated corridors + excluded ambiguity lines | Separates `VALIDATED_WIDTH_LE_32M` from `EXCLUDED_AMBIGUOUS_FOR_REVIEW`. |
| `geojson/06_village_seam_diagnostics.geojson` | `EPSG:4326` (`CRS84`) | Adjacent village seam diagnostics | `PENDING` vs `CONFLICT_FLAGGED`, overlap Ha, shared length, `accuracy_status`. |
| `kml/{Village}_phase5_comparison.kml` | `EPSG:4326` | Styled 6-folder visual comparison KML | Raw BhuNaksha rendered hollow gold (`ff00d7ff`); candidates cyan; priority review red (`ff0033ff`); vectors white; corridors blue; seams magenta. |
| `kml/{Village}_phase5_comparison.kmz` | `EPSG:4326` | Compressed Google Earth archive | `doc.kml` ZIP archive matching exact KML placemark counts. |
| `summary/{Village}_per_parcel_validation.csv` | Tabular (`utf-8-sig`) | All village parcels sorted by `-priority_score` | `48` audit columns; **zero PII**. |
| `summary/{Village}_comparison_summary.json` | JSON | Village counts, triage distributions, epistemic notice | Includes `upstream_wgs84_degeneracy_counts` & `epistemic_notice`. |

---

## 2. Round-Trip Verification Matrix (`16` Checks per Village x `117` = `1,872` Checks)

For every village bundle, `validate_comparison_export()` opens and reads every generated artifact back from disk:

1. **GPKG (`6` layer checks):** Verifies layer presence, exact feature count match against `manifest.expected_counts`, `EPSG:32643` CRS metadata, zero missing required fields, zero `NULL`/empty required values, `0` invalid/empty UTM polygons, and zero PII columns (`holder_name`, `khata_no`).
2. **GeoJSON (`6` layer checks):** Parses JSON `FeatureCollection`, verifies exact feature counts and required properties, confirms zero PII keys, validates every geometry with `shapely.from_geojson()`, and checks `unexpected_invalid = max(0, invalid_cnt - known_upstream_wgs84_invalid_counts[lname]) == 0`.
3. **KML (`1` check) & KMZ (`1` check):** Parses XML `<Placemark>` nodes (`total == sum(expected_counts)` across all 6 folders) and checks full text for forbidden PII column names.
4. **Comparison JSON (`1` check):** Verifies matching `village_code` and presence of all `6` layer count keys.
5. **Per-Parcel CSV (`1` check):** Confirms row count equals village parcel count (`01_raw_bhunaksha_parcels`) and zero PII column headers.

### Transparent Accounting of Upstream `EPSG:4326` Degeneracy
Across `114` villages, GeoJSON read-back found **`0`** invalid features in every layer. Across `3` villages (`Palshiwadi`, `Waghalwadi`, `Sangvi`), GeoJSON read-back faithfully observed **`2` invalid features** each in `02_candidate_aligned_parcels.geojson` and `03_priority_review_parcels.geojson`:
- `Palshiwadi` (`307`, `308`), `Waghalwadi` (`1`, `2`), `Sangvi` (`1`, `3`).
- `LayerReadbackResult.invalid_feature_count` records `2` honestly (not masked to `0`), `summary/{Village}_comparison_summary.json` logs `"upstream_wgs84_degeneracy_counts": {"02_candidate_aligned_parcels": 2, "03_priority_review_parcels": 2, ...}`, and all 6 parcels are queued as `UNRESOLVED` / `P0_CRITICAL` in `Priority_Review_Queue_Baramati_117.csv` and PostgreSQL `human_reviews`.

---

## 3. Sample Bundle Readout (`Malegaon_Khurd` & `Waghalwadi`)

- **`Malegaon_Khurd_272500130317870000`:** `222` raw parcels, `222` candidates, `197` priority-review parcels, `222` displacement vectors, `760` corridor/uncertainty lines, `5` seam lines, `0` upstream WGS84 degeneracies, `16/16` read-back checks passed.
- **`Waghalwadi_272500130317810000`:** `206` raw parcels, `206` candidates, `10` priority-review parcels, `206` displacement vectors, `174` corridor/uncertainty lines, `5` seam lines, `2` documented upstream WGS84 degeneracies (`Gat 1`, `Gat 2`), `16/16` read-back checks passed.
