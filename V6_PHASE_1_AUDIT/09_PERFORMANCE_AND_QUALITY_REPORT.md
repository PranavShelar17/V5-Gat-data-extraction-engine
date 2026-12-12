# 09 — Performance & Quality Verification Report

## 1. Execution Performance Metrics (`VERIFIED`)

| Metric | Value | Source File |
|---|---|---|
| **Villages Processed (V4 & V5)** | **117 / 117** (`0` runtime failures) | `Baramati_117_AI_Alignment_Audit.csv`, `Baramati_V5_Processing_Summary.json` |
| **Total Exported Polygons** | **58,398** (`51,934` SQLite + `1,380` split + `5,084` public) | `Baramati_117_AI_Alignment_Audit.csv` |
| **Total Union Area** | **135,418.12 Ha** | `Baramati_117_AI_Alignment_Audit.csv` |
| **Total V4 Compute Time (sum across 117 villages)** | **24,743.1 s** (`~6.87 hours`, avg `211.5 s` / village; z19 villages up to `646.7 s`) | `Baramati_117_AI_Alignment_Audit.csv` |
| **V5 Audit & Seam Evaluation Time** | **125.9 s** (`~2.1 min` over cached checkpoints) | `Baramati_V5_Processing_Summary.json` |
| **Master Packaging Time (`06_package_master_deliverables.py`)** | **14.3 s** (KMZ `18.18 MB`, GPKG `62.12 MB`) | Run output log |
| **Per-Gat Export Time (`07_export_per_gat_kmls.py`)** | **42.8 s** (`51,924` Gat KMLs, `5,084` public KMLs, `247,988` CSV rows) | Run output log |

### Identified Performance Bottlenecks (`VERIFIED`)
1. **Sequential Village Processing:** `05_run_all_baramati_117.py` runs villages strictly one-by-one in BFS order (`~6.9 hrs` total); cannot parallelize across CPU cores/workers without removing sequential BFS locks.
2. **Repeated Full-Mosaic Feature Extraction:** `extract_pixel_features` computes 24 float32 channels over giant `z19` mosaics (up to `~150 MP`), even with 240 m ROI stripe masking.
3. **Pure-Python Shapely Loops:** `recover_missing_wms_polygons`, `resolve_locked_overlaps`, and `build_gpkg` parse/serialize WKT/WKB in Python single-threaded loops.

---

## 2. Verification of Previously Reported Metrics (Section 13 Checklist)

| Reported Figure | Verification Status | Exact Repository Evidence |
|---|---|---|
| **117 villages processed** | **VERIFIED** | `Baramati_V5_Village_Accuracy_Audit.csv` (117 rows), `Baramati_117_AI_Alignment_Audit.csv` (117 rows) |
| **Approximately 58,398 Gat polygons** | **VERIFIED** | Exact sum of `total_exported_polygons` = **58,398** across both V4 and V5 audit CSVs (`51,934` official + `1,380` split + `5,084` public) |
| **9,442 internal overlaps** | **VERIFIED** | Exact sum of `overlap_count` = **9,442** in `Baramati_V5_Village_Accuracy_Audit.csv` |
| **17,222 interior gap slivers** | **VERIFIED** | Exact sum of `gap_count` = **17,222** in `Baramati_V5_Village_Accuracy_Audit.csv` |
| **12,430 Gat flags** | **VERIFIED** | `Baramati_V5_Unresolved_Boundaries.csv` contains **12,430** rows (`12,427` `NEEDS_REVIEW` + `3` `UNRESOLVED`) |
| **464/477 cross-village seams passing** | **VERIFIED** | `Baramati_V5_Seam_Validation_Report.csv` contains **477** rows, **464** with `seam_ok == True` (`13` failing) |
| **Malegaon_Khurd median alignment error of 26.2 metres** | **PARTIALLY VERIFIED** | Recorded (`26.217 m` on 49 held-out `aud_pts`) during `v5_ground_matching.py` benchmark run (`task-242` log), **not** stored in `Baramati_V5_Village_Accuracy_Audit.csv` (which logs `0.0 m` because the MMKH checkpoint stores the gold KMZ itself) |
| **Malegaon_Khurd P95 error of 60.6 metres** | **PARTIALLY VERIFIED** | Recorded (`60.552 m` on 49 held-out `aud_pts`) during `v5_ground_matching.py` benchmark run (`task-242` log), not in the main CSV |
| **3 invalid/foldover polygons** | **VERIFIED (V5) / CONTRADICTED (V4)** | `Baramati_V5_Village_Accuracy_Audit.csv` logs `3` (`Gat 132` x2, `Gat 138` in `Malegaon_Khurd`); `Baramati_117_AI_Alignment_Audit.csv` (V4) reports `all_valid = True` (`0` invalid) |
| **9 villages with more than 3% area loss** | **VERIFIED** | `Baramati_V5_Village_Accuracy_Audit.csv`: `Malwadi_Late` (`-7.249%`), `Sastewadi` (`-4.377%`), `Shirshne` (`-4.138%`), `Malshikarewadi` (`-3.484%`), `Sayambachiwadi` (`-3.467%`), `Sortewadi` (`-3.404%`), `Supa` (`-3.32%`), `Nepatwalan` (`-3.194%`), `Rui` (`-3.03%`) |

---

## 3. Validation Status Distribution (`Baramati_V5_Processing_Summary.json`, `VERIFIED`)
- **Villages (`117`):** `VERIFIED: 0`, `VISUALLY_ALIGNED: 116`, `NEEDS_REVIEW: 0`, `UNRESOLVED: 1` (`Malegaon_Khurd`).
- **Individual Gats (`58,398`):** `VERIFIED: 51` (against `final_gat_mmkh.kmz` benchmark), `VISUALLY_ALIGNED: 45,917`, `NEEDS_REVIEW: 12,427`, `UNRESOLVED: 3`.
- **Important Note on `distortion_safe` (`VERIFIED`):** All `117` rows in `Baramati_V5_Distortion_Report.csv` currently show `distortion_safe = False` due to pre-fix thresholds (`max_disp_m = 180 m` and uncleaned `op.area > 1.0` on tiny slivers) present when that batch ran.
