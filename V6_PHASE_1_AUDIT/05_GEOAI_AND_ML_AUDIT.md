# 05 — GeoAI & Machine Learning Audit

## 1. Existing Model Architecture & Feature Engineering (`VERIFIED`)

| Component | Details Verified in Code/Artifacts |
|---|---|
| **Feature Extractor** | `bund_features.py:7-137` (`extract_pixel_features`) computes **24 hand-crafted pixel features**: `gray_norm`, CIE `L/a/b`, HSV `S/V`, `ExG`, `NDGR`, Sobel gradients (`sigma=1, 2, 4` + `ExG` + `LAB`), 3-scale structure tensor coherence (`coh_s/m/l`), morphological top-hat/black-hat (`5×5`, `11×11`), local contrast (`5×5`, `11×11`, `ExG 9×9`), and `|Laplacian|`. |
| **Deployed V4 Model** | `models/bund_detector_v4_numpy.npz` — Pure-NumPy **3-layer MLP (`24 → 96 → 48 → 1`)** (`W1: (24,96)`, `W2: (96,48)`, `W3: (48,1)`, ReLU + sigmoid, standardized via `scaler_mean`/`scaler_scale`). |
| **Inference Pipeline** | `bund_features.py:244-406` (`predict_v2_fields_numpy` / `predict_v3_fields_numpy`) runs horizontal stripes (`stripe_h=1024, halo=32`) and outputs 4 maps: `p_bund` (blended `0.58 * (0.72*MLP + 0.28*struct) + 0.42*c_wall`), plus **heuristic (non-learned)** channels `c_wall`, `c_int` (DoG asphalt/water ribbon), and `c_wat` (blue-dark smooth water). |
| **Earlier Baselines (`02_train_validate_bund_model.py`)** | `bund_detector_best.joblib` (`HistGBT_Regularized`), `LogReg_Baseline`, `ExtraTrees_Bund`, and `bund_detector_numpy.npz` trained solely on `Malegaon_Khurd` (`mmkh_spatial_splits.npz`). |

---

## 2. Training Data, Splits & Evaluation Audit (`VERIFIED`)

### A. Malegaon Khurd Gold Benchmark (`01_prepare_mmkh_training.py`, `models/mmkh_model_eval.json`)
- **Labels:** Positive (`1`) within `<= 2.2 px` (~1.3 m) of `final_gat_mmkh.kmz` boundaries; Negative (`0`) `> 7.0 px` (~4.2 m) inside polygons; `2.2–7.0 px` ignored.
- **Splitting:** 5×5 spatial checkerboard (`block_id = 0..24`) within **one village** (`Malegaon_Khurd`). Neighboring blocks from the same village share terrain/soil/crop characteristics, which risks optimistic validation compared to unseen talukas.
- **Verified Metrics (`mmkh_model_eval.json`):**
  - `LogReg_Baseline`: Test ROC-AUC `0.7162`, PR-AUC `0.5143`, F1 `0.5794`
  - `ExtraTrees_Bund`: Test ROC-AUC `0.7415`, PR-AUC `0.5465`, F1 `0.5982`
  - `HistGBT_Regularized`: Test ROC-AUC `0.7450`, PR-AUC `0.5474`, F1 `0.6040` (`precision = 0.4752`, `recall = 0.8285`)

### B. V4 Multi-Village Model (`02c_train_v4_multivillage_model.py`, `models/v4_model_eval.json`)
- **Critical Label Bias (`VERIFIED` at `02c_train_v4_multivillage_model.py:88-92`):** Non-gold training villages were sampled from **V3-aligned outputs** and filtered by `edge_strength >= 0.075` (positives) and `edge_strength <= 0.055` (negatives). This creates circular self-training and restricts evaluation to high-contrast pixels.
- **Generalization Gap (`VERIFIED` in `models/v4_model_eval.json`):**
  - `multi_test_roc_auc = 0.9503`, `multi_test_pr_auc = 0.9260`, `multi_test_f1 = 0.8380` (on edge-filtered V3 pixels).
  - **`mmkh_gold_test_roc_auc = 0.7266`**, **`mmkh_gold_test_pr_auc = 0.5701`** (on unfiltered `Malegaon_Khurd` gold benchmark — a **-0.2237 ROC-AUC drop**).

---

## 3. Capability Assessment: Physical Features vs. Legal Boundaries

| Feature Class | Can Current V4 Distinguish It? | Technical Evidence |
|---|---|---|
| **Field Bunds (Permanent)** | **Partial** (`0.73` AUC) | Detects high-contrast bunds, but low precision (`~0.48`) yields frequent false positives |
| **Agricultural Crop Rows / Plow Lines** | **No** (`VERIFIED`) | Pixel-wise `24`-feature MLP lacks receptive field & multi-date invariance; periodic crop edges trigger high `grad_g1`/`grad_exg_2` |
| **Internal Farmer Sub-Divisions** | **No** (`VERIFIED`) | Cultivated sub-plots look identical to legal Gat bunds in single-date RGB imagery |
| **Asphalt Roads & Canals** | **Partial** (`VERIFIED`) | Detected via heuristic HSV/RGB rules (`c_int`, `c_wat` in `bund_features.py:309-327`), not learned/validated heads |
| **Tree Shadows Along Canals** | **No** (`VERIFIED`) | Dark tree canopies & cast shadows create strong `c_wall` gradients 3–8 m beside true canal banks |
| **Legal Cadastral Boundaries** | **No** (Fundamental Limit) | Legal ownership boundaries are juridical entities defined by survey records and landmarks—not observable from RGB imagery alone when no physical bund exists |

---

## 4. V6 GeoAI Recommendations

1. **Immediate (No GPU Required): Multi-Date Edge Persistence + Canopy/Shadow Masking:** Combine 3–4 imagery dates/sources (e.g., Google + ESRI Wayback dry/post-harvest + Sentinel-2) via temporal median/geometric mean so seasonal crop rows cancel out while permanent bunds persist. Suppress tree-shadow edges using `ExG` + low-luminance shadow masks (`v6_multidate_edges.py` prototypes this).
2. **Medium-Term Spatial Segmentation (`U-Net` / `DeepLabV3+`):** Once **10–15 geographically separated villages** have verified ground-truth boundaries, train a multi-head U-Net / DeepLabV3+ (`256×256` / `512×512` patches, strict village-level holdout split — never same-village checkerboards) predicting separate calibrated probabilities for `p_bund`, `p_road`, `p_canal`, `p_shadow`, and `p_boundary_confidence`.
3. **SAM (Segment Anything Model) Role:** Use SAM strictly as an **assisted annotation / candidate field-enclosure tool** for human QA/labeling acceleration—never as an autonomous legal-boundary generator.
4. **Architectural Separation:** Always treat GeoAI outputs as **physical evidence priors** weighted by confidence, never as authoritative legal boundaries overriding verified survey/GCP control.
