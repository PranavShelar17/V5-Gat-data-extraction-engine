# Georeferencing & Registration Audit Report (Phase 5.2)

**Date:** 2026-12-15  
**Scope:** Non-destructive mathematical georeferencing check, image quality diagnostics, cross-provider registration analysis (`Google` vs `ESRI`), and epistemic accuracy boundaries across cached Baramati tiles (`243` audited mosaics).

---

## 1. Web Mercator (`EPSG:3857`) Grid, GSD & Coordinate Transformation Audit

Audited `geo_utils.py` (`deg2tile`, `tile2deg`, `SatellitePatch`) and `mmkh_meta.json` directly against PyProj `EPSG:3857 -> EPSG:4326` and `EPSG:3857 -> EPSG:32643` (`audit_web_mercator_tile_grid`):

- **Malegaon_Khurd `z18` Grid Check (`mmkh_meta.json` vs PyProj):**
  - Pixel dimensions: `7424 × 8704 px` (`mmkh_meta_shape == [7424, 8704]`, exact match).
  - WGS84 outer tile bounds `[74.49142456, 18.13280136, 74.53811646, 18.17064488]`: **`tile2deg_vs_epsg3857_max_residual_m = 0.0 m`** (spherical Web Mercator conversion contains zero mathematical bug).
  - Spherical Mercator formula GSD: **`0.567446 m/px`** (`mmkh_meta.json = 0.5674463340460043`).
  - Ellipsoidal UTM (`EPSG:32643`) projected GSD: **`0.566151 m/px`** (East–West) × **`0.565743 m/px`** (North–South) — a predictable `~0.23%–0.30%` conformal scale difference between Spherical Mercator WGS84 radius (`6,378,137 m`) and UTM Zone 43N ellipsoid at `~18.15°N`!
  - **Pixel-Edge vs Pixel-Center Convention:** `SatellitePatch.lonlat_to_px` treats `(0, 0)` as the top-left corner of pixel `[0, 0]`, whereas integer array indexing `img[int(py), int(px)]` samples near pixel center `(px + 0.5, py + 0.5)` — introducing at most a constant **`0.283 m`** (`0.5 px` at `z18`, `~0.14 m` at `z19`) half-pixel offset.

---

## 2. Image Quality, Corrupt Tiles & NoData / Artifact Audit

Across all **`243`** audited village tile mosaics (`sampled` + exhaustive scan on `Malegaon_Khurd` and `Pinglewasti`):

- **Zero-byte files:** **`0`** (verified across all `143,101` Google + `2,665` ESRI tiles)
- **Corrupt / unreadable JPEGs:** **`0`**
- **Solid-black NoData placeholder tiles (`>= 95%` RGB <= 3):** **`0`** (`geo_utils.download_satellite_patch` *would* paint black tiles on live HTTP failure, but cached files contain `0` black voids)
- **Saturated white clipped tiles (`>= 95%` RGB >= 252):** **`0`**
- **Solid/uniform flat tiles (`std < 1.5`):** **`0`**
- **Dark-pixel fraction (`RGB <= 3` shadows/asphalt):** `0.0%` min, **`0.021%` median**, `0.338%` max
- **Texture sharpness (`cv2.Laplacian(..., CV_32F).var()`):** `45.79` min, **`770.56` median**, `2719.04` max

*Historical risk preserved cleanly in documentation:* Legacy `v6_multidate_edges.py` (`download_esri_patch_matching`) silently allocates an empty black `Image.new("RGB")` if tiles are absent offline — meaning running it outside the `2` fully-cached ESRI villages (`Malegaon_Khurd` `z18` & `Pinglewasti` `z18/z19`) produces unflagged black NoData voids unless gated by Phase 5.2's tile coverage check (`PARTIAL_TILE_COVERAGE_...`).

---

## 3. Cross-Provider Registration Audit (`Google Satellite` vs `ESRI World Imagery`)

Using Sobel-edge normalized FFT phase correlation (`compute_tile_pair_phase_shift`, filtered cleanly to textured tiles with `laplacian_var >= 20.0` and `phase_response >= 0.08`):

### A. Zoom 18 (`16 / 16` Overlapping Villages) — Consistent `1.8–3.3 m` Eastward Offset

| Village | Overlap Tiles | Measured Tiles | Median Shift `dx` (E) / `dy` (N) | Median `residual_m` | Mean Response | Flag (`> 2.5 m`) |
|---|---:|---:|---:|---:|---:|---|
| `Malegaon_Khurd` (`100%` ESRI) | `1,085` | `27` | `+2.220 m` / `+0.662 m` | **`2.312 m`** (`P95 = 5.215 m`) | `0.2175` | `false` (`<= 2.5 m`) |
| `Pinglewasti` (`100%` ESRI) | `300` | `19` | `+2.965 m` / `-0.549 m` | **`3.117 m`** (`P95 = 3.507 m`) | `0.2124` | **`true` (`> 2.5 m`)** |
| `Baramati_Rural` | `224` | `17` | `+2.061 m` / `+0.510 m` | `2.110 m` | `0.2349` | `false` |
| `Pandharwadi` | `195` | `28` | `+2.969 m` / `-0.691 m` | `3.082 m` | `0.2003` | **`true`** |
| `Late` / `Malwadi_Late` | `96` / `98` | `24` / `19` | `+3.016 m` / `+2.622 m` East | `3.133 m` / `2.955 m` | `0.206` / `0.1464` | **`true`** |
| Remaining `10` border overlaps | `9–1,120` | `2–33` | `+1.707 m` to `+3.149 m` East | `1.776 m` to `3.303 m` | `0.1615–0.272` | `6` flagged `true` |

### B. Zoom 19 (`9` Overlapping Villages) — ESRI Upsampling / Blur Limitation
- Across all `9` `z19` overlaps (e.g., `Pinglewasti` `1,092` tiles), only **`0–5`** tiles passed the `min_response >= 0.08` gate (`0.0833–0.1033`), yielding noisy `6.23–9.27 m` shifts (`Kurnewadi`, `Malwadi_Late`, `Late` returned `0` valid matches).
- **Technical Root Cause:** ESRI World Imagery in rural Baramati appears natively coarser than `z19` (`~0.284 m/px`) and upsampled at zoom 19, flattening fine bund gradients.

---

## 4. Positional Uncertainty, Reference Separation & Invariants

- **Strict Epistemic Meaning:** Measuring a `2.31 m` (`Malegaon_Khurd`) to `3.12 m` (`Pinglewasti`) offset between Google Satellite and ESRI World Imagery proves **relative inter-provider basemap disagreement** (plus potential terrain/off-nadir lean, since `rpc_available = false` and `orthorectification_status = UNVERIFIED`). It does **NOT** prove either basemap is RTK-true, and **`0` cadastral vertices or imagery tiles were shifted**.
- **Reference Separation Verified (`verify_reference_category_separation`):**
  - `RTK_GNSS / SURVEY_RECORD`: **`0`**
  - `BENCHMARK_KMZ`: **`139`** (`SOFT`, `FIT: 86 / VALIDATE: 28 / AUDIT: 25`, `UNVERIFIED_VISUAL_REFERENCE_NOT_RTK`)
  - `boundary_evidence`: **`685`** (`ROAD_CORRIDOR`, `Pinglewasti`)
  - `imagery_sources`: **`243`** (`0` mixed into GCPs; `0` fabricated dates)
