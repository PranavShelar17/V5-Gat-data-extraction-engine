"""Phase 5.3 Operational CLI: 117-Village Multi-Date Evidence, Canopy Masking & Non-Dilated WMS Recovery."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import cv2
from PIL import Image
import numpy as np
from sqlalchemy import text

from app.alignment.benchmark_loader import ARCHIVE_FILENAME, DEFAULT_ARCHIVE_DIR
from app.alignment.boundary_evidence import (
    BOUNDARY_EVIDENCE_VERSION,
    extract_and_persist_village_boundary_evidence,
)
from app.alignment.imagery_registry import (
    DEFAULT_ESRI_TILES_CACHE_DIR,
    DEFAULT_GOOGLE_TILES_CACHE_DIR,
    scan_xyz_tile_cache,
    verify_reference_category_separation,
)
from app.alignment.wms_recovery import (
    DEFAULT_WMS_CACHE_DIR,
    WMS_RECOVERY_VERSION,
    WmsVillageExtractionBundle,
    extract_nondilated_wms_corridors,
    persist_wms_corridors_and_evidence,
    scan_wms_cache_triples,
)
from app.core.config import ACIS_V6_ROOT, get_settings
from app.core.logging import configure_logging
from app.database.session import get_engine, session_scope
from app.gis.raw_geometry import load_village_raw_parcels
from app.ingestion.base import compute_file_sha256

_WORKER_G_Z18: dict = {}
_WORKER_E_Z18: dict = {}
_WORKER_WMS: dict = {}


def _init_worker(g_z18: dict, e_z18: dict, wms_triples: dict) -> None:
    global _WORKER_G_Z18, _WORKER_E_Z18, _WORKER_WMS
    _WORKER_G_Z18 = g_z18
    _WORKER_E_Z18 = e_z18
    _WORKER_WMS = wms_triples
    cv2.setNumThreads(2)
    settings = get_settings()
    configure_logging("WARNING", extra_secrets=(settings.postgres_password.get_secret_value(),))


def _load_rgba(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"))


def _process_single_village_job(vcode: str) -> tuple[str, int, int, float]:
    t0 = time.perf_counter()
    with session_scope() as session:
        ds = load_village_raw_parcels(session, village_code=vcode)
        ev_stats, lc_primary, g_obs = extract_and_persist_village_boundary_evidence(
            session, ds, _WORKER_G_Z18, _WORKER_E_Z18
        )
        triple = _WORKER_WMS.get(vcode)
        if triple is None:
            wms_bundle = WmsVillageExtractionBundle(
                village_id=ds.village_id,
                village_code=vcode,
                village_name_en=ds.village_name_en,
                wms_available=False,
                source_sha256=None,
                calibration=None,
                features=(),
                status_note="MISSING_CACHED_WMS_PNG_TRIPLE",
            )
        else:
            wms_bundle = extract_nondilated_wms_corridors(
                _load_rgba(triple.def_path),
                _load_rgba(triple.tan_path),
                _load_rgba(triple.plt_path),
                ds,
                triple_sha256=triple.source_sha256,
                google_obs=g_obs,
                landcover=lc_primary,
            )
        wms_summary = persist_wms_corridors_and_evidence(
            session, ds, wms_bundle, imagery_id_hint=g_obs.imagery_id if g_obs else None
        )
        ev_cnt = sum(ev_stats.segments_inserted_by_class.values())
        wms_cnt = wms_summary.polygons_inserted
        return ds.village_name_en, ev_cnt, wms_cnt, round(time.perf_counter() - t0, 2)


def _db_phase5_3_snapshot() -> dict:
    with get_engine().connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        counts = {
            t: int(conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one())
            for t in (
                "villages",
                "parcels",
                "parcel_geometry_versions",
                "ground_control_points",
                "boundary_evidence",
                "imagery_sources",
                "validation_results",
                "ingestion_batches",
                "processing_jobs",
                "audit_logs",
                "planar_graph_runs",
            )
        }
        sqlite_parcels = int(
            conn.execute(text("SELECT COUNT(*) FROM parcels WHERE parcel_kind = 'SQLITE_GAT'")).scalar_one()
        )
        raw_cnt = int(
            conn.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'RAW_BHUNAKSHA'")).scalar_one()
        )
        wms_cnt = int(
            conn.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'WMS_RECOVERED'")).scalar_one()
        )
        app_cnt = int(
            conn.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'HUMAN_APPROVED'")).scalar_one()
        )
        ev_by_cls = {
            str(r["evidence_class"]): int(r["cnt"])
            for r in conn.execute(
                text("SELECT evidence_class, COUNT(*) AS cnt FROM boundary_evidence GROUP BY 1 ORDER BY 1")
            ).mappings().all()
        }
        p_by_kind = {
            str(r["parcel_kind"]): int(r["cnt"])
            for r in conn.execute(
                text("SELECT parcel_kind, COUNT(*) AS cnt FROM parcels GROUP BY 1 ORDER BY 1")
            ).mappings().all()
        }
    return {
        "alembic_revision": rev,
        "counts": counts,
        "sqlite_gat_parcels": sqlite_parcels,
        "raw_bhunaksha": raw_cnt,
        "wms_recovered_versions": wms_cnt,
        "human_approved": app_cnt,
        "boundary_evidence_by_class": ev_by_cls,
        "parcels_by_kind": p_by_kind,
    }


def _build_all_village_reports_from_db(session) -> tuple[list[dict], list[str], list[str], dict[str, int]]:
    villages = session.execute(
        text("SELECT village_id, village_code, village_name_en FROM villages ORDER BY village_id ASC")
    ).mappings().all()

    ev_audits = {
        int(r["entity_id"]): r["metadata_json"]
        for r in session.execute(
            text(
                "SELECT DISTINCT ON (entity_id) entity_id, metadata_json FROM audit_logs "
                "WHERE action = 'PHASE5_MULTIDATE_EVIDENCE_AUDIT' ORDER BY entity_id, audit_id ASC"
            )
        ).mappings().all()
    }
    wms_audits = {
        int(r["entity_id"]): r["metadata_json"]
        for r in session.execute(
            text(
                "SELECT DISTINCT ON (entity_id) entity_id, metadata_json FROM audit_logs "
                "WHERE action = 'PHASE5_WMS_RECOVERY_AUDIT' ORDER BY entity_id, audit_id ASC"
            )
        ).mappings().all()
    }
    ev_counts_db: dict[int, dict[str, int]] = {}
    for r in session.execute(
        text("SELECT village_id, evidence_class, COUNT(*) AS cnt FROM boundary_evidence GROUP BY 1,2")
    ).mappings().all():
        ev_counts_db.setdefault(int(r["village_id"]), {})[str(r["evidence_class"])] = int(r["cnt"])

    wms_counts_db: dict[int, dict[str, int]] = {}
    wms_area_db: dict[int, float] = {}
    for r in session.execute(
        text(
            "SELECT p.village_id, p.parcel_kind, COUNT(*) AS cnt, ROUND((SUM(pgv.area_sqm)/10000.0)::numeric, 4) AS area_ha "
            "FROM parcels p JOIN parcel_geometry_versions pgv ON pgv.parcel_id = p.parcel_id "
            "WHERE pgv.stage = 'WMS_RECOVERED' GROUP BY 1, 2"
        )
    ).mappings().all():
        vid = int(r["village_id"])
        wms_counts_db.setdefault(vid, {})[str(r["parcel_kind"])] = int(r["cnt"])
        wms_area_db[vid] = round(wms_area_db.get(vid, 0.0) + float(r["area_ha"] or 0.0), 4)

    reports: list[dict] = []
    missing_wms: list[str] = []
    missing_esri: list[str] = []
    temporal_counts: dict[str, int] = {}

    for v in villages:
        vid = int(v["village_id"])
        vcode = str(v["village_code"]).strip()
        vname = str(v["village_name_en"]).strip()
        ea = ev_audits.get(vid) or {}
        wa = wms_audits.get(vid) or {}
        t_stat = str(ea.get("temporal_status") or "UNKNOWN")
        temporal_counts[t_stat] = temporal_counts.get(t_stat, 0) + 1
        esri_ok = bool(ea.get("esri_available", False))
        if not esri_ok:
            missing_esri.append(vname)
        wms_ok = bool(wa.get("wms_available", False))
        if not wms_ok:
            missing_wms.append(vname)

        reports.append(
            {
                "village_id": vid,
                "village_code": vcode,
                "village_name_en": vname,
                "temporal_status": t_stat,
                "dates_verified": bool(ea.get("dates_verified", False)),
                "esri_available": esri_ok,
                "esri_overlap_pct": ea.get("esri_overlap_pct", 0.0),
                "canopy_pct": ea.get("canopy_pct"),
                "canopy_cast_shadow_pct": ea.get("canopy_cast_shadow_pct"),
                "ambiguous_pct": ea.get("ambiguous_pct"),
                "disagreement_pct": ea.get("disagreement_pct"),
                "mask_confidence": ea.get("mask_confidence"),
                "evidence_persisted_by_class": ev_counts_db.get(vid, {}),
                "wms_available": wms_ok,
                "wms_calibration_confidence": wa.get("calibration_confidence"),
                "wms_resolution_m_per_px": wa.get("resolution_m_per_px"),
                "wms_polygons_by_parcel_kind": wms_counts_db.get(vid, {}),
                "wms_recovered_area_ha": wms_area_db.get(vid, 0.0),
                "wms_status_note": wa.get("status_note"),
            }
        )

    return reports, missing_wms, missing_esri, temporal_counts


def main() -> int:
    parser = argparse.ArgumentParser(description="ACIS V6 Phase 5.3 Evidence Extraction & Non-Dilated WMS Recovery")
    parser.add_argument("--villages", nargs="*", default=None, help="Optional subset of village names/codes")
    parser.add_argument("--workers", type=int, default=4, help="Parallel CPU workers (<=4 recommended for 32GB RAM)")
    parser.add_argument("--resume", action="store_true", help="Skip villages already committed cleanly in audit_logs")
    parser.add_argument("--write-report-json", action="store_true", help="Write summary JSON report")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging("WARNING", extra_secrets=(settings.postgres_password.get_secret_value(),))

    sqlite_sha_before = compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper()
    mmkh_archive_path = DEFAULT_ARCHIVE_DIR / ARCHIVE_FILENAME
    mmkh_sha_before = compute_file_sha256(mmkh_archive_path).upper()
    pre_snap = _db_phase5_3_snapshot()

    t0 = time.perf_counter()
    g_idx = scan_xyz_tile_cache(DEFAULT_GOOGLE_TILES_CACHE_DIR, allowed_prefixes=("g_s",))
    e_idx = scan_xyz_tile_cache(DEFAULT_ESRI_TILES_CACHE_DIR, allowed_prefixes=("esri_wi",))
    g_z18 = g_idx.get(18, {})
    e_z18 = e_idx.get(18, {})
    wms_triples = scan_wms_cache_triples(DEFAULT_WMS_CACHE_DIR)

    with session_scope() as db:
        v_list = db.execute(
            text("SELECT village_id, village_code, village_name_en FROM villages ORDER BY village_id ASC")
        ).mappings().all()
        already_done: set[int] = set()
        if args.resume:
            done_rows = db.execute(
                text(
                    "SELECT DISTINCT entity_id::int FROM audit_logs a1 "
                    "WHERE action = 'PHASE5_MULTIDATE_EVIDENCE_AUDIT' "
                    "AND EXISTS (SELECT 1 FROM audit_logs a2 WHERE a2.entity_id = a1.entity_id AND a2.action = 'PHASE5_WMS_RECOVERY_AUDIT')"
                )
            ).scalars().all()
            already_done = {int(x) for x in done_rows}

    filt = {v.strip() for v in args.villages} if args.villages else None
    todo_codes: list[str] = []
    for vr in v_list:
        vid = int(vr["village_id"])
        vc = str(vr["village_code"]).strip()
        vn = str(vr["village_name_en"]).strip()
        if filt is not None and vn not in filt and vc not in filt:
            continue
        if args.resume and vid in already_done:
            continue
        todo_codes.append(vc)

    print(
        f"Phase 5.3 dispatch: todo={len(todo_codes)}/{len(v_list)}, resume_skipped={len(already_done)}, workers={args.workers}",
        file=sys.stderr,
        flush=True,
    )

    if todo_codes:
        if args.workers <= 1 or len(todo_codes) == 1:
            _init_worker(g_z18, e_z18, wms_triples)
            for i, vc in enumerate(todo_codes, start=1):
                vn, ec, wc, dt = _process_single_village_job(vc)
                print(f"[{i}/{len(todo_codes)}] {vn}: ev={ec} wms={wc} ({dt}s)", file=sys.stderr, flush=True)
        else:
            with ProcessPoolExecutor(
                max_workers=args.workers,
                initializer=_init_worker,
                initargs=(g_z18, e_z18, wms_triples),
            ) as pool:
                futs = {pool.submit(_process_single_village_job, vc): vc for vc in todo_codes}
                done_cnt = 0
                for fut in as_completed(futs):
                    vn, ec, wc, dt = fut.result()
                    done_cnt += 1
                    if done_cnt % 5 == 0 or done_cnt == len(todo_codes):
                        print(
                            f"[{done_cnt}/{len(todo_codes)}] {vn}: ev={ec} wms={wc} elapsed={round(time.perf_counter()-t0, 1)}s",
                            file=sys.stderr,
                            flush=True,
                        )

    # Idempotency Pass 2 verification on Pinglewasti cleanly inside main process
    with session_scope() as session:
        ds_pw = load_village_raw_parcels(session, village_name_en="Pinglewasti")
        ev_pw2, lc_pw2, g_obs_pw2 = extract_and_persist_village_boundary_evidence(session, ds_pw, g_z18, e_z18)
        tr_pw = wms_triples.get(ds_pw.village_code)
        assert tr_pw is not None
        wb_pw2 = extract_nondilated_wms_corridors(
            _load_rgba(tr_pw.def_path),
            _load_rgba(tr_pw.tan_path),
            _load_rgba(tr_pw.plt_path),
            ds_pw,
            triple_sha256=tr_pw.source_sha256,
            google_obs=g_obs_pw2,
            landcover=lc_pw2,
        )
        wms_pw2 = persist_wms_corridors_and_evidence(
            session, ds_pw, wb_pw2, imagery_id_hint=g_obs_pw2.imagery_id if g_obs_pw2 else None
        )
        sep_check = verify_reference_category_separation(session)
        village_reports, missing_wms, missing_esri, temporal_counts = _build_all_village_reports_from_db(session)

    post_snap = _db_phase5_3_snapshot()
    sqlite_sha_after = compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper()
    mmkh_sha_after = compute_file_sha256(mmkh_archive_path).upper()
    total_runtime = round(time.perf_counter() - t0, 3)

    summary = {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "boundary_evidence_version": BOUNDARY_EVIDENCE_VERSION,
        "wms_recovery_version": WMS_RECOVERY_VERSION,
        "runtime_sec": total_runtime,
        "villages_processed": len(village_reports),
        "pre_snapshot": pre_snap,
        "post_snapshot": post_snap,
        "temporal_status_counts": temporal_counts,
        "missing_wms_villages": missing_wms,
        "missing_esri_villages_count": len(missing_esri),
        "missing_esri_villages": missing_esri,
        "pinglewasti_idempotency_pass2": {
            "evidence_inserted": ev_pw2.segments_inserted_by_class,
            "evidence_duplicate_skipped": ev_pw2.duplicate_skipped_count,
            "wms_polygons_inserted": wms_pw2.polygons_inserted,
            "wms_polygons_reused": wms_pw2.polygons_reused,
            "wms_lines_inserted": wms_pw2.evidence_lines_inserted,
            "wms_lines_duplicate_skipped": wms_pw2.evidence_lines_skipped_dup,
        },
        "reference_category_separation": sep_check,
        "sqlite_sha256_before": sqlite_sha_before,
        "sqlite_sha256_after": sqlite_sha_after,
        "sqlite_unchanged": sqlite_sha_before == sqlite_sha_after,
        "mmkh_archive_unchanged": mmkh_sha_before == mmkh_sha_after,
        "sqlite_gat_unchanged": post_snap["sqlite_gat_parcels"] == pre_snap["sqlite_gat_parcels"] == 51922,
        "raw_bhunaksha_unchanged": post_snap["raw_bhunaksha"] == pre_snap["raw_bhunaksha"] == 51922,
        "human_approved_unchanged": post_snap["human_approved"] == pre_snap["human_approved"] == 0,
        "village_reports": village_reports,
    }

    if args.write_report_json:
        rep_path = ACIS_V6_ROOT / "data" / "reports" / "phase5_3_evidence_and_wms_summary.json"
        rep_path.parent.mkdir(parents=True, exist_ok=True)
        rep_path.write_text(json.dumps(summary, indent=2, default=str, ensure_ascii=False), encoding="utf-8")

    compact = {k: v for k, v in summary.items() if k != "village_reports"}
    print(json.dumps(compact, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
