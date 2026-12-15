"""Stratified GCP & Corridor Reference Ingestion Engine (ACIS V6 Phase 5.1).

Supports transaction-safe, idempotent ingestion into PostgreSQL/PostGIS (`ground_control_points`,
`boundary_evidence`, `ingestion_batches`, `processing_jobs`, `audit_logs`) with:
  - Strict separation of FIT_CONTROL (`FIT`), VALIDATION_CHECK (`VALIDATE`), AUDIT_REFERENCE (`AUDIT`)
  - Strict epistemic separation of RTK_GNSS/SURVEY_RECORD vs BENCHMARK_KMZ/OSM_INTERSECTION/QGIS_PIN
  - Zero automatic fabrication, zero calls to banned Overpass APIs, and zero edits to RAW_BHUNAKSHA
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import time
from typing import Iterable, Sequence

import cv2
from geoalchemy2.elements import WKTElement
import numpy as np
from PIL import Image
import pyogrio
from pyproj import Transformer
import shapely
from shapely import wkb as shapely_wkb
from shapely.geometry import LineString, MultiLineString, MultiPoint, Point, box
from shapely.geometry.base import BaseGeometry
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.alignment.benchmark_loader import (
    DEFAULT_ARCHIVE_DIR,
    DEFAULT_SOURCE_MMKH_KMZ,
    archive_mmkh_benchmark,
    extract_mmkh_junction_correspondences,
    load_clean_mmkh_benchmark,
)
from app.core.config import ACIS_V6_ROOT
from app.gis.planar_graph import build_village_planar_graph
from app.gis.raw_geometry import RawVillageDataset, load_village_raw_parcels
from app.ingestion.base import compute_file_sha256, ensure_non_empty_file
from app.models.evidence_gcp import BoundaryEvidence, GroundControlPoint
from app.models.geometry_topology import ParcelGeometryVersion
from app.models.governance import AuditLog, ProcessingJob
from app.models.ingestion import IngestionBatch

GCP_INGESTION_VERSION = "v6_phase5_gcp_corridor_ingestion_1.0"
DEFAULT_ROAD_TILES_CACHE_DIR = (
    ACIS_V6_ROOT.parent / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "data_cache" / "tiles_roads"
)

ROLE_TO_DB: dict[str, str] = {
    "FIT_CONTROL": "FIT",
    "FIT": "FIT",
    "VALIDATION_CHECK": "VALIDATE",
    "VALIDATE": "VALIDATE",
    "AUDIT_REFERENCE": "AUDIT",
    "AUDIT": "AUDIT",
}
DB_TO_SEMANTIC_ROLE: dict[str, str] = {
    "FIT": "FIT_CONTROL",
    "VALIDATE": "VALIDATION_CHECK",
    "AUDIT": "AUDIT_REFERENCE",
}
ALLOWED_GCP_SOURCES = ("RTK_GNSS", "SURVEY_RECORD", "OSM_INTERSECTION", "QGIS_PIN", "BENCHMARK_KMZ")
SURVEY_GRADE_SOURCES = frozenset({"RTK_GNSS", "SURVEY_RECORD"})
VISUAL_OR_MACRO_SOURCES = frozenset({"BENCHMARK_KMZ", "OSM_INTERSECTION", "QGIS_PIN"})
ALLOWED_TIERS = ("HARD", "SOFT")
ALLOWED_EVIDENCE_CLASSES = ("ROAD_CORRIDOR", "CANAL_BANK", "RIVER_BANK", "WALL_CURB", "FIELD_BUND")


@dataclass(frozen=True)
class GcpCandidateRecord:
    """Validated normalized candidate GCP before database persistence."""

    village_code: str
    orig_x_utm: float
    orig_y_utm: float
    target_x_utm: float
    target_y_utm: float
    source: str
    horizontal_accuracy_m: float
    confidence: float
    split_role_semantic: str | None
    constraint_tier: str
    stratum_hint: str | None = None
    is_survey_verified: bool = False
    label: str = ""


@dataclass(frozen=True)
class GcpIngestionSummary:
    """Structured audit summary returned by GCP ingestion routines."""

    village_id: int
    village_code: str
    village_name_en: str
    source_label: str
    source_sha256: str
    source_crs: str
    interpreted_crs: str
    metric_epsg: int
    total_candidates: int
    accepted_count: int
    duplicate_skipped_count: int
    cross_role_conflict_count: int
    invalid_rejected_count: int
    role_counts: dict[str, int]
    tier_counts: dict[str, int]
    strata_counts: dict[str, int]
    rejection_reasons: tuple[str, ...]
    job_id: str
    algorithm_version: str


@dataclass(frozen=True)
class CorridorIngestionSummary:
    """Structured audit summary returned by corridor & road-tile ingestion routines."""

    village_id: int
    village_code: str
    village_name_en: str
    evidence_class: str
    source_label: str
    source_sha256: str
    source_crs: str
    metric_epsg: int
    total_features_read: int
    segments_inserted: int
    duplicate_skipped_count: int
    invalid_or_outside_count: int
    total_length_m: float
    job_id: str
    algorithm_version: str


@dataclass(frozen=True)
class GcpCoverageSummary:
    """Village GCP readiness & spatial coverage profile stored cleanly without PII."""

    village_id: int
    village_code: str
    total_gcps: int
    by_role: dict[str, int]
    by_source: dict[str, int]
    by_tier: dict[str, int]
    survey_grade_count: int
    visual_or_macro_count: int
    has_survey_verification: bool
    convex_hull_area_sqm: float
    village_area_sqm: float
    hull_coverage_ratio: float


def map_semantic_split_role(role: str) -> str:
    """Map FIT_CONTROL/VALIDATION_CHECK/AUDIT_REFERENCE (or DB names) to DB split_role enum."""
    key = role.strip().upper()
    if key not in ROLE_TO_DB:
        raise ValueError(
            f"Unsupported split_role={role!r}; expected one of FIT_CONTROL, VALIDATION_CHECK, AUDIT_REFERENCE."
        )
    return ROLE_TO_DB[key]


def _dec(val: float, places: int = 4) -> Decimal:
    return Decimal(str(val)).quantize(Decimal(10) ** -places)


def _compute_stratum(x: float, y: float, min_x: float, min_y: float, max_x: float, max_y: float) -> str:
    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)
    gx = min(2, max(0, int((x - min_x) / span_x * 3.0)))
    gy = min(2, max(0, int((y - min_y) / span_y * 3.0)))
    return f"S_{gx}_{gy}"


def _assign_stratified_roles(
    records: Sequence[GcpCandidateRecord],
    village_bounds_utm: tuple[float, float, float, float],
    *,
    fit_ratio: float = 0.60,
    val_ratio: float = 0.20,
) -> list[tuple[GcpCandidateRecord, str, str]]:
    """Deterministically assign `(record, db_split_role, stratum_id)` preserving spatial stratification."""
    min_x, min_y, max_x, max_y = village_bounds_utm
    by_stratum: dict[str, list[GcpCandidateRecord]] = {}
    out: list[tuple[GcpCandidateRecord, str, str]] = []

    for rec in records:
        stratum = rec.stratum_hint or _compute_stratum(rec.orig_x_utm, rec.orig_y_utm, min_x, min_y, max_x, max_y)
        if rec.split_role_semantic is not None:
            out.append((rec, map_semantic_split_role(rec.split_role_semantic), stratum))
        else:
            by_stratum.setdefault(stratum, []).append(rec)

    for stratum, items in sorted(by_stratum.items()):
        # Sort deterministically by coordinate hash so order of CSV/KMZ input cannot shift splits
        items_sorted = sorted(
            items,
            key=lambda r: hashlib.md5(
                f"{r.orig_x_utm:.4f},{r.orig_y_utm:.4f}->{r.target_x_utm:.4f},{r.target_y_utm:.4f}".encode("utf-8")
            ).hexdigest(),
        )
        n = len(items_sorted)
        for i, rec in enumerate(items_sorted):
            if n == 1:
                # Single isolated stratum point defaults to FIT unless deterministic hash places in VALIDATE
                h = int(hashlib.md5(f"{stratum}:{rec.orig_x_utm:.3f}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
                db_role = "FIT" if h < fit_ratio else ("VALIDATE" if h < fit_ratio + val_ratio else "AUDIT")
            else:
                frac = i / float(n)
                db_role = "FIT" if frac < fit_ratio else ("VALIDATE" if frac < fit_ratio + val_ratio else "AUDIT")
            out.append((rec, db_role, stratum))
    return out


def _normalize_crs_coords(
    x: float,
    y: float,
    src_crs: str,
    metric_epsg: int,
    to_utm: Transformer | None,
) -> tuple[float, float, str]:
    """Validate coordinate numeric sanity & transform to village projected UTM CRS."""
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"Non-finite coordinate: ({x}, {y})")
    norm = src_crs.strip().upper()
    if norm in ("EPSG:4326", "CRS84", "WGS84"):
        if not (68.0 <= x <= 90.0 and 6.0 <= y <= 36.0):
            raise ValueError(f"WGS84 coordinate outside India survey bounds [68..90, 6..36]: ({x}, {y})")
        tr = to_utm or Transformer.from_crs("EPSG:4326", f"EPSG:{metric_epsg}", always_xy=True)
        ux, uy = tr.transform(x, y)
        return float(ux), float(uy), "EPSG:4326"
    if norm in (f"EPSG:{metric_epsg}", "EPSG:32643", "EPSG:32644"):
        if norm != f"EPSG:{metric_epsg}":
            tr = Transformer.from_crs(norm, f"EPSG:{metric_epsg}", always_xy=True)
            ux, uy = tr.transform(x, y)
            x, y = float(ux), float(uy)
        if not (100000.0 <= x <= 900000.0 and 1500000.0 <= y <= 2600000.0):
            raise ValueError(f"UTM coordinate outside Maharashtra projected bounds: ({x}, {y})")
        return float(x), float(y), norm
    raise ValueError(f"Unsupported GCP CRS {src_crs!r}; require EPSG:4326 or EPSG:{metric_epsg}.")


def _get_village_utm_bounds(session: Session, village_code: str) -> tuple[int, str, str, int, tuple[float, float, float, float]]:
    row = session.execute(
        text(
            """
            SELECT v.village_id, v.village_code, v.village_name_en, v.utm_epsg,
                   COALESCE(ST_XMin(ST_Extent(pgv.geom_utm)), 0.0) AS min_x,
                   COALESCE(ST_YMin(ST_Extent(pgv.geom_utm)), 0.0) AS min_y,
                   COALESCE(ST_XMax(ST_Extent(pgv.geom_utm)), 0.0) AS max_x,
                   COALESCE(ST_YMax(ST_Extent(pgv.geom_utm)), 0.0) AS max_y
            FROM villages v
            LEFT JOIN parcels p ON p.village_id = v.village_id AND p.is_active = TRUE
            LEFT JOIN parcel_geometry_versions pgv ON pgv.parcel_id = p.parcel_id AND pgv.stage = 'RAW_BHUNAKSHA'
            WHERE TRIM(v.village_code) = TRIM(:vc)
            GROUP BY v.village_id, v.village_code, v.village_name_en, v.utm_epsg
            """
        ),
        {"vc": village_code},
    ).mappings().one_or_none()
    if row is None:
        raise LookupError(f"Village not found for village_code={village_code!r}")
    return (
        int(row["village_id"]),
        str(row["village_code"]),
        str(row["village_name_en"]),
        int(row["utm_epsg"]),
        (float(row["min_x"]), float(row["min_y"]), float(row["max_x"]), float(row["max_y"])),
    )


def _ingest_validated_gcp_candidates(
    session: Session,
    *,
    village_id: int,
    village_code: str,
    village_name_en: str,
    metric_epsg: int,
    village_bounds_utm: tuple[float, float, float, float],
    candidates: Sequence[GcpCandidateRecord],
    source_label: str,
    source_sha256: str,
    source_crs: str,
    interpreted_crs: str,
    extra_audit_meta: dict | None = None,
    max_displacement_m: float = 500.0,
    bbox_buffer_m: float = 2500.0,
) -> GcpIngestionSummary:
    """Shared transactional GCP persistence enforcing duplicate guard & FIT/VALIDATE/AUDIT separation."""
    t0 = time.perf_counter()
    existing_rows = session.execute(
        text(
            """
            SELECT gcp_id, ST_X(orig_pt_utm) AS ox, ST_Y(orig_pt_utm) AS oy,
                   ST_X(target_pt_utm) AS tx, ST_Y(target_pt_utm) AS ty,
                   source, split_role
            FROM ground_control_points
            WHERE village_id = :vid
            """
        ),
        {"vid": village_id},
    ).mappings().all()

    assigned = _assign_stratified_roles(candidates, village_bounds_utm)
    min_x, min_y, max_x, max_y = village_bounds_utm
    has_bounds = max_x > min_x and max_y > min_y

    accepted: list[GroundControlPoint] = []
    staged_pts: list[tuple[float, float, float, float, str, str]] = []
    role_counts = {"FIT_CONTROL": 0, "VALIDATION_CHECK": 0, "AUDIT_REFERENCE": 0}
    tier_counts = {"HARD": 0, "SOFT": 0}
    strata_counts: dict[str, int] = {}
    rejection_reasons: list[str] = []
    dup_skipped = 0
    cross_role_conflicts = 0
    invalid_rejected = 0

    for rec, db_role, stratum in assigned:
        if rec.source not in ALLOWED_GCP_SOURCES:
            invalid_rejected += 1
            rejection_reasons.append(f"Unsupported source={rec.source!r}")
            continue
        if rec.constraint_tier not in ALLOWED_TIERS:
            invalid_rejected += 1
            rejection_reasons.append(f"Unsupported tier={rec.constraint_tier!r}")
            continue

        # Never treat visual/macro sources as surveyed RTK / HARD truth
        if rec.source in ("BENCHMARK_KMZ", "OSM_INTERSECTION") and (
            rec.constraint_tier != "SOFT" or rec.is_survey_verified
        ):
            raise ValueError(
                f"Epistemic guard violation: visual/macro source {rec.source!r} cannot be marked HARD or survey-verified."
            )
        if rec.source == "QGIS_PIN" and rec.is_survey_verified:
            raise ValueError("Epistemic guard violation: QGIS_PIN visual reference cannot be marked RTK-verified.")

        if rec.horizontal_accuracy_m <= 0.0 or rec.horizontal_accuracy_m > 100.0:
            invalid_rejected += 1
            rejection_reasons.append(f"Invalid horizontal_accuracy_m={rec.horizontal_accuracy_m}")
            continue
        if not (0.0 <= rec.confidence <= 1.0):
            invalid_rejected += 1
            rejection_reasons.append(f"Confidence out of [0,1]: {rec.confidence}")
            continue

        if has_bounds and not (
            min_x - bbox_buffer_m <= rec.orig_x_utm <= max_x + bbox_buffer_m
            and min_y - bbox_buffer_m <= rec.orig_y_utm <= max_y + bbox_buffer_m
        ):
            invalid_rejected += 1
            rejection_reasons.append(
                f"Coordinate ({rec.orig_x_utm:.1f}, {rec.orig_y_utm:.1f}) outside buffered {village_name_en} extent"
            )
            continue

        disp = math.hypot(rec.target_x_utm - rec.orig_x_utm, rec.target_y_utm - rec.orig_y_utm)
        if disp > max_displacement_m:
            invalid_rejected += 1
            rejection_reasons.append(f"Displacement {disp:.1f} m > max {max_displacement_m:.1f} m")
            continue

        # Check cross-split reuse & exact duplicates against existing DB rows and already-staged rows
        is_cross_conflict = False
        is_exact_dup = False
        for er in existing_rows:
            d_o = math.hypot(rec.orig_x_utm - float(er["ox"]), rec.orig_y_utm - float(er["oy"]))
            d_t = math.hypot(rec.target_x_utm - float(er["tx"]), rec.target_y_utm - float(er["ty"]))
            if er["split_role"] != db_role and (d_o <= 0.5 or d_t <= 0.5):
                is_cross_conflict = True
                break
            if er["split_role"] == db_role and er["source"] == rec.source and d_o < 0.01 and d_t < 0.01:
                is_exact_dup = True
                break

        if not is_cross_conflict and not is_exact_dup:
            for sx, sy, tx, ty, ssrc, srole in staged_pts:
                d_o = math.hypot(rec.orig_x_utm - sx, rec.orig_y_utm - sy)
                d_t = math.hypot(rec.target_x_utm - tx, rec.target_y_utm - ty)
                if srole != db_role and (d_o <= 0.5 or d_t <= 0.5):
                    is_cross_conflict = True
                    break
                if srole == db_role and ssrc == rec.source and d_o < 0.01 and d_t < 0.01:
                    is_exact_dup = True
                    break

        if is_cross_conflict:
            cross_role_conflicts += 1
            rejection_reasons.append(
                f"Cross-split collision near ({rec.orig_x_utm:.2f}, {rec.orig_y_utm:.2f}) for {DB_TO_SEMANTIC_ROLE[db_role]}"
            )
            continue
        if is_exact_dup:
            dup_skipped += 1
            continue

        verified_ts = datetime.now(timezone.utc) if (rec.source in SURVEY_GRADE_SOURCES and rec.is_survey_verified) else None
        accepted.append(
            GroundControlPoint(
                village_id=village_id,
                orig_pt_utm=WKTElement(Point(rec.orig_x_utm, rec.orig_y_utm).wkt, srid=metric_epsg),
                target_pt_utm=WKTElement(Point(rec.target_x_utm, rec.target_y_utm).wkt, srid=metric_epsg),
                source=rec.source,
                horizontal_accuracy_m=_dec(rec.horizontal_accuracy_m, 3),
                confidence=_dec(rec.confidence, 4),
                split_role=db_role,
                constraint_tier=rec.constraint_tier,
                verified_at=verified_ts,
            )
        )
        staged_pts.append((rec.orig_x_utm, rec.orig_y_utm, rec.target_x_utm, rec.target_y_utm, rec.source, db_role))
        sem_role = DB_TO_SEMANTIC_ROLE[db_role]
        role_counts[sem_role] += 1
        tier_counts[rec.constraint_tier] += 1
        strata_counts[stratum] = strata_counts.get(stratum, 0) + 1

    if accepted:
        session.add_all(accepted)

    job = ProcessingJob(
        scope_type="INGESTION",
        scope_id=f"GCP:{village_code}",
        status="SUCCEEDED",
        runtime_sec=_dec(time.perf_counter() - t0, 3),
    )
    session.add(job)
    session.flush()

    audit_meta = {
        "source_label": source_label,
        "source_crs": source_crs,
        "interpreted_crs": interpreted_crs,
        "metric_epsg": metric_epsg,
        "total_candidates": len(candidates),
        "accepted_count": len(accepted),
        "duplicate_skipped_count": dup_skipped,
        "cross_role_conflict_count": cross_role_conflicts,
        "invalid_rejected_count": invalid_rejected,
        "role_counts": role_counts,
        "tier_counts": tier_counts,
        "strata_counts": strata_counts,
        "rejection_reasons": rejection_reasons[:25],
        "job_id": str(job.job_id),
        "algorithm_version": GCP_INGESTION_VERSION,
    }
    if extra_audit_meta:
        audit_meta.update(extra_audit_meta)

    session.add(
        AuditLog(
            action="PHASE5_GCP_INGESTION",
            entity_type="villages",
            entity_id=str(village_id),
            after_hash=source_sha256,
            metadata_json=audit_meta,
        )
    )
    session.flush()

    return GcpIngestionSummary(
        village_id=village_id,
        village_code=village_code,
        village_name_en=village_name_en,
        source_label=source_label,
        source_sha256=source_sha256,
        source_crs=source_crs,
        interpreted_crs=interpreted_crs,
        metric_epsg=metric_epsg,
        total_candidates=len(candidates),
        accepted_count=len(accepted),
        duplicate_skipped_count=dup_skipped,
        cross_role_conflict_count=cross_role_conflicts,
        invalid_rejected_count=invalid_rejected,
        role_counts=role_counts,
        tier_counts=tier_counts,
        strata_counts=strata_counts,
        rejection_reasons=tuple(rejection_reasons),
        job_id=str(job.job_id),
        algorithm_version=GCP_INGESTION_VERSION,
    )


def ingest_gcp_file(
    session: Session,
    source_path: str | Path,
    *,
    village_code: str,
    default_source_crs: str = "EPSG:4326",
    default_source: str = "QGIS_PIN",
    default_tier: str = "SOFT",
    allow_survey_verified: bool = False,
) -> GcpIngestionSummary:
    """Ingest RTK_GNSS, SURVEY_RECORD, OSM_INTERSECTION, or QGIS_PIN points from CSV or GeoJSON."""
    path = Path(source_path)
    ensure_non_empty_file(path)
    sha256 = compute_file_sha256(path).upper()
    suffix = path.suffix.lower()

    vid, vcode, vname, metric_epsg, v_bounds = _get_village_utm_bounds(session, village_code)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{metric_epsg}", always_xy=True)

    candidates: list[GcpCandidateRecord] = []
    pre_rejections: list[str] = []
    detected_crs = default_source_crs

    raw_items: list[dict] = []
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            raw_items = list(csv.DictReader(f))
    elif suffix in (".geojson", ".json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for feat in payload.get("features", []):
            props = dict(feat.get("properties") or {})
            geom = feat.get("geometry") or {}
            if geom.get("type") == "Point" and "coordinates" in geom and len(geom["coordinates"]) >= 2:
                props.setdefault("target_x", geom["coordinates"][0])
                props.setdefault("target_y", geom["coordinates"][1])
            raw_items.append(props)
    else:
        raise ValueError(f"Unsupported GCP file extension {suffix!r}; expected .csv or .geojson")

    for ridx, row in enumerate(raw_items, start=1):
        row_vc = str(row.get("village_code") or vcode).strip()
        if row_vc != vcode:
            continue
        rcrs = str(row.get("crs") or row.get("source_crs") or default_source_crs).strip()
        detected_crs = rcrs
        rsrc = str(row.get("source") or default_source).strip().upper()
        rtier = str(row.get("constraint_tier") or default_tier).strip().upper()
        rrole_raw = row.get("split_role") or row.get("role")
        rrole = str(rrole_raw).strip().upper() if rrole_raw and str(rrole_raw).strip() else None
        stratum_hint = str(row.get("spatial_stratum") or "").strip() or None

        try:
            ox_raw = float(row.get("orig_x") if row.get("orig_x") not in (None, "") else row["orig_lon"])
            oy_raw = float(row.get("orig_y") if row.get("orig_y") not in (None, "") else row["orig_lat"])
            tx_raw = float(row.get("target_x") if row.get("target_x") not in (None, "") else row["target_lon"])
            ty_raw = float(row.get("target_y") if row.get("target_y") not in (None, "") else row["target_lat"])
            ox_u, oy_u, norm_crs = _normalize_crs_coords(ox_raw, oy_raw, rcrs, metric_epsg, to_utm)
            tx_u, ty_u, _ = _normalize_crs_coords(tx_raw, ty_raw, rcrs, metric_epsg, to_utm)
            acc = float(row.get("horizontal_accuracy_m") or (0.15 if rsrc == "RTK_GNSS" else 3.0))
            conf = float(row.get("confidence") or (0.95 if rsrc == "RTK_GNSS" else 0.70))
        except Exception as exc:
            pre_rejections.append(f"Row {ridx}: {exc}")
            continue

        is_survey_ver = allow_survey_verified and (rsrc in SURVEY_GRADE_SOURCES)
        if rsrc in SURVEY_GRADE_SOURCES and str(row.get("verified", "")).strip().lower() in ("true", "1", "yes"):
            is_survey_ver = True

        candidates.append(
            GcpCandidateRecord(
                village_code=vcode,
                orig_x_utm=ox_u,
                orig_y_utm=oy_u,
                target_x_utm=tx_u,
                target_y_utm=ty_u,
                source=rsrc,
                horizontal_accuracy_m=acc,
                confidence=conf,
                split_role_semantic=rrole,
                constraint_tier=rtier,
                stratum_hint=stratum_hint,
                is_survey_verified=is_survey_ver,
                label=str(row.get("cp_id") or row.get("label") or f"row_{ridx}"),
            )
        )

    if suffix in (".geojson", ".json"):
        session.add(
            IngestionBatch(
                source_path=str(path),
                source_filename=path.name,
                source_format="GEOJSON",
                source_sha256=sha256,
                detected_crs=detected_crs,
                target_crs=f"EPSG:{metric_epsg}",
                total_features=len(raw_items),
                accepted_count=len(candidates),
                rejected_count=len(pre_rejections),
                status="IMPORTED" if not pre_rejections else "PARTIAL",
                summary_json={"village_code": vcode, "purpose": "GCP_IMPORT"},
            )
        )

    summary = _ingest_validated_gcp_candidates(
        session,
        village_id=vid,
        village_code=vcode,
        village_name_en=vname,
        metric_epsg=metric_epsg,
        village_bounds_utm=v_bounds,
        candidates=candidates,
        source_label=path.name,
        source_sha256=sha256,
        source_crs=detected_crs,
        interpreted_crs=detected_crs,
        extra_audit_meta={"parse_rejections": pre_rejections[:10]},
    )
    if pre_rejections:
        return GcpIngestionSummary(
            **{
                **summary.__dict__,
                "total_candidates": summary.total_candidates + len(pre_rejections),
                "invalid_rejected_count": summary.invalid_rejected_count + len(pre_rejections),
                "rejection_reasons": tuple(pre_rejections) + summary.rejection_reasons,
            }
        )
    return summary


def ingest_mmkh_benchmark_correspondences(
    session: Session,
    *,
    src_kmz_path: str | Path = DEFAULT_SOURCE_MMKH_KMZ,
    archive_dir: str | Path = DEFAULT_ARCHIVE_DIR,
) -> tuple[BenchmarkArchiveManifest, GcpIngestionSummary]:
    """Archive `final_gat_mmkh.kmz` and ingest its homologous visual triple-junctions safely."""
    arch = archive_mmkh_benchmark(src_kmz_path, archive_dir)
    ds_mk = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")
    g_mk = build_village_planar_graph(ds_mk)
    clean_bench = load_clean_mmkh_benchmark(arch.archived_kmz_path, ds_mk)
    corrs = extract_mmkh_junction_correspondences(clean_bench, ds_mk, g_mk)

    candidates = [
        GcpCandidateRecord(
            village_code=ds_mk.village_code,
            orig_x_utm=c.orig_x,
            orig_y_utm=c.orig_y,
            target_x_utm=c.target_x,
            target_y_utm=c.target_y,
            source="BENCHMARK_KMZ",
            horizontal_accuracy_m=c.horizontal_accuracy_m,
            confidence=c.confidence,
            split_role_semantic=None,  # Deterministic 3x3 spatial-stratum FIT/VALIDATE/AUDIT assignment
            constraint_tier="SOFT",
            stratum_hint=c.stratum_id,
            is_survey_verified=False,
            label=c.corr_id,
        )
        for c in corrs
    ]

    # Log KMZ benchmark archival inside IngestionBatch (idempotent on sha256)
    existing_batch = session.execute(
        select(IngestionBatch).where(
            IngestionBatch.source_sha256 == arch.sha256,
            IngestionBatch.source_filename == arch.archived_kmz_path.name,
        )
    ).scalars().first()
    if existing_batch is None:
        session.add(
            IngestionBatch(
                source_path=str(arch.archived_kmz_path),
                source_filename=arch.archived_kmz_path.name,
                source_format="KMZ",
                source_sha256=arch.sha256,
                detected_crs=arch.source_crs,
                target_crs=f"EPSG:{arch.target_metric_epsg}",
                total_features=arch.placemark_count,
                accepted_count=len(clean_bench.clean_by_gat),
                rejected_count=len(clean_bench.extreme_outliers),
                status="PARTIAL" if clean_bench.extreme_outliers else "IMPORTED",
                summary_json={
                    "reference_type": arch.reference_type,
                    "verification_status": arch.verification_status,
                    "duplicate_gats_resolved": list(clean_bench.duplicate_gats_resolved),
                    "extreme_outliers": list(clean_bench.extreme_outliers),
                    "invalid_raw_gats": list(clean_bench.invalid_raw_gats),
                    "correspondences_extracted": len(corrs),
                },
            )
        )

    xs = [p.geom_utm.bounds[0] for p in ds_mk.parcels] + [p.geom_utm.bounds[2] for p in ds_mk.parcels]
    ys = [p.geom_utm.bounds[1] for p in ds_mk.parcels] + [p.geom_utm.bounds[3] for p in ds_mk.parcels]
    v_bounds = (min(xs), min(ys), max(xs), max(ys))

    gcp_summary = _ingest_validated_gcp_candidates(
        session,
        village_id=ds_mk.village_id,
        village_code=ds_mk.village_code,
        village_name_en=ds_mk.village_name_en,
        metric_epsg=ds_mk.resolved_metric_epsg,
        village_bounds_utm=v_bounds,
        candidates=candidates,
        source_label=arch.archived_kmz_path.name,
        source_sha256=arch.sha256,
        source_crs=arch.source_crs,
        interpreted_crs=arch.interpreted_crs,
        extra_audit_meta={
            "reference_type": arch.reference_type,
            "verification_status": arch.verification_status,
            "extreme_outliers": [[g, d] for g, d in clean_bench.extreme_outliers],
            "duplicate_gats_resolved": list(clean_bench.duplicate_gats_resolved),
        },
    )
    return arch, gcp_summary


def _explode_linestrings(geom: BaseGeometry) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, LineString):
        return [geom] if geom.length >= 2.0 else []
    if hasattr(geom, "geoms"):
        out: list[LineString] = []
        for g in geom.geoms:
            out.extend(_explode_linestrings(g))
        return out
    return []


def ingest_corridor_references(
    session: Session,
    source_path: str | Path,
    *,
    village_code: str,
    evidence_class: str = "ROAD_CORRIDOR",
    confidence: float = 0.75,
    model_version: str = "offline_corridor_vector_v1",
    buffer_m: float = 250.0,
) -> CorridorIngestionSummary:
    """Ingest verified offline road/canal/river vector lines into `boundary_evidence` cleanly."""
    if evidence_class not in ALLOWED_EVIDENCE_CLASSES:
        raise ValueError(f"Unsupported evidence_class={evidence_class!r}")
    path = Path(source_path)
    ensure_non_empty_file(path)
    sha256 = compute_file_sha256(path).upper()

    vid, vcode, vname, metric_epsg, v_bounds = _get_village_utm_bounds(session, village_code)
    meta = pyogrio.read_info(str(path))
    crs_raw = str(meta.get("crs") or "").strip()
    if not crs_raw:
        raise ValueError(f"Corridor vector file lacks CRS metadata: {path}")

    _, _, wkbs, _ = pyogrio.raw.read(str(path))
    reproj = None
    if crs_raw.upper() != f"EPSG:{metric_epsg}":
        tr = Transformer.from_crs(crs_raw, f"EPSG:{metric_epsg}", always_xy=True)

        def reproj(g: BaseGeometry) -> BaseGeometry:
            return shapely.transform(
                g, lambda coords: coords if len(coords) == 0 else np.column_stack(tr.transform(coords[:, 0], coords[:, 1]))
            )

    min_x, min_y, max_x, max_y = v_bounds
    clip_box = box(min_x - buffer_m, min_y - buffer_m, max_x + buffer_m, max_y + buffer_m)

    existing_hashes = {
        hashlib.sha256(bytes(r)).hexdigest()
        for r in session.execute(
            text(
                "SELECT ST_AsBinary(geom_utm, 'NDR') FROM boundary_evidence "
                "WHERE village_id = :vid AND evidence_class = :ec"
            ),
            {"vid": vid, "ec": evidence_class},
        ).scalars().all()
    }

    t0 = time.perf_counter()
    inserted_rows: list[BoundaryEvidence] = []
    dup_cnt = 0
    invalid_or_out = 0
    total_len = 0.0

    for raw_wkb in wkbs:
        g = shapely.from_wkb(raw_wkb)
        if g.is_empty:
            invalid_or_out += 1
            continue
        if reproj is not None:
            g = reproj(g)
        clipped = g.intersection(clip_box)
        lines = _explode_linestrings(clipped)
        if not lines:
            invalid_or_out += 1
            continue
        for ls in lines:
            h = hashlib.sha256(ls.wkb).hexdigest()
            if h in existing_hashes:
                dup_cnt += 1
                continue
            existing_hashes.add(h)
            total_len += float(ls.length)
            inserted_rows.append(
                BoundaryEvidence(
                    village_id=vid,
                    imagery_id=None,
                    evidence_class=evidence_class,
                    geom_utm=WKTElement(ls.wkt, srid=metric_epsg),
                    persistence_score=_dec(confidence, 4),
                    model_version=model_version,
                    confidence=_dec(confidence, 4),
                )
            )

    if inserted_rows:
        session.add_all(inserted_rows)

    ext_fmt = {".geojson": "GEOJSON", ".json": "GEOJSON", ".gpkg": "GPKG", ".shp": "SHAPEFILE"}.get(
        path.suffix.lower(), "GEOJSON"
    )
    session.add(
        IngestionBatch(
            source_path=str(path),
            source_filename=path.name,
            source_format=ext_fmt,
            source_sha256=sha256,
            detected_crs=crs_raw,
            target_crs=f"EPSG:{metric_epsg}",
            total_features=len(wkbs),
            accepted_count=len(inserted_rows),
            rejected_count=invalid_or_out,
            status="IMPORTED",
            summary_json={"village_code": vcode, "evidence_class": evidence_class},
        )
    )
    job = ProcessingJob(
        scope_type="INGESTION",
        scope_id=f"CORRIDOR:{vcode}:{evidence_class}",
        status="SUCCEEDED",
        runtime_sec=_dec(time.perf_counter() - t0, 3),
    )
    session.add(job)
    session.flush()
    session.add(
        AuditLog(
            action="PHASE5_CORRIDOR_INGESTION",
            entity_type="villages",
            entity_id=str(vid),
            after_hash=sha256,
            metadata_json={
                "source_filename": path.name,
                "evidence_class": evidence_class,
                "source_crs": crs_raw,
                "segments_inserted": len(inserted_rows),
                "duplicate_skipped_count": dup_cnt,
                "invalid_or_outside_count": invalid_or_out,
                "total_length_m": round(total_len, 3),
                "job_id": str(job.job_id),
            },
        )
    )
    session.flush()

    return CorridorIngestionSummary(
        village_id=vid,
        village_code=vcode,
        village_name_en=vname,
        evidence_class=evidence_class,
        source_label=path.name,
        source_sha256=sha256,
        source_crs=crs_raw,
        metric_epsg=metric_epsg,
        total_features_read=len(wkbs),
        segments_inserted=len(inserted_rows),
        duplicate_skipped_count=dup_cnt,
        invalid_or_outside_count=invalid_or_out,
        total_length_m=round(total_len, 3),
        job_id=str(job.job_id),
        algorithm_version=GCP_INGESTION_VERSION,
    )


def _deg2tile(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xt = int((lon_deg + 180.0) / 360.0 * n)
    yt = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xt, yt


def _tile2deg(xt: float, yt: float, zoom: int) -> tuple[float, float]:
    n = 2.0 ** zoom
    lon = xt / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * yt / n))))
    return lat, lon


def extract_cached_road_tile_corridors(
    session: Session,
    dataset: RawVillageDataset,
    *,
    tile_cache_dir: str | Path = DEFAULT_ROAD_TILES_CACHE_DIR,
    zoom: int = 17,
    tags: Sequence[str] = ("et", "gh"),
    min_segment_length_m: float = 30.0,
    buffer_m: float = 240.0,
) -> CorridorIngestionSummary:
    """Extract road centerlines strictly from locally cached ESRI/Google road PNG tiles (zero network calls)."""
    cache_dir = Path(tile_cache_dir)
    if not cache_dir.exists():
        raise FileNotFoundError(f"Cached road tile directory not found: {cache_dir}")

    t0 = time.perf_counter()
    srid = int(dataset.resolved_metric_epsg)
    to_wgs = Transformer.from_crs(f"EPSG:{srid}", "EPSG:4326", always_xy=True)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{srid}", always_xy=True)

    xs = [p.geom_utm.bounds[0] for p in dataset.parcels] + [p.geom_utm.bounds[2] for p in dataset.parcels]
    ys = [p.geom_utm.bounds[1] for p in dataset.parcels] + [p.geom_utm.bounds[3] for p in dataset.parcels]
    min_ux, min_uy, max_ux, max_uy = min(xs) - buffer_m, min(ys) - buffer_m, max(xs) + buffer_m, max(ys) + buffer_m
    min_lon, min_lat = to_wgs.transform(min_ux, min_uy)
    max_lon, max_lat = to_wgs.transform(max_ux, max_uy)

    xa, ya = _deg2tile(max_lat, min_lon, zoom)
    xb, yb = _deg2tile(min_lat, max_lon, zoom)
    x0, x1 = min(xa, xb), max(xa, xb)
    y0, y1 = min(ya, yb), max(ya, yb)

    w, h = (x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256
    mask = np.zeros((h, w), dtype=np.uint8)
    tiles_used = 0
    non_empty_tiles = 0
    used_tags: set[str] = set()
    tile_hasher = hashlib.sha256()

    for tag in tags:
        tag_pixels = 0
        for tx in range(x0, x1 + 1):
            for ty in range(y0, y1 + 1):
                tp = cache_dir / f"{tag}_{zoom}_{tx}_{ty}.png"
                if tp.exists() and tp.stat().st_size > 0:
                    tiles_used += 1
                    tile_hasher.update(f"{tp.name}:{tp.stat().st_size};".encode("utf-8"))
                    with Image.open(tp) as im:
                        arr = np.asarray(im.convert("RGBA"))
                    alpha_m = (arr[:, :, 3] > 60).astype(np.uint8)
                    if np.any(alpha_m):
                        non_empty_tiles += 1
                        tag_pixels += int(alpha_m.sum())
                        px0, py0 = (tx - x0) * 256, (ty - y0) * 256
                        mask[py0 : py0 + 256, px0 : px0 + 256] |= alpha_m
        if tag_pixels > 0:
            used_tags.add(tag)

    lines_utm: list[LineString] = []
    if np.any(mask):
        k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        closed = cv2.morphologyEx(mask * 255, cv2.MORPH_CLOSE, k5)
        raw_lines = cv2.HoughLinesP(closed, rho=1.5, theta=np.pi / 180.0, threshold=15, minLineLength=26, maxLineGap=8)
        if raw_lines is not None:
            tl_lat, tl_lon = _tile2deg(x0, y0, zoom)
            br_lat, br_lon = _tile2deg(x1 + 1, y1 + 1, zoom)
            merc_y0 = math.log(math.tan(math.pi / 4.0 + math.radians(tl_lat) / 2.0))
            merc_y1 = math.log(math.tan(math.pi / 4.0 + math.radians(br_lat) / 2.0))
            clip_box = box(min_ux, min_uy, max_ux, max_uy)
            for seg in raw_lines.reshape(-1, 4):
                px_a, py_a, px_b, py_b = float(seg[0]), float(seg[1]), float(seg[2]), float(seg[3])
                lon_a = tl_lon + (px_a / w) * (br_lon - tl_lon)
                lon_b = tl_lon + (px_b / w) * (br_lon - tl_lon)
                lat_a = math.degrees(2.0 * math.atan(math.exp(merc_y0 + (py_a / h) * (merc_y1 - merc_y0))) - math.pi / 2.0)
                lat_b = math.degrees(2.0 * math.atan(math.exp(merc_y0 + (py_b / h) * (merc_y1 - merc_y0))) - math.pi / 2.0)
                ua_x, ua_y = to_utm.transform(lon_a, lat_a)
                ub_x, ub_y = to_utm.transform(lon_b, lat_b)
                ls = LineString([(ua_x, ua_y), (ub_x, ub_y)]).intersection(clip_box)
                for part in _explode_linestrings(ls):
                    if part.length >= min_segment_length_m:
                        lines_utm.append(part)

    existing_hashes = {
        hashlib.sha256(bytes(r)).hexdigest()
        for r in session.execute(
            text(
                "SELECT ST_AsBinary(geom_utm, 'NDR') FROM boundary_evidence "
                "WHERE village_id = :vid AND evidence_class = 'ROAD_CORRIDOR'"
            ),
            {"vid": dataset.village_id},
        ).scalars().all()
    }

    inserted: list[BoundaryEvidence] = []
    dup_cnt = 0
    total_len = 0.0
    for ls in lines_utm:
        h_seg = hashlib.sha256(ls.wkb).hexdigest()
        if h_seg in existing_hashes:
            dup_cnt += 1
            continue
        existing_hashes.add(h_seg)
        total_len += float(ls.length)
        inserted.append(
            BoundaryEvidence(
                village_id=dataset.village_id,
                imagery_id=None,
                evidence_class="ROAD_CORRIDOR",
                geom_utm=WKTElement(ls.wkt, srid=srid),
                persistence_score=_dec(0.65, 4),
                model_version="cached_road_tile_z17_v1",
                confidence=_dec(0.65, 4),
            )
        )

    if inserted:
        session.add_all(inserted)

    tag_str = "+".join(sorted(used_tags)) or "empty"
    src_hash = tile_hasher.hexdigest() if tiles_used > 0 else hashlib.sha256(b"NO_TILES").hexdigest()
    job = ProcessingJob(
        scope_type="INGESTION",
        scope_id=f"ROAD_TILES:{dataset.village_code}",
        status="SUCCEEDED",
        runtime_sec=_dec(time.perf_counter() - t0, 3),
    )
    session.add(job)
    session.flush()
    session.add(
        AuditLog(
            action="PHASE5_CORRIDOR_TILE_EXTRACTION",
            entity_type="villages",
            entity_id=str(dataset.village_id),
            after_hash=src_hash,
            metadata_json={
                "tiles_scanned": tiles_used,
                "non_empty_tiles": non_empty_tiles,
                "tags_used": sorted(used_tags),
                "zoom": zoom,
                "segments_inserted": len(inserted),
                "duplicate_skipped_count": dup_cnt,
                "total_length_m": round(total_len, 3),
                "job_id": str(job.job_id),
            },
        )
    )
    session.flush()

    return CorridorIngestionSummary(
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        evidence_class="ROAD_CORRIDOR",
        source_label=f"cached_{tag_str}_z{zoom} ({non_empty_tiles}/{tiles_used} tiles)",
        source_sha256=src_hash,
        source_crs="EPSG:3857",
        metric_epsg=srid,
        total_features_read=tiles_used,
        segments_inserted=len(inserted),
        duplicate_skipped_count=dup_cnt,
        invalid_or_outside_count=0,
        total_length_m=round(total_len, 3),
        job_id=str(job.job_id),
        algorithm_version=GCP_INGESTION_VERSION,
    )


def summarize_village_gcp_coverage(session: Session, *, village_code: str) -> GcpCoverageSummary:
    """Summarize stored GCP splits, survey verification status & convex hull ratio for a village."""
    vid, vcode, _, _, _ = _get_village_utm_bounds(session, village_code)
    rows = session.execute(
        text(
            """
            SELECT ST_X(orig_pt_utm) AS ox, ST_Y(orig_pt_utm) AS oy,
                   source, split_role, constraint_tier, verified_at
            FROM ground_control_points
            WHERE village_id = :vid
            """
        ),
        {"vid": vid},
    ).mappings().all()

    area_row = session.execute(
        text(
            """
            SELECT COALESCE(SUM(pgv.area_sqm), 0.0) AS total_area_sqm
            FROM parcels p
            JOIN parcel_geometry_versions pgv ON pgv.parcel_id = p.parcel_id AND pgv.stage = 'RAW_BHUNAKSHA'
            WHERE p.village_id = :vid AND p.is_active = TRUE
            """
        ),
        {"vid": vid},
    ).scalar_one()
    village_area_sqm = float(area_row or 0.0)

    by_role = {"FIT_CONTROL": 0, "VALIDATION_CHECK": 0, "AUDIT_REFERENCE": 0}
    by_source: dict[str, int] = {}
    by_tier = {"HARD": 0, "SOFT": 0}
    survey_cnt = 0
    visual_cnt = 0
    pts: list[tuple[float, float]] = []

    for r in rows:
        sem_role = DB_TO_SEMANTIC_ROLE[str(r["split_role"])]
        by_role[sem_role] = by_role.get(sem_role, 0) + 1
        src = str(r["source"])
        by_source[src] = by_source.get(src, 0) + 1
        tier = str(r["constraint_tier"])
        by_tier[tier] = by_tier.get(tier, 0) + 1
        if src in SURVEY_GRADE_SOURCES and r["verified_at"] is not None:
            survey_cnt += 1
        else:
            visual_cnt += 1
        pts.append((float(r["ox"]), float(r["oy"])))

    hull_area = float(MultiPoint(pts).convex_hull.area) if len(pts) >= 3 else 0.0
    ratio = round(hull_area / village_area_sqm, 4) if village_area_sqm > 0 else 0.0

    return GcpCoverageSummary(
        village_id=vid,
        village_code=vcode,
        total_gcps=len(rows),
        by_role=by_role,
        by_source=by_source,
        by_tier=by_tier,
        survey_grade_count=survey_cnt,
        visual_or_macro_count=visual_cnt,
        has_survey_verification=survey_cnt > 0,
        convex_hull_area_sqm=round(hull_area, 2),
        village_area_sqm=round(village_area_sqm, 2),
        hull_coverage_ratio=ratio,
    )
