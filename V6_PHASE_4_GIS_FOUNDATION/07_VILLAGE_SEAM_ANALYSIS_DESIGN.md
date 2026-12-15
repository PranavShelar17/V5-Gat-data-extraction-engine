# 07 — Module 7: Village Seam Analysis & Historical Baseline Design

**Target Package:** `acis_v6/backend/app/gis/village_seams.py`  
**Implementation Stage:** **Phase 4.7**

---

## 1. Objective & Strict Non-Correction Policy

Phase 4 establishes the **authoritative raw inter-village seam baseline (`RAW_BHUNAKSHA`)** across all `117` Baramati villages and compares it cleanly against preserved V5 audit findings (`Baramati_V5_Seam_Validation_Report.csv`) without modifying V5 or auto-clipping/altering any village boundary.

---

## 2. Verified Raw-vs-V5 Evidence Separating Source Errors from V5 Alignment Errors

Live queries executed on `acis_v6` (`51,922` `RAW_BHUNAKSHA` parcels) proved **two fundamentally distinct seam failure mechanisms**:

| Seam Pair | Raw SQLite Baseline (`acis_v6` Observed) | V5 Deliverable Audit (`Baramati_V5_Seam_Validation_Report.csv`) | Phase 4 Diagnosis |
|---|---|---|---|
| **`Jalgaon_KP <-> Sayambachiwadi`** | **`12.9034 Ha` raw overlap**, `0.00 m` clean shared line | `7.0298 Ha` overlap (`FAIL`) | **Pre-existing RAW source conflict:** Both village BhuNaksha sheets overlap spatially (`Sayambachiwadi` overlaps `6` neighbors!). Cannot be fixed by snapping alone—requires 7/12 village-ownership audit. |
| **`Karhati <-> Jalgaon_Supe`** | **`15.8225 Ha` raw overlap** | `0.00 Ha` (V4 clipped away downstream area!) | **Hidden V5 clipping casualty:** Raw BhuNaksha overlapped by `15.82 Ha`; V4 `resolve_locked_overlaps` destructively deleted land (`Karhati` had `314` overlaps). |
| **`Sayambachiwadi <-> Lonibhapkar / Bhilarwadi`** | **`15.5557 Ha`** / **`13.9020 Ha`** raw overlaps | Clipped during BFS | Systemic raw sheet offset around `Sayambachiwadi` (`6` of all `9` raw overlaps involve `Sayambachiwadi`!). |
| **`Late <-> Malwadi_Late`** | **`0.0000 Ha` raw overlap**, `2,711.87 m` exact shared border | `0.5090 Ha` overlap + **`-7.249%` area loss** | **Pure V4/V5 Alignment Artifact:** Raw SQLite border was clean (`0.0 Ha` overlap); sequential BFS misalignment + overlap clipping broke the seam! |
| **`Karanje <-> Waghalwadi`** | **`130.03 m` raw SQLite gap** (`0.00 Ha` overlap) | **`12.102 m` mismatch** (`FAIL`) | **Missing Corridor + BFS Drift:** Raw SQLite Gats are separated by a `~130 m` unnumbered Nira canal/river belt; V5 partial alignment left a `12.102 m` border gap. |

---

## 3. Seam Extraction & Segment Classification (`village_seams` + `village_seam_segments`)

1. **Candidate Adjacency (`ST_DWithin <= 150.0 m` on Village Union Polygons):** Captures all touching borders (`262` pairs within `10 m`) AND genuine wide canal/river gaps (`Karanje <-> Waghalwadi` at `130.03 m`).
2. **Segment Classification (`village_seam_segments`):**
   - `SHARED_EDGE`: Exact/tight shared boundary (`<= 0.5 m` tolerance) + total length (e.g. `Late <-> Malwadi_Late` `2,711.87 m`).
   - `BORDER_OVERLAP`: Exact `2D` overlap polygon between `village_a` and `village_b` (`area_ha`, intersecting Gat IDs on both sides!).
   - `BORDER_GAP`: Uncovered gap corridor (`0.5 m` to `25 m`, plus wide missing-corridor flag `25–150 m`).
   - `ENDPOINT_MISMATCH` / `DISCONNECTED_SEGMENT` / `DUPLICATE_SEGMENT`: Hausdorff / endpoint separation metrics along non-overlapping facing border arcs.
3. **V5 Reference Overlay Comparison:** Read-only ingestion of V5 `Baramati_V5_Seam_Validation_Report.csv` (`477` pairs) into review comparison reports (never mutating V5 CSVs) so reviewers see *Raw BhuNaksha vs. V5 Seam Audit* side-by-side.
