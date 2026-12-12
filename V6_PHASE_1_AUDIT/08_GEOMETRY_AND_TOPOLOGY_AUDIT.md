# 08 — Geometry & Topology Audit

## 1. Summary of Verified Topology Findings (`Baramati_V5_Village_Accuracy_Audit.csv`)

| Topology Metric | V4 Audit (`Baramati_117_AI_Alignment_Audit.csv`) | V5 Audit (`Baramati_V5_Village_Accuracy_Audit.csv`) | Verification & Root Cause |
|---|---:|---:|---|
| **Total Villages Audited** | 117 | 117 | `VERIFIED` |
| **Total Polygons** | 58,398 | 58,398 | `VERIFIED` (`51,934` SQLite + `1,380` split + `5,084` public) |
| **Internal Gat-to-Gat Overlaps (`> 1 m²`)** | Reported via `overlap_pct` only | **9,442** pairwise overlaps | `VERIFIED` (`STRtree` pairwise intersection in `v5_validation.py:92`) |
| **Interior Gap Slivers (`2–5000 m²`)** | Not reported | **17,222** gaps | `VERIFIED` (`unary_union` interior ring check in `v5_validation.py:109`) |
| **Invalid / Foldover Polygons** | `0` (`all_valid=True`) | **3** (all in `Malegaon_Khurd`) | `VERIFIED` in V5 (`Gat 132` x2, `Gat 138` collapsed under `cluster_tol_m=0.05`); `CONTRADICTED` by V4 `all_valid=True` |
| **Cross-Village Seam Overlap Trimmed** | **533.53 Ha** (`seam_trimmed_ha`) | Preserved as area change | `VERIFIED` — V4's `resolve_locked_overlaps` clipped downstream polygons |
| **Villages with `> 3%` Area Loss** | Not directly flagged | **9 villages** (`-3.03%` to `-7.25%`) | `VERIFIED`: `Malwadi_Late` (`-7.249%`), `Sastewadi` (`-4.377%`), `Shirshne` (`-4.138%`), `Malshikarewadi` (`-3.484%`), `Sayambachiwadi` (`-3.467%`), `Sortewadi` (`-3.404%`), `Supa` (`-3.32%`), `Nepatwalan` (`-3.194%`), `Rui` (`-3.03%`) |
| **Cross-Village Seams Checked / Passing** | Not checked | **477 checked / 464 passing (97.3%)** | `VERIFIED` (`Baramati_V5_Seam_Validation_Report.csv`) |

---

## 2. Top Overlap & Gap Offenders (`VERIFIED`)

- **Worst Internal Overlap Villages:** `Karhati` (`314`), `Parwadi` (`221`), `Morgaon` (`187`), `Baramati_Rural` (`178`), `Kalkhairewadi` (`178`).
- **Worst Interior Gap Villages:** `Parwadi` (`616`), `Korhale_Khurd` (`542`), `Jalgaon_Supe` (`531`), `Karhavagaj` (`467`), `Baramati_Rural` (`460`).

### Root Causes of Internal Overlaps & Gaps
1. **Un-noded T-Junctions Between SQLite & WMS:** `SQLite` Gat vectors and `WMS` raster-recovered roads/canals (`recover_missing_wms_polygons`) are combined as independent polygon lists without raw-space `unary_union` + `polygonize` noding. When a Gat edge meets a road edge mid-segment, `cKDTree` vertex clustering (`r=1.4 m` at `alignment_core.py:605`) misses the T-junction, leaving 1–5 m gaps or overlaps.
2. **Post-Snap `make_valid()` Repair (`alignment_core.py:1601-1643`):** Repairing individual polygons independently after `stage4b_v4_straight_snap` breaks shared edge coordinates with neighboring polygons.
3. **Destructive Overlap Trimming (`alignment_core.py:1505-1552`):** `resolve_locked_overlaps` removes `p.difference(locked_union)` from downstream villages without adjusting upstream boundaries, directly causing the `-3.03%` to `-7.25%` area losses.

---

## 3. Flagged Cross-Village Seam Problems (`13 / 477` Seams Failing, `VERIFIED`)

| Village A | Village B | Overlap (Ha) | Seam Mismatch (m) | Diagnosis |
|---|---|---:|---:|---|
| `Jalgaon_KP` | `Sayambachiwadi` | **7.0298** | 0.0 | Likely duplicate border Gat digitization or shifted river/canal claim across village boundary |
| `Late` | `Malwadi_Late` | **0.5090** | 0.0 | Border overlap / aggressive BFS trim (`Malwadi_Late` lost `-7.249%` area) |
| `Bhondvewadi` | `Chandgudewadi` | **0.1496** | 0.0 | Residual border overlap |
| `Malegaon_Budruk` | `Yelevasti` | **0.0902** | 0.0 | Residual border overlap |
| `Pahunewadi` | `Khandaj` | **0.0528** | 0.0 | Residual border overlap |
| `Karanje` | `Waghalwadi` | 0.0 | **12.102** | Unreconciled border gap / sequential BFS drift |
| `Waghalwadi` | `Khandobachiwadi` | 0.0 | **11.082** | Unreconciled border gap / sequential BFS drift |
| `Magarwadi` | `Modhave` | 0.0 | **10.440** | Unreconciled border gap |
| `Jaradwadi` | `Gadikhel` | 0.0 | **9.329** | Unreconciled border gap |
| `Umbarwadi` | `Murti` | 0.0 | **9.233** | Unreconciled border gap |
| `Barhanpur` | `Gojubavi` | 0.0 | **9.123** | Unreconciled border gap |
| `Sawantwadi` | `Katphal` | 0.0 | **6.393** | Unreconciled border gap |
| `Baburdi` | `Tardoli` | 0.0 | **5.863** | Unreconciled border gap |

---

## 4. V6 Topology & Seam Architecture Recommendation
1. Build a **single shared-arc planar topology** (`PostGIS Topology` or raw-space `unary_union` + `polygonize`) *before* alignment, resolving `Jalgaon_KP <-> Sayambachiwadi` (`7.03 Ha`) against 7/12 village records first.
2. Deform **shared vertices**, never independent polygons.
3. Solve inter-village seam nodes **simultaneously** across regional blocks or the full taluka using sparse weighted least squares (`scipy.sparse.linalg.lsqr`).
