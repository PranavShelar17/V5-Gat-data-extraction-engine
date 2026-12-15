# Phase 4 Known Issues, Data Limitations & Risks Register

**Date:** 2026-12-14  
**Scope:** Full 117-village Baramati cadastral baseline (`51,922` `RAW_BHUNAKSHA` parcels + `9` source rejections)

---

## 1. Ground Control & Positional Accuracy Limitations (`CRITICAL`)

| Limitation / Risk | Current Verified Metric | Operational Impact & Guardrail |
|---|---|---|
| **Zero Independent Survey / GNSS Control Points** | `acis_v6.ground_control_points = 0` (`0 / 117` villages GCP-verified; `302 / 307` seams `UNVERIFIED_NO_GCP`) | Valid planar topology proves vector sheet consistency **only**. BhuNaksha sheets are known from Phase 1/4 imagery checks to suffer `26–330 m` spatially varying ground drift. No alignment metric can be validated without Phase 5 GCPs. |
| **Single-Side Non-RTK Visual Reference (`Malegaon_Khurd`)** | `5 / 307` seams `VISUAL_REFERENCE_ONLY_ONE_SIDE` (`final_gat_mmkh.kmz`) | Useful as visual benchmark calibration on one village only; **must not** be promoted as legal survey truth or used to lock neighboring villages unconditionally. |

---

## 2. Pre-Existing Source Data Defects Preserved in `RAW_BHUNAKSHA` / `ingestion_rejections`

1. **`9` Unrepaired Self-Intersecting Source Parcels (`Ring Self-intersection`):**
   - Preserved strictly in `ingestion_rejections` (excluded from planar graph generation, never silently repaired):
     `Naroli` Gat `113`, `Shirsuphal` Gat `179`, `Parwadi` Gat `835`, `Tandulwadi` Gat `253`, `Tardoli` Gat `352`, `Vadgaon_Nimbalkar` Gat `83`, `Hol` Gat `6`, `Nimbut` Gat `292`, `Vanjarwadi` Gat `24`.
   - **Risk:** Aligning villages without tracking these `9` missing polygons creates holes or boundary ambiguities where they sit inside or on village borders (`Naroli`, `Shirsuphal`, etc.). Requires explicit QA triage in QGIS before Phase 5.

2. **`258` Internal Overlap Pairs (`70.595 Ha` Planar Footprint, incl. `227` Duplicate Coverages):**
   - Concentrated in **`Dorlewadi`** (`14` duplicate pairs = `12.65 Ha`), **`Pandare`** (`8` pairs = `10.75 Ha`), **`Undawadi_KP`** (`32` overlap pairs = `9.27 Ha` + `19` un-noded crossing nodes), **`Mudhale`** (`14` pairs = `4.55 Ha`), **`Malegaon_Budruk`** (`1` pair = `4.17 Ha`), **`Jalgaon_Supe`** (`7` pairs = `2.55 Ha`), **`Modhave`** (`1` pair = `2.16 Ha`), **`Gunawadi`** (`4` pairs = `1.88 Ha`).
   - **Risk:** Blindly building or smoothing polygons without modeling `OVERLAP_FACE` (`262` faces) triggers cascade corruption or area deletion.

3. **`1,050` Internal Uncovered Voids (`1,255.73 Ha`), Driven by `682` Missing Public Infrastructure Corridors:**
   - Top void villages: **`Vadhane`** (`83.25 Ha` across `14` gaps), **`Gojubavi`** (`58.59 Ha` across `8` gaps), **`Shirsuphal`** (`45.89 Ha`), **`Mudhale`** (`40.65 Ha`), **`Bhondvewadi`** (`35.76 Ha`), **`Morgaon`** (`31.47 Ha`), **`Katphal`** (`30.07 Ha`), **`Dhakale`** (`29.50 Ha`).
   - **Root cause:** Public roads, canals, nallahs, and unnumbered `+P` / `+S` features were NOT present in `SQLITE_GAT`; snapping across wide internal voids (`> 10–30 m`) would erroneously collapse public corridors into private Gat boundaries.

4. **`13` Cross-Village Raw Border Overlaps (`66.500343 Ha`) & `Sayambachiwadi` Cluster:**
   - `9` major conflicts (`> 0.01 Ha`): `Karhati <-> Jalgaon_Supe` (`15.8225 Ha`), `Lonibhapkar <-> Sayambachiwadi` (`15.5557 Ha`), `Sayambachiwadi <-> Bhilarwadi` (`13.9020 Ha`), `Sayambachiwadi <-> Jalgaon_KP` (`12.9034 Ha`), `Deulgaon_Rasal <-> Jalgaon_Supe` (`3.7478 Ha`), `Sayambachiwadi <-> Mudhale` (`1.5740 Ha`), `Jalgaon_Supe <-> Jalgaon_KP` (`1.5501 Ha`), `Sayambachiwadi <-> Jalkewadi` (`0.8380 Ha`), `Sayambachiwadi <-> Malwadi` (`0.6068 Ha`), plus `4` sub-`1 m²` micro-overlaps (`0.000144 Ha`).
   - **Risk:** **`Sayambachiwadi`** alone appears in **`6 / 9`** major border overlaps (`45.38 Ha`). Simultaneous global seam solver (`lsqr`) in Phase 5 MUST isolate these `9` pairs as `CONFLICT_FLAGGED` revenue-record disputes rather than averaging vertices across conflicting village digitizations.

5. **Non-Uniformity & Topological Stress Markers:**
   - `21` un-noded crossing nodes across villages (notably `Undawadi_KP` `19`, `Jalgaon_Supe` `2`), `31` high-degree vertices (`deg >= 6`, led by `Dandwadi` `4`), `3` degenerate shard parcels, `752` legitimate small parcels (`< 100 m²` / narrow legal strips), and `40,096` parcels flagged for `SUSPICIOUS_AREA_CHANGE` between BhuNaksha polygons and 7/12 revenue area records.

---

## 3. Infrastructure & Engineering Risks

1. **Legacy Source CRS Header Mismatch (`EPSG:32643` label on `EPSG:4326` lat/lon coordinates):** Handled reliably inside `acis_v6` ingestion via explicit `interpreted_crs` recording, but any direct external SQL/OGR tool reading legacy `soilpilot_cadastral.sqlite` must not trust `source_crs` uninspected.
2. **Persistence Throughput Scaling Beyond `1` Taluka:** Current ORM persistence took `487.301 s` (`50.0%` of Pass 1 runtime) for `117` villages (`~465k` rows, `+320.11 MiB`). Scaling across all `358` Maharashtra talukas (`~43,000` villages) sequentially via ORM would take `~50` hours per run and `~115 GB` per full stage snapshot unless optimized with PostgreSQL binary `COPY` / multiprocessing workers and lifecycle archiving for superseded experimental runs.
3. **Read-Only Multi-Date Imagery & Feature Extractors Not Yet Integrated in `acis_v6`:** Satellite tiles (`bund_detector_v4_numpy.npz`, multi-date imagery, OSM/PMGSY road & canal centerlines) remain in the legacy filesystem pending Phase 5 ingestion into `imagery_sources` and `boundary_evidence`.
