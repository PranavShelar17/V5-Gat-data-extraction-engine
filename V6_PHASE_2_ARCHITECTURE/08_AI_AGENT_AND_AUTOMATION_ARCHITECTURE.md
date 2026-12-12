# 08 — AI Agent & LLM Orchestration Architecture (Layer 8)

## 1. Core Safety Principle

> **Strict Separation of Reasoning and Geometry Math:**  
> The LLM orchestrator and specialist agents **coordinate workflows, diagnose data quality, select validated GIS tools, classify anomalies, and generate human-readable audit explanations**. They **must NEVER** output raw polygon coordinates, modify cadastral vertices directly, or promote unverified geometries without passing deterministic validation gates and human approval.

---

## 2. Orchestration Framework Evaluation

- **Recommended Choice:** **LangGraph** (stateful directed acyclic/cyclic workflow graph persisted in PostgreSQL) backed by deterministic Python/Celery tool wrappers.
- **Why LangGraph over Free-Form Agents:** Supports strict state machines, deterministic tool schemas (Pydantic), automatic checkpointing/resumption on multi-hour taluka batches, explicit `interrupt_before` human-in-the-loop approval nodes, and full audit logging of every prompt and tool call.
- **PII Guardrail:** `parcel_owners` (`holder_name`, `khata_no`) are **never** passed into LLM context windows; agents operate solely on anonymized `parcel_id`, `gat_no`, `village_code`, geometry metrics, and aggregate counts.

---

## 3. Specialist Agent Specifications

| Agent | Purpose | Inputs | Outputs | Permitted Tools | Decision Limits & Escalation |
|---|---|---|---|---|---|
| **1. Data Audit Agent** | Inspects incoming SQLite/KML/WMS data; flags 0-byte DBs, missing CRS, `1,785` null `recorded_area_ha`, duplicate claims | Upload job metadata, SQLite/PostGIS summary stats | Structured Data Audit Report + ingestion block/pass verdict | `inspect_schema`, `check_crs`, `detect_border_duplicates` | Read-only; blocks ingestion if schema/CRS invalid |
| **2. Data Ingestion Agent** | Dispatches deterministic import & normalization jobs | Verified source path, target `village_id` | `RAW_BHUNAKSHA` + `PLANAR_RAW` version IDs | `run_ingestion_job`, `run_wms_thinning_recovery` | Cannot overwrite existing `RAW_BHUNAKSHA` rows |
| **3. GCP Assessment Agent** | Evaluates GCP count, spatial spread (convex hull coverage), and `fit/val/audit` separation | `ground_control_points` table, village bbox | GCP adequacy score + missing-zone recommendations | `analyze_gcp_distribution`, `match_osm_corridors` | Cannot fabricate GCPs; triggers human pinning request if `< 6` perimeter GCPs |
| **4. Alignment Planning Agent** | Selects transformation family (`Translation`/`Affine`/`Delaunay+Huber`) from GCP & distortion profile | GCP adequacy, raw distortion metrics | `algorithm_config_id` recommendation | `select_alignment_strategy`, `trigger_alignment_worker` | Bound to pre-approved solver parameters & distortion caps |
| **5. GeoAI Agent** | Schedules multi-date edge persistence or U-Net inference & checks confidence drift | Imagery IDs, ROI bounds | `boundary_evidence` job completion + shadow/persistence stats | `run_multidate_evidence`, `check_model_calibration` | Cannot override `HARD` GCPs or mark legal boundaries |
| **6. Topology Agent** | Audits planar graph overlaps, gaps, slivers, and area changes | `CANDIDATE_ALIGNED` version ID | Topology QA report + sliver absorption list | `audit_planar_topology`, `absorb_micro_slivers` | Never invokes destructive clipping; escalates gaps `>= 250 m²` |
| **7. Seam Optimization Agent** | Inspects cross-village overlaps (`7.03 Ha` check) & triggers global `lsqr` seam jobs | Taluka/block adjacency graph | `SEAM_RECONCILED` version ID + residual seam report | `audit_seam_claims`, `run_global_seam_lsqr` | Must pause for `qa_approver` if raw overlap `> 0.10 Ha` |
| **8. Validation Agent** | Computes independent error metrics (`median`, `p95`, `max`) & assigns honest status | Held-out `AUDIT` GCPs, topology report | `VERIFIED` / `VISUALLY_ALIGNED` / `NEEDS_REVIEW` / `UNRESOLVED` | `run_independent_validation` | Cannot assign `VERIFIED` without held-out independent checkpoints |
| **9. Report Generation Agent** | Summarizes village/Gat audits, anomalies, and review priorities in plain language | `validation_results`, `seam_report` | Markdown/PDF executive summaries & export triggers | `generate_audit_report`, `export_kml_gpkg` | Read-only synthesis; cites verified DB metrics only |

---

## 4. Human Approval & Failure Handling Gates

- **Mandatory Human Interrupts (`qa_approver`):**
  1. Any raw seam overlap `> 0.10 Ha` (`Jalgaon_KP <-> Sayambachiwadi` pattern).
  2. Promotion of any village or parcel to `HUMAN_APPROVED` (`approved_geom`).
  3. Any parcel with `|area_change_pct| > 5%`, `p95_error_m > 15 m`, or `UNRESOLVED` topology.
- **Failure Handling:** Exponential backoff for external tile/WMS fetches; automatic rollback to previous `parcel_geometry_versions` tag on worker crash; dead-letter queue for failed villages so batch runs never silently skip defects.
