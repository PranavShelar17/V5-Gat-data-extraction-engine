# 06 — GeoAI & Multi-Source Boundary Evidence Architecture

## 1. Design Principle: Physical Evidence vs. Legal Boundaries

Satellite imagery and elevation data observe **physical surface features** (bunds, walls, crop changes, roads, canals, shadows). They **never** directly observe legal cadastral ownership boundaries when physical markers are absent or obscured. Therefore, V6 treats all GeoAI/remote-sensing outputs as **confidence-weighted physical evidence priors**, never as autonomous legal overrides.

---

## 2. Multi-Source Boundary Evidence Engine (Layer 4)

| Evidence Source | Feature Extracted | Confidence Scoring & Conflict Rule |
|---|---|---|
| **Multi-Date High-Res Imagery** (Google + ESRI + Wayback/Bing, `0.3–0.6 m/px`) | Temporal edge persistence (`geom_mean` / `median` across 3–4 dates) | Suppresses seasonal crop rows & plow patterns; high weight when persistent across dry + post-harvest seasons |
| **Vegetation & Shadow Masking** (`ExG = 2G - R - B`, HSV `V < 0.26`) | Canopy & cast-shadow mask along canals/roads | Down-weights bund/wall gradients on shadow side of dense tree rows (`0.25–0.65x`) to stop 3–8 m lateral drift |
| **Multispectral Indices** (Sentinel-2 `10 m` NDVI / NDWI) | Seasonal vegetation persistence & water ribbon mask | Resolves irrigated canals/nallas (`NDWI`) vs. temporary green crop boundaries (`NDVI` variance) |
| **Terrain / DEM & Slope** (SRTM/ALOS/CartoDEM `10–30 m` or LiDAR) | Drainage channels (`nallas`), terraced bund breaks | Distinguishes natural valley nallas from flat field subdivisions |
| **Authoritative Vector Corridors** (Offline OSM PBF, PMGSY roads, WRD canals) | Road & canal centerlines + T/X-junctions | Highest non-survey structural anchor (`macro_infra`); takes precedence over ambiguous RGB edges when matched |
| **BhuNaksha Cadastral Geometry** (`RAW_BHUNAKSHA`) | Original shape, adjacency, edge azimuths | Preserved as shape/topology regularizer; conflicts > threshold escalate to `NEEDS_REVIEW` |

**Conflict Resolution Policy:** When two physical sources disagree (e.g., RGB edge vs. road vector > `10 m`, or seasonal NDVI edge absent in dry imagery), record the disagreement in `boundary_evidence`, reduce `evidence_confidence`, and route affected Gats to human review instead of snapping to the stronger RGB gradient.

---

## 3. GeoAI Model Architecture & Lifecycle (Layer 5)

### A. Phased Model Strategy
- **V6 Pilot MVP (CPU-Ready):** Multi-date structural edge persistence + ExG/shadow masking (`v6_multidate_edges.py` upgraded to 3–4 dates) — replaces circular `02c_train_v4_multivillage_model.py` MLP dependency over time without requiring a GPU or unverified labels.
- **V6 Production (GPU Segmentation):** Replace the 24-feature pixel MLP (`bund_detector_v4_numpy.npz`, `0.7266` gold AUC) with a **multi-head U-Net or DeepLabV3+** (`256×256` or `512×512` patches, ResNet34/EfficientNet encoder) predicting 5 calibrated channels:
  1. `p_bund` (permanent agricultural field bund)
  2. `p_road` (paved/unpaved road corridor)
  3. `p_canal` (canal/stream/nalla bank)
  4. `p_shadow_veg` (canopy/shadow occlusion mask)
  5. `p_boundary_confidence` (epistemic uncertainty / multi-date agreement)
- **SAM (Segment Anything Model) Role:** Used strictly inside the **Next.js / QGIS annotation workbench** for human-assisted field enclosure polygonization on gold training villages—**never** run autonomously to redefine legal Gat lines.

### B. 10-Stage Grounded ML Lifecycle
1. **Data Collection:** Require `>= 15` geographically diverse villages spanning irrigated Nira belt, black cotton soil, dry plateau, and peri-urban zones.
2. **Annotation:** Only human-verified, GCP-anchored boundaries (never unverified V3/V4/V5 auto-aligned outputs!) are accepted as ground truth.
3. **Quality Checking:** Audit label-to-imagery alignment (`<= 1.5 px`) before training.
4. **Training & Geographic Splitting:** **Village-level holdout split** (e.g., 10 train / 3 val / 3 test villages—strictly banning same-village 5×5 checkerboards).
5. **Validation:** Evaluate boundary F1 (2 px tolerance), IoU, precision/recall, PR-AUC, and Brier calibration score.
6. **Independent Testing:** Test on unseen talukas (e.g., Indapur / Junnar) before deployment.
7. **Model Versioning:** Store weights, scaler/normalization stats, and eval JSONs in model registry (`models/v6_unet_v1/`).
8. **Deployment:** Export to ONNX / TorchScript for tiled inference inside Celery workers.
9. **Monitoring:** Track `evidence_conf` drift across districts.
10. **Retraining:** Triggered only when new verified human-approved villages are promoted.
