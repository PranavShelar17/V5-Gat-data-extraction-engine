# ACIS V6 Phase 5.5 Priority Review Queue Report
## Explainable Triage Scoring, Reason Taxonomy & `PENDING` Governance State

**Master Queue CSV:** [Priority_Review_Queue_Baramati_117.csv](file:///c:/Users/Admin/Desktop/gat%20data%20exction%20as%20per%20taluk/acis_v6/data/reports/Priority_Review_Queue_Baramati_117.csv) (`1,950,012` bytes; `6,367` flagged parcel rows; `24` columns; **zero PII**)  
**Database Queue (`human_reviews`):** `6,442` total rows = `6,367` parcel triage rows (`seam_id IS NULL`) + `75` unarbitrated `CONFLICT_FLAGGED` village seam rows (`seam_id IS NOT NULL`), **`100%` with `decision = 'PENDING'` (`0` `APPROVED`)**.

---

## 1. Priority Tier Breakdown (`51,922` Parcels + `75` Seams)

| Tier | Parcel Count | Seam Review Count | Score / Rule Definition | Action Required |
|---|---:|---:|---|---|
| **`P0_CRITICAL`** | **`222`** | `0` | `score >= 45.0` OR UTM/WGS84 invalid OR foldover (`<= 0.05 m²`) OR induced overlap `> 0.25 m²` OR lost shared neighbor(s) | Mandatory geometry fix or human adjudication before any downstream approval. |
| **`P1_HIGH`** | **`710`** | **`75`** | `25.0 <= score < 45.0` (compound high area distortion + outlier shift / seam border / visual audit error) + canonical `CONFLICT_FLAGGED` seams (`score = 40.0`) | High-priority GIS inspector review against high-res basemap / 7/12 extracts. |
| **`P2_MEDIUM`** | **`5,435`** | `0` | `12.0 <= score < 25.0` (single dominant warning such as canopy ambiguity, outlier shift, seam proximity, or shard extreme `%`) | Standard queue verification during taluka QA pass. |
| **`P3_LOW`** | `0` | `0` | `score < 12.0` with minor warnings (`queue_include_tiers` excludes `P3_LOW` by default; `0` parcels fell into `0 < score < 12` because all individual reason penalties are `>= 8.0 + 4.0 = 12.0`) | N/A |
| **`NONE`** | `45,555` | `—` | Clean candidate (`CLEAN_CANDIDATE`, `VISUALLY_ALIGNED`) | Retains `UNVERIFIED_*` epistemic tag until survey/human signoff. |

---

## 2. Additive Explainable Scoring Rubric (`ValidatorConfig`)

Each parcel's score starts at `0.0` (capped at `100.0`, with `+4.0` added when independent survey control is absent `srv_cnt == 0`) using explicit, inspectable thresholds:

| Reason Code | Base Score Contribution | Trigger Condition | Observed Count (`51,922` Gats) |
|---|---:|---|---:|
| **`CLEAN_CANDIDATE`** | `0.0` | Zero rule violations triggered | `45,555` |
| **`CANOPY_OR_DISAGREEMENT_AMBIGUITY`** | `+8.0` | `>= 2` `AMBIGUOUS_CANOPY_EDGE` / `PROVIDER_DISAGREEMENT_EDGE` / `WMS_UNCERTAIN_CORRIDOR` segments within `15.0 m` | `1,856` |
| **`DISPLACEMENT_OR_VISUAL_AUDIT_OUTLIER`** | `+14.0` | Centroid shift robust `z >= 3.5` (village median + MAD) OR visual KMZ audit error `> 15.0 m` | `1,573` |
| **`HIGH_AREA_CHANGE`** | `min(35.0, 12.0 + 0.75 * \|Δ%\|)` | Non-shard parcel with `\|area_change_pct\| > 5.0%` | `1,510` |
| **`CONFLICT_SEAM_BORDER`** | `+16.0` | Parcel within `25.0 m` of an unarbitrated `CONFLICT_FLAGGED` village border seam | `858` |
| **`MISSING_OR_DISTANT_EVIDENCE`** | `+10.0` | No accepted evidence segments OR nearest accepted evidence `> 45.0 m` (and `srv_cnt == 0`, `vis_cnt == 0`) | `485` |
| **`LOW_WMS_CALIBRATION_CONFIDENCE`** | `+8.0` | Village max WMS calibration confidence `< 0.55` | `431` |
| **`SHAPE_DISTORTION_OR_SLIVER`** | `+18.0` | New sliver created (`sliver_created`) OR `\|compactness_delta\| > 0.08` | `239` |
| **`NEW_OVERLAP_INDUCED`** | `+55.0` | `cand_overlap_area_sqm - raw_overlap_area_sqm > 0.25 m²` | `145` |
| **`RIGID_FALLBACK_NO_LOCAL_SNAP`** | `+9.0` | Pure rigid translation (`max_vertex_shift > 0`, `area_change_pct == 0.0`) with residual evidence distance `> 12.0 m` | `137` |
| **`WGS84_REPROJECTION_DEGENERACY`** | `+50.0` | Valid in `EPSG:32643`, but self-intersects when reprojected to `EPSG:4326` | **`6`** |
| **`DIGITIZER_SHARD_EXTREME_PCT`** | `+15.0` | Pre-existing `< 10 m²` shard with `\|area_change_pct\| > 25.0%` | `2` |
| **`INVALID_OR_FOLDOVER_GEOMETRY`** | `+65.0` | Invalid in UTM OR empty OR area `<= 0.05 m²` | `0` |
| **`ADJACENCY_LOST`** | `+50.0` | Any raw shared-edge neighbor pair lost in candidate mesh | `0` |

*(Note: Parcels can carry multiple pipe-delimited `reason_codes`, so individual reason counts sum to more than `6,367`.)*

---

## 3. Sample of Top Flagged Items (`Priority_Review_Queue_Baramati_117.csv`)

| Rank | Tier | Score | Village | Gat No | Status | Area `Δ%` | Centroid Shift (`m`) | Reason Codes |
|---:|---|---:|---|---|---|---:|---:|---|
| `1` | `P0_CRITICAL` | `100.0` | `Dandwadi` | `478` | `NEEDS_REVIEW` | `+22.3193%` | `16.779` | `NEW_OVERLAP_INDUCED\|HIGH_AREA_CHANGE\|DISPLACEMENT_OR_VISUAL_AUDIT_OUTLIER` |
| `2` | `P0_CRITICAL` | `100.0` | `Pansarewadi` | `265` | `NEEDS_REVIEW` | `+22.8895%` | `41.818` | `NEW_OVERLAP_INDUCED\|HIGH_AREA_CHANGE\|DISPLACEMENT_OR_VISUAL_AUDIT_OUTLIER` |
| `3` | `P0_CRITICAL` | `92.43` | `Sayambachiwadi` | `110` | `NEEDS_REVIEW` | `+9.9035%` | `6.791` | `NEW_OVERLAP_INDUCED\|HIGH_AREA_CHANGE\|DISPLACEMENT_OR_VISUAL_AUDIT_OUTLIER` |
| `4` | `P0_CRITICAL` | `86.24` | `Anjangaon` | `243` | `NEEDS_REVIEW` | `+20.3136%` | `7.590` | `NEW_OVERLAP_INDUCED\|HIGH_AREA_CHANGE` |
| `5` | `P0_CRITICAL` | `85.8` | `Sonkaswadi` | `71` | `NEEDS_REVIEW` | `+19.7285%` | `3.561` | `NEW_OVERLAP_INDUCED\|HIGH_AREA_CHANGE` |
| `165` | `P0_CRITICAL` | `54.0` | `Palshiwadi` | `307` | `UNRESOLVED` | `-0.3041%` | `7.898` | `WGS84_REPROJECTION_DEGENERACY` |
| `167` | `P0_CRITICAL` | `54.0` | `Waghalwadi` | `1` | `UNRESOLVED` | `+2.0058%` | `17.448` | `WGS84_REPROJECTION_DEGENERACY` |
| `169` | `P0_CRITICAL` | `54.0` | `Sangvi` | `1` | `UNRESOLVED` | `-0.7271%` | `9.211` | `WGS84_REPROJECTION_DEGENERACY` |

*Top items #1–#2 reflect a minor solver flaw where narrow `~269 m²` parcels experienced `~60 m²` induced overlap (`ov_delta > 0.25 m²`); all `145` overlap-delta parcels sit cleanly at the very top of `P0_CRITICAL`.*

---

## 4. Reproducibility & PII Protection Checks

- **Deterministic Ranking:** `build_taluka_priority_review_queue` sorts strictly by `(PRIORITY_TIER_ORDER[tier], -priority_score, village_code, gat_no, parcel_id)`. Repeat runs yield identical `bundle_hash` values across all `114` unmodified villages (`reused_existing=True`).
- **Zero PII Confirmed:** `Priority_Review_Queue_Baramati_117.csv` contains only spatial/analytical columns (`24` headers; no `holder_name`, `khata_no`, Aadhaar, phone, or owner fields). Regex check across all `6,442` PostgreSQL `human_reviews.reviewer_notes` records returned **`0` matches** for `holder_name` or `khata_no`.
