# 12 — V6 Quality, Accuracy & Acceptance Framework

## 1. Separation of Quality Dimensions (No Single Misleading Score)

Geometric validity (`is_valid=True`, `overlaps=0`) **never** guarantees ground positional accuracy. V6 stores and reports **8 independent quality dimensions** per Gat and per village:

1. **Positional Accuracy (`positional_metrics`):** `mean_error_m`, `median_error_m`, `p95_error_m`, `max_error_m`, `indep_check_count` — computed **strictly** against held-out `AUDIT` checkpoints (`NULL` when absent; never fabricated).
2. **Geometry Validity (`validity_metrics`):** `invalid_count`, `foldover_count` (negative signed area), `min_edge_length_m`.
3. **Topological Consistency (`topology_metrics`):** `overlap_count`, `overlap_area_sqm`, `interior_gap_count`, `unabsorbed_gap_area_sqm`.
4. **Shared-Edge Consistency (`shared_edge_metrics`):** Canonical vertex sharing ratio (`shared_arcs / total_arcs`), T-junction node integrity.
5. **Cross-Village Seam Accuracy (`seam_metrics`):** `seam_overlap_ha`, `seam_mismatch_m`, `has_duplicate_claim`.
6. **Area Preservation (`area_metrics`):** Per-Gat and village `area_change_pct` vs. `RAW_BHUNAKSHA` and `recorded_area_ha`.
7. **Evidence Confidence (`evidence_conf`):** Multi-date persistence agreement, road/canal match score, shadow penalty (`0.0–1.0`).
8. **Source Authority (`source_authority`):** Explicit lineage (`AUTHORITATIVE_VECTOR`, `RASTER_RECOVERED`, `MANUAL_BENCHMARK`, `RTK_SURVEY`).

---

## 2. Quality Status Definitions (Strict Assignment Rules)

| Status | Mandatory Qualification Conditions |
|---|---|
| **`VERIFIED`** | (1) `indep_check_count >= 5` (village) / `>= 1` (Gat) from held-out `AUDIT` RTK/verified survey points; (2) `p95_error_m <= 5.0 m` (or configured survey tolerance); (3) `invalid_count == 0`, `foldover_count == 0`, `overlap_count == 0`; (4) `\|area_change_pct\| <= 5.0%` (Gat) & `<= 1.5%` (village); (5) `seam_mismatch_m <= 2.0 m`. **Never assigned from GeoAI confidence alone.** |
| **`VISUALLY_ALIGNED`** | Valid topology (`invalid=0, foldover=0, overlap=0`), `\|area_change_pct\| <= 5.0%` (Gat) / `<= 1.5%` (village), supported by multi-date imagery/corridor evidence (`evidence_conf >= 0.55`), **but lacks sufficient independent ground checkpoints** for `VERIFIED`. |
| **`NEEDS_REVIEW`** | Valid geometry, **but** triggers any triage risk: `\|area_change_pct\| > 5%`, low multi-date edge correlation, high local shear vs. neighbors, seam overlap `> 0.05 Ha`, seam mismatch `> 5 m`, or conflicting source evidence. |
| **`UNRESOLVED`** | Invalid geometry, polygon foldover, `gap >= 250 m²` unexplained, missing/corrupt input geometry, or zero reliable alignment/evidence. |

---

## 3. Proposed Engineering Targets (Goals, Not Pre-Guaranteed Outcomes)

- **Topology Targets:** `0` invalid geometries, `0` foldovers, `0` unexplained internal overlaps, `0` unabsorbed micro-gaps (`< 250 m²`), `0` destructive area clipping (`<= ±1.5%` village-level drift).
- **Seam Targets:** `100%` of raw `> 0.10 Ha` border duplicates audited against 7/12 records; post-`lsqr` seam mismatch `<= 2.0 m` where no legal dispute exists.
- **Positional Accuracy Benchmark Gate (on `Malegaon_Khurd` Holdout & Surveyed Pilots):** Proposed engineering target of `median_error <= 5.0 m` and `p95_error <= 12–15 m` when adequate perimeter + interior GCPs are supplied (recognizing that achieving `<= 5 m` across heavily warped BhuNaksha sheets depends directly on Step 2 GCP density).
- **Smart Human Review Triage:** Rank flagged `NEEDS_REVIEW` / `UNRESOLVED` Gats by composite risk (area distortion `> 5%`, low multi-date persistence, high local shear) so QA reviewers focus on the worst `5–10%` first.
