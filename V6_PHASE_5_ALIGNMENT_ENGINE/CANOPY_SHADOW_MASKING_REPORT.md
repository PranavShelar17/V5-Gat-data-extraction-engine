# Canopy Shadow Masking & Land-Cover Separation Report (Phase 5.3)

**Date:** 2026-12-15  
**Configuration:** `ShadowMaskConfig` in [boundary_evidence.py](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/backend/app/alignment/boundary_evidence.py)  
**Important Methodological Disclosure:** This classifier uses deterministic multi-spectral & structural heuristics (`ExG = 2G - R - B`, HSV luminance/saturation, local value texture variance, and multi-scale gradient ratios) calibrated on visual RGB caches — it is **not** a supervised semantic segmentation neural network.

---

## 1. Classification Logic & Non-Destructive Preservation Rules

| Land-Cover / Artifact Class | Operational Criteria (`ShadowMaskConfig`) | Treatment of Co-Located Boundary Evidence |
|---|---|---|
| **Dense Tree Canopy (`canopy_mask`)** | Smoothed `GaussianBlur(ExG > 0.14, 15×15) > 0.22` | Separated cleanly from neutral asphalt/dirt roads (`road_cue_mask`) and dark canals (`water_cue_mask`) |
| **Cast Tree Shadow (`canopy_cast_shadow_mask`)** | Dark neutral pixels (`HSV_V < 0.26`, `HSV_S <= 0.72`) inside a `25 px` (`~7 m` at `z18`) canopy halo excluding dense tree interior | Down-weights gradient pull (`shadow_weight in [0.25, 1.0]`) so roadside tree avenue shadows stop pulling road corridors laterally |
| **Water / Canal Channel (`water_cue_mask`)** | Dark (`HSV_V < 0.24`), non-green (`ExG < 0.04`), locally smooth (`local_var < 0.0025`) **outside** tree canopy halo | Prevents dark smooth canals/streams from being misclassified as cast shadows |
| **Road Surface Cue (`road_cue_mask`)** | Low saturation (`HSV_S < 0.16`), moderate/bright reflectance (`0.26 <= HSV_V <= 0.88`), low `|ExG| < 0.06` outside canopy | Distinguishes exposed paved/murum roads from vegetation/crops during WMS corridor labeling |
| **Ambiguous Canopy Edges (`AMBIGUOUS_CANOPY_EDGE`)** | `raw_edge_primary >= 0.42` coinciding with `canopy_cast_shadow_mask` or shaded canopy proximity | **Preserved & vectorized separately (`confidence <= 0.40`) for human review rather than erased** |

---

## 2. Quantitative Metrics Across All 117 Baramati Villages

Aggregate measurements computed inside each village's `120 m`-buffered parcel ROI (`Google z18`, `0.5674 m/px`):

| Diagnostic Metric | Minimum | Taluka Median | Maximum | Technical Observation |
|---|---:|---:|---:|---|
| **Tree Canopy Fraction (`canopy_pct`)** | `0.181%` | **`4.506%`** | `53.458%` | Wide variation from sparse dryland plateaus (`0.18%`) to heavily wooded sugarcane/orchard riverbelts (`53.5%`) |
| **Cast Canopy Shadow Fraction (`canopy_cast_shadow_pct`)** | `0.005%` | **`3.110%`** | `13.398%` | Significant roadside & canal avenue shadow presence across irrigated Baramati tracts |
| **Flagged Ambiguous Region (`ambiguous_pct`)** | `0.002%` | **`1.432%`** | `7.844%` | Yielded **`2,477`** preserved `AMBIGUOUS_CANOPY_EDGE` polylines (`length >= 40 m`) queued for QA visibility |
| **Mask Confidence (`mask_confidence`)** | `0.7172` | **`0.7685`** | `0.7800` | Penalized automatically in villages with heavier shaded-edge ambiguity |

---

## 3. Limitations & Risks Requiring Phase 5.4+ Safeguards

1. **Seasonal Irrigated Cropland Overlap with `ExG`:** Dense dark-green sugarcane or horticulture crops close to road edges can raise `ExG > 0.14` and cause crop-edge illumination dropoffs to be flagged as `ambiguous_pct` (contributing to higher canopy % in fertile irrigated villages).
2. **Purely RGB Reflectance Sensitivity:** Without Near-Infrared (NIR) bands or LiDAR canopy height, dark wet plowed black-cotton soil can resemble shaded edge margins — reinforcing why uncertain shadow edges are kept as **`AMBIGUOUS_CANOPY_EDGE` (`confidence <= 0.40`)** rather than hard-deleted or treated as ground truth.
