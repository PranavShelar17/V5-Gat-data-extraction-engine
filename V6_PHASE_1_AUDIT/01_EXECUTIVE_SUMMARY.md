# 01 — Executive Summary: SoilPilot V5 Technical Audit

**Audit Date:** 2026-12-11  
**Scope:** Complete read-only audit of SoilPilot V4/V5 (`SoilPilot_Pune_District_Data/`, `05_AI_Ground_Alignment/`, SQLite database, GeoAI models, and Baramati 117-village outputs).  
**Safety Compliance:** Zero source files, databases, configurations, or geometries modified during this audit.

---

## 1. Overall Project Condition

The existing SoilPilot system successfully extracted **51,931 Baramati Gat boundaries** (out of **85,386** fields across Baramati, Indapur, and Junnar in `soilpilot_cadastral.sqlite`) and **364,113** 7/12 landholder records (`VERIFIED` via read-only SQLite query). Its V4/V5 batch pipeline processed all **117 Baramati villages** into **58,398** exported polygons (including **1,380** WMS-recovered split Gats and **5,084** unnumbered road/canal/public polygons) with zero runtime crashes and full 7/12 ownership linkage (`VERIFIED` via `Baramati_117_AI_Alignment_Audit.csv` and `Baramati_V5_Village_Accuracy_Audit.csv`).

However, the system **does not yet achieve consistent, independently verified ground accuracy** suitable for an autonomous Maharashtra-scale cadastral platform.

---

## 2. Main Verified Findings

1. **Non-Uniform Source Survey Distortion (`VERIFIED`):** Comparing raw SQLite polygons for `Malegaon_Khurd` against `final_gat_mmkh.kmz` (`v5_ground_matching` audit) showed a raw median centroid mismatch of **48.42 m** (**83.20 m** P95, **331.67 m** max) and a non-uniform internal displacement spread (`p10..p90`: `[-59.3 m, +29.8 m]` East, `[-36.5 m, +47.3 m]` North).
2. **Absence of Ground Control Points Across 116/117 Villages (`VERIFIED`):** Only `Malegaon_Khurd` (`final_gat_mmkh.kmz`) has independent ground-reference polygons (**49** held-out audit points, **51** Gats `VERIFIED`). All other **116 villages** have `independent_validation_count = 0` (`Baramati_V5_Village_Accuracy_Audit.csv`).
3. **Single-Date Pixel MLP Limitations (`VERIFIED`):** `bund_detector_v4_numpy.npz` (`24 -> 96 -> 48 -> 1` pixel MLP in `02c_train_v4_multivillage_model.py`) achieved `0.9503` ROC-AUC on edge-filtered multi-village samples (`edge_strength >= 0.075`), but dropped to **`0.7266` ROC-AUC / `0.5701` PR-AUC** on the unfiltered `Malegaon_Khurd` gold test (`models/v4_model_eval.json`). It cannot reliably distinguish legal Gat boundaries from repeating agricultural crop rows or canal tree shadows.
4. **Algorithmic Bottlenecks in `alignment_core.py` (`VERIFIED`):**
   - Hardcoded `(-24.0 m, +18.0 m)` global shift prior (`alignment_core.py:1349`).
   - Narrow-parcel anti-pinch clamp (`local_max_snap`, `alignment_core.py:715`) restricting 10–15 m roads/strips to 4–6 m snapping.
   - 30% weaker snapping force on corner junctions (`img_force[is_junction] *= 0.70`, `alignment_core.py:730`) followed by `straight_tol_m = 5.0` chord replacement (`alignment_core.py:755`).
   - Heavy L2 TPS smoothing (`1.8e5`, `125 m` grid, `±26 m` local cap, `alignment_core.py:1468`) blurring sharp sheet-seam breaks.
   - `cv2.dilate(..., kernel3)` during WMS raster recovery (`alignment_core.py:371`) introducing 1–2 px (~2–4 m) inflation.
5. **Topology & Cross-Village Seam Defects (`VERIFIED`):** Across the 117 V5-audited Baramati villages, there are **9,442** internal pairwise polygon overlaps (`> 1.0 m²`), **17,222** interior gap slivers, **3** invalid/foldover polygons in `Malegaon_Khurd`, **9 villages** with **> 3% area loss** (up to **-7.249%** in `Malwadi_Late`) caused by V4's destructive `resolve_locked_overlaps` clipping (`533.53 Ha` trimmed total), and **13 / 477** cross-village seams failing thresholds (notably `Jalgaon_KP <-> Sayambachiwadi` with **7.0298 Ha** overlap and `Karanje <-> Waghalwadi` with **12.102 m** mismatch).

---

## 3. Critical Risks

- **Legal vs. Physical Confusion:** Physical crop bunds and canopy shadows do not always coincide with legal survey lines; snapping solely to RGB gradients risks shifting legal boundaries onto temporary cultivation lines.
- **Sequential Error Propagation:** BFS locking (`05_run_all_baramati_117.py:343-394`) propagates upstream errors downstream and forces downstream land deletion (`resolve_locked_overlaps`) to achieve `0.00 Ha` overlap metrics.
- **Scale & Storage Risk for Maharashtra:** Current architecture relies on local `.json.gz` checkpoints, single-node SQLite, and Google/ESRI raster tile scraping rather than versioned PostGIS topology, multi-date imagery, and queue-based distributed workers.

---

## 4. V6 Recommendation

Build **V6** as a **topology-first, PostGIS-backed, confidence-aware Autonomous Cadastral Intelligence System**:
1. **Construct a shared-arc planar topological graph in raw space** (using `PostGIS Topology` / `unary_union` + `polygonize`) *before* any alignment so shared edges deform identically with zero internal overlaps or slivers.
2. **Establish a real GCP & Macro-Infrastructure Layer** (road/canal networks + minimal verified GCPs) and separate fitting, validation, and hidden audit splits strictly.
3. **Upgrade GeoAI** from single-date pixel MLPs to multi-date persistent edge extraction + spatial context segmentation (U-Net / DeepLabV3+) once multi-village verified labels exist.
4. **Replace sequential BFS overlap clipping with simultaneous global sparse seam adjustment** (`scipy.sparse.linalg.lsqr` / PostGIS edge-sharing) after resolving duplicate border claims (`Jalgaon_KP <-> Sayambachiwadi`).
5. **Deploy FastAPI + Next.js + MapLibre + Celery/Redis + Multi-Agent Orchestration** with role-based human-in-the-loop review for flagged `NEEDS_REVIEW` / `UNRESOLVED` boundaries.
