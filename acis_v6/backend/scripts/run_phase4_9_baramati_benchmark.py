"""Phase 4.9 Complete 117-Village Baramati Benchmark, PostGIS Persistence & QA Acceptance Runner.

Executes strictly non-destructive NO-MOVE Phase 4 analytics across all 117 Baramati
villages (51,922 RAW_BHUNAKSHA parcels + 9 traceable ingestion rejections):
  1. Preflight verification (Alembic revision, DB counts/size, SQLite SHA-256).
  2. Transaction-isolated persistence per village (117 commits) + taluka seam persistence.
  3. Full 117-village + seam determinism & idempotency re-verification (0 duplicates).
  4. Priority 10-village 10-layer GIS review bundle exports & round-trip read-back checks.
  5. Post-execution DB integrity, FK, GIST spatial query, and SQLite checksum verification.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import ctypes.wintypes as wt
from datetime import datetime, timezone
import gc
import json
from pathlib import Path
import sys
import time
import tracemalloc

from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import ACIS_V6_ROOT, get_settings
from app.core.logging import configure_logging
from app.database.session import get_engine, session_scope
from app.gis.adjacency import build_village_adjacency
from app.gis.exporters import export_village_review_bundle, validate_exported_outputs
from app.gis.geometry_quality import evaluate_village_geometry_quality
from app.gis.persistence import persist_taluka_seams, persist_village_phase4_bundle
from app.gis.planar_graph import build_village_planar_graph
from app.gis.raw_geometry import load_village_raw_parcels
from app.gis.sliver_detector import detect_village_slivers
from app.gis.topology_issues import detect_village_topology_issues
from app.gis.village_seams import (
    analyze_taluka_seams,
    build_village_border_bundle,
    load_v5_seam_baselines,
    load_v5_village_audits,
)
from app.ingestion.base import compute_file_sha256

PRIORITY_EXPORT_VILLAGES: tuple[str, ...] = (
    "Pinglewasti",
    "Malegaon_Khurd",
    "Karhati",
    "Jalgaon_KP",
    "Sayambachiwadi",
    "Late",
    "Malwadi_Late",
    "Karanje",
    "Waghalwadi",
    "Naroli",
)


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


_K32 = ctypes.WinDLL("kernel32", use_last_error=True)
_K32.GetCurrentProcess.restype = wt.HANDLE
_K32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS), wt.DWORD]
_K32.K32GetProcessMemoryInfo.restype = wt.BOOL


def _memory_mb() -> tuple[float, float]:
    """Return (current_rss_mb, peak_rss_mb) using Win32 K32GetProcessMemoryInfo."""
    mem = _PROCESS_MEMORY_COUNTERS()
    mem.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
    if _K32.K32GetProcessMemoryInfo(_K32.GetCurrentProcess(), ctypes.byref(mem), mem.cb):
        return (
            round(mem.WorkingSetSize / (1024 * 1024), 2),
            round(mem.PeakWorkingSetSize / (1024 * 1024), 2),
        )
    return 0.0, 0.0


def _snapshot_db_metrics() -> dict:
    """Capture non-destructive DB table counts, Alembic revision, and storage footprint."""
    eng = get_engine()
    tables = (
        "villages",
        "parcels",
        "parcel_geometry_versions",
        "parcel_owners",
        "ingestion_batches",
        "ingestion_rejections",
        "ground_control_points",
        "processing_jobs",
        "audit_logs",
        "planar_graph_runs",
        "planar_vertices",
        "planar_edges",
        "parcel_face_relationships",
        "parcel_adjacencies",
        "geometry_quality_issues",
        "topology_issues",
        "village_seams",
        "village_seam_segments",
    )
    with eng.connect() as conn:
        alembic_rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        db_bytes = int(conn.execute(text("SELECT pg_database_size('acis_v6')")).scalar_one())
        db_pretty = str(conn.execute(text("SELECT pg_size_pretty(pg_database_size('acis_v6'))")).scalar_one())
        counts = {t: int(conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()) for t in tables}
        raw_cnt = int(
            conn.execute(
                text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'RAW_BHUNAKSHA'")
            ).scalar_one()
        )
        approved_cnt = int(
            conn.execute(
                text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'HUMAN_APPROVED'")
            ).scalar_one()
        )
        rel_sizes = conn.execute(
            text(
                "SELECT relname, pg_total_relation_size(C.oid) AS total_bytes "
                "FROM pg_class C LEFT JOIN pg_namespace N ON (N.oid = C.relnamespace) "
                "WHERE nspname = 'public' AND relkind = 'r' ORDER BY total_bytes DESC"
            )
        ).all()
        gist_indexes = conn.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' "
                "AND indexdef ILIKE '%USING gist%' ORDER BY indexname"
            )
        ).scalars().all()
    return {
        "alembic_revision": alembic_rev,
        "database_bytes": db_bytes,
        "database_pretty": db_pretty,
        "counts": counts,
        "raw_bhunaksha_versions": raw_cnt,
        "human_approved_versions": approved_cnt,
        "gist_index_count": len(gist_indexes),
        "gist_indexes": list(gist_indexes),
        "table_sizes_bytes": {str(r[0]): int(r[1]) for r in rel_sizes},
    }


def _check_post_db_integrity() -> dict:
    """Verify FK invariants, zero duplicate vertices/edges per run, and GIST spatial index execution."""
    eng = get_engine()
    with eng.connect() as conn:
        orphan_checks = {
            "planar_vertices_missing_run": int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM planar_vertices pv "
                        "LEFT JOIN planar_graph_runs r ON pv.graph_run_id = r.run_id "
                        "WHERE pv.graph_run_id IS NOT NULL AND r.run_id IS NULL"
                    )
                ).scalar_one()
            ),
            "planar_edges_missing_vertex": int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM planar_edges pe "
                        "LEFT JOIN planar_vertices v1 ON pe.start_vertex_id = v1.vertex_id "
                        "LEFT JOIN planar_vertices v2 ON pe.end_vertex_id = v2.vertex_id "
                        "WHERE v1.vertex_id IS NULL OR v2.vertex_id IS NULL"
                    )
                ).scalar_one()
            ),
            "faces_missing_geom_version": int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM parcel_face_relationships pfr "
                        "LEFT JOIN parcel_geometry_versions pgv ON pfr.geom_version_id = pgv.geom_version_id "
                        "WHERE pfr.geom_version_id IS NOT NULL AND pgv.geom_version_id IS NULL"
                    )
                ).scalar_one()
            ),
            "adjacencies_invalid_order": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM parcel_adjacencies WHERE parcel_a_id >= parcel_b_id")
                ).scalar_one()
            ),
            "duplicate_vertex_keys_in_run": int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM ("
                        "  SELECT graph_run_id, coord_key FROM planar_vertices "
                        "  GROUP BY graph_run_id, coord_key HAVING COUNT(*) > 1"
                        ") t"
                    )
                ).scalar_one()
            ),
            "duplicate_edge_hashes_in_run": int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM ("
                        "  SELECT graph_run_id, edge_hash FROM planar_edges "
                        "  GROUP BY graph_run_id, edge_hash HAVING COUNT(*) > 1"
                        ") t"
                    )
                ).scalar_one()
            ),
            "non_zero_snap_runs": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM planar_graph_runs WHERE snap_tolerance_m <> 0")
                ).scalar_one()
            ),
            "failed_graph_runs": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM planar_graph_runs WHERE status <> 'SUCCEEDED'")
                ).scalar_one()
            ),
            "duplicate_village_runs": int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM ("
                        "  SELECT village_id FROM planar_graph_runs WHERE run_scope = 'VILLAGE' "
                        "  GROUP BY village_id HAVING COUNT(*) > 1"
                        ") t"
                    )
                ).scalar_one()
            ),
        }

        # Live spatial intersection query over Malegaon_Khurd using PostGIS GIST geometry
        t_sp0 = time.perf_counter()
        spatial_hits = int(
            conn.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM planar_edges pe
                    JOIN villages v ON pe.village_id = v.village_id
                    WHERE v.village_name_en = 'Malegaon_Khurd'
                      AND pe.geom_utm && ST_MakeEnvelope(440000, 2000000, 455000, 2020000, 32643)
                    """
                )
            ).scalar_one()
        )
        t_sp1 = time.perf_counter()

    return {
        "orphan_and_invariant_checks": orphan_checks,
        "all_invariants_zero": all(v == 0 for v in orphan_checks.values()),
        "malegaon_khurd_spatial_bbox_edges": spatial_hits,
        "spatial_query_ms": round((t_sp1 - t_sp0) * 1000.0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="ACIS V6 Phase 4.9 Baramati 117-village benchmark & persistence")
    parser.add_argument("--skip-idempotency-pass", action="store_true", help="Skip full 117-village rerun idempotency pass")
    parser.add_argument("--skip-exports", action="store_true", help="Skip 10-village GIS export validation")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging("WARNING", extra_secrets=(settings.postgres_password.get_secret_value(),))
    sqlite_path = settings.resolved_legacy_sqlite_path()
    sqlite_sha_before = compute_file_sha256(sqlite_path).upper()

    pre_db = _snapshot_db_metrics()
    if pre_db["alembic_revision"] != "0002_phase4_planar_topology":
        print(f"ABORT: Expected Alembic revision 0002_phase4_planar_topology, got {pre_db['alembic_revision']}")
        return 2
    if pre_db["counts"]["villages"] != 117 or pre_db["raw_bhunaksha_versions"] != 51922:
        print(f"ABORT: Unexpected baseline counts: {pre_db['counts']}")
        return 3
    if pre_db["human_approved_versions"] != 0:
        print(f"ABORT: Unexpected HUMAN_APPROVED count: {pre_db['human_approved_versions']}")
        return 4

    with get_engine().connect() as conn:
        villages = [
            (int(r[0]), str(r[1]), str(r[2]))
            for r in conn.execute(
                text("SELECT village_id, village_code, village_name_en FROM villages ORDER BY village_code")
            ).all()
        ]

    v5_seams = load_v5_seam_baselines(
        REPO_ROOT / "Baramati_V5_Aligned_2026-12-10" / "V5_Reports" / "Baramati_V5_Seam_Validation_Report.csv"
    )
    v5_audits = load_v5_village_audits(
        REPO_ROOT / "Baramati_V5_Aligned_2026-12-10" / "V5_Reports" / "Baramati_V5_Village_Accuracy_Audit.csv",
        REPO_ROOT / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "outputs" / "Baramati_117_AI_Alignment_Audit.csv",
    )

    tracemalloc.start()
    t_all_start = time.perf_counter()

    village_rows: list[dict] = []
    border_bundles = []
    pass1_run_map: dict[str, tuple[str, str]] = {}
    failed_villages: list[dict] = []
    quality_cat_totals: dict[str, int] = {}
    quality_sev_totals: dict[str, int] = {}
    reused_initial_count = 0
    total_reused_rerun = 0

    for idx, (vid, vcode, vname) in enumerate(villages, start=1):
        tv0 = time.perf_counter()
        try:
            with session_scope() as session:
                t_a = time.perf_counter()
                ds = load_village_raw_parcels(session, village_id=vid)
                t_load = time.perf_counter() - t_a

                t_a = time.perf_counter()
                q = evaluate_village_geometry_quality(ds)
                t_qual = time.perf_counter() - t_a

                t_a = time.perf_counter()
                g = build_village_planar_graph(ds)
                t_graph = time.perf_counter() - t_a

                t_a = time.perf_counter()
                adj = build_village_adjacency(g)
                t_adj = time.perf_counter() - t_a

                t_a = time.perf_counter()
                top = detect_village_topology_issues(ds, g, adj)
                t_top = time.perf_counter() - t_a

                t_a = time.perf_counter()
                slv = detect_village_slivers(ds, adjacency=adj, topology_report=top)
                t_slv = time.perf_counter() - t_a

                compute_sec = t_load + t_qual + t_graph + t_adj + t_top + t_slv
                t_a = time.perf_counter()
                p_res = persist_village_phase4_bundle(
                    session,
                    ds,
                    quality=q,
                    graph=g,
                    adjacency=adj,
                    topology=top,
                    sliver=slv,
                    runtime_sec=round(compute_sec, 3),
                )
                t_per = time.perf_counter() - t_a

                t_a = time.perf_counter()
                b_bundle = build_village_border_bundle(
                    ds,
                    g,
                    adj,
                    gcp_count=0,
                    has_visual_benchmark=(vname == "Malegaon_Khurd"),
                    reference_source=(
                        "USER_MANUAL_KMZ_BENCHMARK" if vname == "Malegaon_Khurd" else "NO_INDEPENDENT_GCP"
                    ),
                )
                t_brd = time.perf_counter() - t_a

            if p_res.reused_existing:
                reused_initial_count += 1
            pass1_run_map[vcode] = (str(p_res.run_id), p_res.run_hash)
            border_bundles.append(b_bundle)

            rss_mb, peak_rss_mb = _memory_mb()
            _, tm_peak_bytes = tracemalloc.get_traced_memory()
            total_sec = time.perf_counter() - tv0
            v5_ref = v5_audits.get(vname)

            # Extract categorized sliver counts
            slv_counts = {
                "DEGENERATE_SHARD_CANDIDATE": 0,
                "ELONGATED_STRIP_OR_SLIVER": 0,
                "LEGITIMATE_SMALL_PARCEL": 0,
                "CORRIDOR_INFRASTRUCTURE": 0,
                "NORMAL_PARCEL": 0,
            }
            for sp in slv.parcel_profiles:
                slv_counts[sp.sliver_class] = slv_counts.get(sp.sliver_class, 0) + 1
            for cat, cnt in q.issues_by_category.items():
                quality_cat_totals[cat] = quality_cat_totals.get(cat, 0) + int(cnt)
            for sev, cnt in q.issues_by_severity.items():
                quality_sev_totals[sev] = quality_sev_totals.get(sev, 0) + int(cnt)

            junction_cnt = sum(1 for v in g.vertices if v.is_junction)
            high_deg_cnt = sum(1 for v in g.vertices if v.is_high_degree_suspect)

            village_rows.append(
                {
                    "index": idx,
                    "village_id": vid,
                    "village_code": vcode,
                    "village_name_en": vname,
                    "resolved_metric_epsg": ds.resolved_metric_epsg,
                    "parcel_count": len(ds.parcels),
                    "rejected_count": len(ds.rejected_records),
                    "total_raw_area_ha": round(sum(p.measured_area_sqm for p in ds.parcels) / 10000.0, 4),
                    "clean_parcel_count": q.clean_parcel_count,
                    "quality_issue_count": q.issue_count,
                    "vertex_count": g.vertex_count,
                    "junction_count": junction_cnt,
                    "high_degree_vertex_count": high_deg_cnt,
                    "crossing_nodes_count": g.crossing_nodes_count,
                    "edge_count": g.edge_count,
                    "shared_edge_count": g.shared_edge_count,
                    "perimeter_edge_count": g.perimeter_edge_count,
                    "dangling_edge_count": g.dangling_edge_count,
                    "component_count": g.component_count,
                    "face_count": g.face_count,
                    "overlap_face_count": g.overlap_face_count,
                    "enclosed_gap_face_count": g.gap_face_count,
                    "max_input_vertex_shift_m": g.max_input_vertex_shift_m,
                    "adjacency_pair_count": adj.adjacency_pair_count,
                    "shared_edge_adj_pairs": adj.shared_edge_pair_count,
                    "vertex_touch_pairs": adj.vertex_touch_pair_count,
                    "overlap_adj_pairs": adj.overlap_pair_count,
                    "near_miss_non_adjacent_pairs": adj.near_miss_pair_count,
                    "isolated_parcel_count": adj.isolated_parcel_count,
                    "gap_count": top.gap_count,
                    "micro_gap_count": top.micro_gap_count,
                    "gap_sliver_count": top.gap_sliver_count,
                    "large_uncovered_gap_count": top.large_uncovered_gap_count,
                    "total_gap_area_sqm": top.total_gap_area_sqm,
                    "overlap_pair_count": top.overlap_count,
                    "micro_overlap_count": top.micro_overlap_count,
                    "parcel_overlap_count": top.parcel_overlap_count,
                    "duplicate_coverage_count": top.duplicate_coverage_count,
                    "total_overlap_area_sqm": top.total_pairwise_overlap_area_sqm,
                    "planar_overlap_footprint_sqm": top.planar_overlap_footprint_sqm,
                    "component_separation_count": len(top.component_separations),
                    "shard_count": slv_counts["DEGENERATE_SHARD_CANDIDATE"],
                    "sliver_strip_count": slv_counts["ELONGATED_STRIP_OR_SLIVER"],
                    "legitimate_small_parcel_count": slv_counts["LEGITIMATE_SMALL_PARCEL"],
                    "v5_area_change_pct": v5_ref.area_change_pct if v5_ref else None,
                    "v5_seam_trimmed_ha": v5_ref.seam_trimmed_ha if v5_ref else None,
                    "v5_validation_status": v5_ref.validation_status if v5_ref else None,
                    "load_sec": round(t_load, 4),
                    "quality_sec": round(t_qual, 4),
                    "graph_sec": round(t_graph, 4),
                    "adjacency_sec": round(t_adj, 4),
                    "topology_sec": round(t_top, 4),
                    "sliver_sec": round(t_slv, 4),
                    "persist_sec": round(t_per, 4),
                    "border_sec": round(t_brd, 4),
                    "total_sec": round(total_sec, 4),
                    "rss_mb": rss_mb,
                    "peak_rss_mb": peak_rss_mb,
                    "tracemalloc_peak_mb": round(tm_peak_bytes / (1024 * 1024), 2),
                    "run_id": str(p_res.run_id),
                    "run_hash": p_res.run_hash,
                    "reused_existing_pass1": p_res.reused_existing,
                    "status": "SUCCEEDED",
                }
            )
        except Exception as exc:
            failed_villages.append({"village_id": vid, "village_code": vcode, "village_name_en": vname, "error": repr(exc)})
            print(f"[FAILED] {idx}/117 {vname} ({vcode}): {exc}")

        if idx % 20 == 0 or idx == len(villages):
            gc.collect()
            print(f"[Pass 1] {idx}/{len(villages)} completed ({vname}), elapsed={time.perf_counter()-t_all_start:.1f}s, peak_rss={_memory_mb()[1]} MB")

    # Stage 3: Taluka seam analysis & persistence
    t_seam0 = time.perf_counter()
    seam_report = analyze_taluka_seams(border_bundles, v5_seams=v5_seams, v5_audits=v5_audits)
    t_seam_analyze = time.perf_counter() - t_seam0

    t_spersist0 = time.perf_counter()
    with session_scope() as session:
        seam_persist_res = persist_taluka_seams(session, seam_report)
    t_seam_persist = time.perf_counter() - t_spersist0

    post_pass1_db = _snapshot_db_metrics()

    # Stage 4: Full 117-village + seam idempotency verification
    idempotency_mismatches: list[str] = []
    t_idem0 = time.perf_counter()
    if not args.skip_idempotency_pass:
        for idx, (vid, vcode, vname) in enumerate(villages, start=1):
            with session_scope() as session:
                ds = load_village_raw_parcels(session, village_id=vid)
                q = evaluate_village_geometry_quality(ds)
                g = build_village_planar_graph(ds)
                adj = build_village_adjacency(g)
                top = detect_village_topology_issues(ds, g, adj)
                slv = detect_village_slivers(ds, adjacency=adj, topology_report=top)
                r2 = persist_village_phase4_bundle(
                    session, ds, quality=q, graph=g, adjacency=adj, topology=top, sliver=slv
                )
            if not r2.reused_existing:
                idempotency_mismatches.append(f"{vname}: reused_existing=False")
            expected = pass1_run_map.get(vcode)
            if expected and (str(r2.run_id), r2.run_hash) != expected:
                idempotency_mismatches.append(f"{vname}: run mismatch {(str(r2.run_id), r2.run_hash)} != {expected}")
            if idx % 30 == 0 or idx == len(villages):
                gc.collect()
                print(f"[Idempotency Pass 2] {idx}/{len(villages)} verified")

        with session_scope() as session:
            seam_r2 = persist_taluka_seams(session, seam_report)
        if not seam_r2.reused_existing or seam_r2.run_id != seam_persist_res.run_id:
            idempotency_mismatches.append("TALUKA_SEAMS: reused_existing mismatch")
        total_reused_rerun = len(villages) - len(idempotency_mismatches)
    t_idem_sec = time.perf_counter() - t_idem0

    # Stage 5: Priority 10-village 10-layer GIS export & read-back validation
    export_results: list[dict] = []
    seams_by_village: dict[str, list] = {}
    for sm in seam_report.seams:
        seams_by_village.setdefault(sm.village_a_name, []).append(sm)
        seams_by_village.setdefault(sm.village_b_name, []).append(sm)

    t_exp0 = time.perf_counter()
    if not args.skip_exports:
        for vname in PRIORITY_EXPORT_VILLAGES:
            with session_scope() as session:
                ds = load_village_raw_parcels(session, village_name_en=vname)
            q = evaluate_village_geometry_quality(ds)
            g = build_village_planar_graph(ds)
            adj = build_village_adjacency(g)
            top = detect_village_topology_issues(ds, g, adj)
            slv = detect_village_slivers(ds, adjacency=adj, topology_report=top)
            man = export_village_review_bundle(
                ds,
                quality=q,
                graph=g,
                adjacency=adj,
                topology=top,
                sliver=slv,
                seams=seams_by_village.get(vname, ()),
            )
            val = validate_exported_outputs(man)
            export_results.append(
                {
                    "village_name_en": vname,
                    "village_code": ds.village_code,
                    "passed": val.passed,
                    "total_checks": val.total_checks,
                    "failed_checks": val.failed_checks,
                    "errors": list(val.errors),
                    "layer_counts": man.expected_counts,
                    "gpkg_path": str(man.gpkg_path.relative_to(REPO_ROOT)),
                    "kmz_path": str(man.kmz_path.relative_to(REPO_ROOT)),
                    "json_summary_path": str(man.json_summary_path.relative_to(REPO_ROOT)),
                    "csv_summary_path": str(man.csv_summary_path.relative_to(REPO_ROOT)),
                }
            )
            print(f"[Export] {vname}: passed={val.passed}, checks={val.total_checks}, failed={val.failed_checks}")
    t_exp_sec = time.perf_counter() - t_exp0

    # Stage 6: Post-execution DB integrity & source hash checks
    post_db = _snapshot_db_metrics()
    integrity = _check_post_db_integrity()
    sqlite_sha_after = compute_file_sha256(sqlite_path).upper()
    total_wall_sec = time.perf_counter() - t_all_start
    rss_end, peak_rss_end = _memory_mb()
    _, tm_peak_end = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    report_dir = ACIS_V6_ROOT / "data" / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)

    # Write per-village CSV
    villages_csv = report_dir / "phase4_9_baramati_117_villages.csv"
    if village_rows:
        with villages_csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(village_rows[0].keys()))
            writer.writeheader()
            writer.writerows(village_rows)

    # Write taluka seam CSV
    seams_csv = report_dir / "phase4_9_baramati_seams.csv"
    with seams_csv.open("w", encoding="utf-8-sig", newline="") as f:
        s_fields = [
            "village_a_name",
            "village_b_name",
            "village_a_code",
            "village_b_code",
            "shared_len_m",
            "tight_shared_len_m",
            "overlap_sqm",
            "overlap_ha",
            "min_separation_m",
            "endpoint_mismatch_m",
            "disconnected_segment_count",
            "duplicate_segment_count",
            "geometric_consistency_status",
            "positional_accuracy_status",
            "has_ground_control_reference",
            "v5_comparison_diagnosis",
            "seam_hash",
        ]
        writer = csv.DictWriter(f, fieldnames=s_fields)
        writer.writeheader()
        for sm in seam_report.seams:
            writer.writerow({k: getattr(sm, k) for k in s_fields})

    agg = {
        "villages_succeeded": len(village_rows),
        "villages_failed": len(failed_villages),
        "total_parcels": sum(r["parcel_count"] for r in village_rows),
        "total_rejections": sum(r["rejected_count"] for r in village_rows),
        "total_raw_area_ha": round(sum(r["total_raw_area_ha"] for r in village_rows), 4),
        "total_clean_parcels": sum(r["clean_parcel_count"] for r in village_rows),
        "total_quality_issues": sum(r["quality_issue_count"] for r in village_rows),
        "quality_issues_by_category": quality_cat_totals,
        "quality_issues_by_severity": quality_sev_totals,
        "total_vertices": sum(r["vertex_count"] for r in village_rows),
        "total_junctions": sum(r["junction_count"] for r in village_rows),
        "total_high_degree_vertices": sum(r["high_degree_vertex_count"] for r in village_rows),
        "total_crossing_nodes": sum(r["crossing_nodes_count"] for r in village_rows),
        "total_edges": sum(r["edge_count"] for r in village_rows),
        "total_shared_edges": sum(r["shared_edge_count"] for r in village_rows),
        "total_perimeter_edges": sum(r["perimeter_edge_count"] for r in village_rows),
        "total_dangling_edges": sum(r["dangling_edge_count"] for r in village_rows),
        "total_components": sum(r["component_count"] for r in village_rows),
        "total_faces": sum(r["face_count"] for r in village_rows),
        "total_overlap_faces": sum(r["overlap_face_count"] for r in village_rows),
        "total_enclosed_gap_faces": sum(r["enclosed_gap_face_count"] for r in village_rows),
        "max_input_vertex_shift_m": max((r["max_input_vertex_shift_m"] for r in village_rows), default=0.0),
        "total_adjacency_pairs": sum(r["adjacency_pair_count"] for r in village_rows),
        "total_vertex_touch_pairs": sum(r["vertex_touch_pairs"] for r in village_rows),
        "total_near_miss_pairs": sum(r["near_miss_non_adjacent_pairs"] for r in village_rows),
        "total_isolated_parcels": sum(r["isolated_parcel_count"] for r in village_rows),
        "total_internal_gaps": sum(r["gap_count"] for r in village_rows),
        "total_micro_gaps": sum(r["micro_gap_count"] for r in village_rows),
        "total_gap_slivers": sum(r["gap_sliver_count"] for r in village_rows),
        "total_large_uncovered_gaps": sum(r["large_uncovered_gap_count"] for r in village_rows),
        "total_internal_gap_area_sqm": round(sum(r["total_gap_area_sqm"] for r in village_rows), 4),
        "total_internal_overlap_pairs": sum(r["overlap_pair_count"] for r in village_rows),
        "total_micro_overlaps": sum(r["micro_overlap_count"] for r in village_rows),
        "total_parcel_overlaps": sum(r["parcel_overlap_count"] for r in village_rows),
        "total_duplicate_coverages": sum(r["duplicate_coverage_count"] for r in village_rows),
        "total_internal_overlap_area_sqm": round(sum(r["total_overlap_area_sqm"] for r in village_rows), 4),
        "total_planar_overlap_footprint_sqm": round(sum(r["planar_overlap_footprint_sqm"] for r in village_rows), 4),
        "total_component_separations": sum(r["component_separation_count"] for r in village_rows),
        "total_shards": sum(r["shard_count"] for r in village_rows),
        "total_sliver_strips": sum(r["sliver_strip_count"] for r in village_rows),
        "total_legitimate_small_parcels": sum(r["legitimate_small_parcel_count"] for r in village_rows),
    }

    timing = {
        "pass1_compute_and_persist_sec": round(sum(r["total_sec"] for r in village_rows), 3),
        "pass1_sum_load_sec": round(sum(r["load_sec"] for r in village_rows), 3),
        "pass1_sum_quality_sec": round(sum(r["quality_sec"] for r in village_rows), 3),
        "pass1_sum_graph_sec": round(sum(r["graph_sec"] for r in village_rows), 3),
        "pass1_sum_adjacency_sec": round(sum(r["adjacency_sec"] for r in village_rows), 3),
        "pass1_sum_topology_sec": round(sum(r["topology_sec"] for r in village_rows), 3),
        "pass1_sum_sliver_sec": round(sum(r["sliver_sec"] for r in village_rows), 3),
        "pass1_sum_persist_sec": round(sum(r["persist_sec"] for r in village_rows), 3),
        "seam_analyze_sec": round(t_seam_analyze, 3),
        "seam_persist_sec": round(t_seam_persist, 3),
        "idempotency_verify_sec": round(t_idem_sec, 3),
        "priority_exports_sec": round(t_exp_sec, 3),
        "total_wall_sec": round(total_wall_sec, 3),
        "peak_rss_mb": peak_rss_end,
        "end_rss_mb": rss_end,
        "tracemalloc_peak_mb": round(tm_peak_end / (1024 * 1024), 2),
    }

    summary_json = report_dir / "phase4_9_baramati_117_benchmark.json"
    summary_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sqlite_sha256_before": sqlite_sha_before,
        "sqlite_sha256_after": sqlite_sha_after,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "pre_db": pre_db,
        "post_pass1_db": post_pass1_db,
        "post_db": post_db,
        "db_growth_bytes": post_db["database_bytes"] - pre_db["database_bytes"],
        "db_counts_unchanged_after_idempotency": post_db["counts"] == post_pass1_db["counts"],
        "aggregates": agg,
        "seam_summary": {
            "candidate_pair_count": seam_report.candidate_pair_count,
            "clean_shared_seam_count": seam_report.clean_shared_seam_count,
            "overlap_conflict_seam_count": seam_report.overlap_conflict_seam_count,
            "border_gap_seam_count": seam_report.border_gap_seam_count,
            "wide_corridor_seam_count": seam_report.wide_corridor_seam_count,
            "mismatched_seam_count": seam_report.mismatched_seam_count,
            "unverified_no_gcp_seam_count": seam_report.unverified_no_gcp_seam_count,
            "visual_ref_only_seam_count": seam_report.visual_ref_only_seam_count,
            "gcp_verified_seam_count": seam_report.gcp_verified_seam_count,
            "total_raw_overlap_ha": seam_report.total_raw_overlap_ha,
            "total_shared_len_m": seam_report.total_shared_len_m,
            "v5_matched_pair_count": seam_report.v5_matched_pair_count,
            "v5_failed_pair_count": seam_report.v5_failed_pair_count,
            "raw_source_conflict_count": seam_report.raw_source_conflict_count,
            "v5_clipping_masked_count": seam_report.v5_clipping_masked_count,
            "pure_v5_alignment_artifact_count": seam_report.pure_v5_alignment_artifact_count,
            "missing_corridor_or_drift_count": seam_report.missing_corridor_or_drift_count,
            "seam_segments_persisted": seam_persist_res.segments_written,
            "seams_upserted": seam_persist_res.seams_upserted,
            "taluka_seam_run_id": str(seam_persist_res.run_id),
            "taluka_seam_hash": seam_persist_res.run_hash,
        },
        "idempotency": {
            "pass1_reused_existing": reused_initial_count,
            "pass2_reused_verified": total_reused_rerun,
            "mismatches": idempotency_mismatches,
        },
        "timing_and_memory": timing,
        "integrity_checks": integrity,
        "failed_villages": failed_villages,
        "export_validations": export_results,
        "slowest_10_villages": sorted(
            [
                {
                    "village_name_en": r["village_name_en"],
                    "village_code": r["village_code"],
                    "parcels": r["parcel_count"],
                    "vertices": r["vertex_count"],
                    "edges": r["edge_count"],
                    "total_sec": r["total_sec"],
                    "graph_sec": r["graph_sec"],
                    "persist_sec": r["persist_sec"],
                }
                for r in village_rows
            ],
            key=lambda x: -x["total_sec"],
        )[:10],
        "largest_10_villages_by_parcels": sorted(
            [
                {
                    "village_name_en": r["village_name_en"],
                    "village_code": r["village_code"],
                    "parcels": r["parcel_count"],
                    "vertices": r["vertex_count"],
                    "edges": r["edge_count"],
                    "total_sec": r["total_sec"],
                }
                for r in village_rows
            ],
            key=lambda x: -x["parcels"],
        )[:10],
    }
    summary_json.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== PHASE 4.9 BENCHMARK COMPLETE ===")
    print("AGGREGATES:", json.dumps(agg))
    print("TIMING:", json.dumps(timing))
    print("DB_GROWTH_BYTES:", post_db["database_bytes"] - pre_db["database_bytes"], "POST_PRETTY:", post_db["database_pretty"])
    print("POST_COUNTS:", json.dumps(post_db["counts"]))
    print("INTEGRITY:", json.dumps(integrity))
    print("IDEMPOTENCY_MISMATCHES:", idempotency_mismatches)
    print("FAILED_VILLAGES:", failed_villages)
    print("EXPORTS_PASSED:", sum(1 for e in export_results if e["passed"]), "/", len(export_results))

    if failed_villages or idempotency_mismatches or not integrity["all_invariants_zero"]:
        return 5
    if any(not e["passed"] for e in export_results):
        return 6
    if not summary_payload["sqlite_unchanged"]:
        return 7
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
