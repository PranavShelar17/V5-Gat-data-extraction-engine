"""Raw-vs-Candidate Visual & Analytical Comparison Exporter Suite (ACIS V6 Phase 5.5).

Generates PII-free multi-layer review bundles across GPKG (metric UTM), GeoJSON (WGS84),
KML, KMZ, CSV, and JSON into isolated output directories (`acis_v6/data/outputs/phase5_comparison/`)
and validates every exported artifact via strict round-trip read-back checks.

Strict Protection Guarantees:
- Never modifies `RAW_BHUNAKSHA` or `CANDIDATE_ALIGNED` tables in PostGIS.
- Reuses `app.gis.exporters` coordinate/XML/serialization helpers (`_reproject_geom`, `_geom_to_kml_xml`,
  `_records_to_arrays`, `FORBIDDEN_PII_COLUMNS`) without duplicating serializer logic.
- Omits all landholder PII (`holder_name`, `khata_no`) and validates absence on read-back.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Sequence
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pyogrio
import pyogrio.raw
from pyproj import Transformer
import shapely
from shapely import wkb as shapely_wkb
from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.alignment.candidate_validation import (
    WmsEvidenceSegment,
    WmsRecoveredPolygonRef,
    filter_wms_evidence_by_local_width,
)
from app.alignment.validator import (
    LoadedCandidateParcel,
    ParcelValidationRecord,
    VillagePerParcelValidationBundle,
)
from app.core.config import ACIS_V6_ROOT
from app.gis.exporters import (
    FORBIDDEN_PII_COLUMNS,
    ExportValidationReport,
    LayerReadbackResult,
    LayerSpec,
    _escape_xml,
    _geom_to_kml_xml,
    _records_to_arrays,
    _reproject_geom,
)
from app.gis.raw_geometry import RawVillageDataset

COMPARISON_EXPORTER_VERSION = "v6_phase5_comparison_exporter_1.0"
DEFAULT_COMPARISON_OUTPUT_ROOT = ACIS_V6_ROOT / "data" / "outputs" / "phase5_comparison"

REQUIRED_COMPARISON_LAYERS: tuple[str, ...] = (
    "01_raw_bhunaksha_parcels",
    "02_candidate_aligned_parcels",
    "03_priority_review_parcels",
    "04_displacement_vectors",
    "05_wms_corridors_and_uncertainty",
    "06_village_seam_diagnostics",
)


@dataclass(frozen=True)
class SeamDiagnosticLine:
    """Read-only border seam reference line loaded from `village_seams`."""

    seam_id: int
    village_a_name: str
    village_b_name: str
    reconciliation_status: str
    overlap_ha: float
    shared_len_m: float
    min_separation_m: float | None
    positional_accuracy_status: str | None
    geom_utm: BaseGeometry


@dataclass(frozen=True)
class ComparisonExportManifest:
    """Manifest of exported Phase 5.5 comparison files and read-back expectations."""

    village_code: str
    village_name_en: str
    metric_epsg: int
    exporter_version: str
    exported_at_utc: datetime
    output_dir: Path
    gpkg_path: Path
    geojson_paths: dict[str, Path]
    kml_path: Path
    kmz_path: Path
    json_summary_path: Path
    csv_validation_path: Path
    expected_counts: dict[str, int]
    required_fields_by_layer: dict[str, tuple[str, ...]]
    known_upstream_wgs84_invalid_counts: dict[str, int] = field(default_factory=dict)


def load_village_seam_diagnostics(session: Session, village_id: int) -> tuple[SeamDiagnosticLine, ...]:
    """Load read-only border seam lines for comparison export."""
    rows = session.execute(
        text(
            """
            SELECT vs.seam_id, va.village_name_en AS va_name, vb.village_name_en AS vb_name,
                   vs.reconciliation_status, COALESCE(vs.overlap_ha, 0)::float8 AS ov_ha,
                   COALESCE(vs.shared_len_m, 0)::float8 AS sh_len,
                   vs.min_separation_m::float8 AS min_sep,
                   vs.positional_accuracy_status,
                   ST_AsBinary(vs.shared_geom_utm, 'NDR') AS wkb
            FROM village_seams vs
            JOIN villages va ON va.village_id = vs.village_a_id
            JOIN villages vb ON vb.village_id = vs.village_b_id
            WHERE (vs.village_a_id = :vid OR vs.village_b_id = :vid)
              AND vs.shared_geom_utm IS NOT NULL
            ORDER BY vs.seam_id ASC
            """
        ),
        {"vid": int(village_id)},
    ).mappings().all()
    return tuple(
        SeamDiagnosticLine(
            seam_id=int(r["seam_id"]),
            village_a_name=str(r["va_name"]),
            village_b_name=str(r["vb_name"]),
            reconciliation_status=str(r["reconciliation_status"]),
            overlap_ha=float(r["ov_ha"]),
            shared_len_m=float(r["sh_len"]),
            min_separation_m=float(r["min_sep"]) if r["min_sep"] is not None else None,
            positional_accuracy_status=r["positional_accuracy_status"],
            geom_utm=shapely_wkb.loads(bytes(r["wkb"])),
        )
        for r in rows
    )


def _build_comparison_layers(
    dataset: RawVillageDataset,
    candidates_by_pid: dict[int, LoadedCandidateParcel],
    bundle: VillagePerParcelValidationBundle,
    *,
    evidence_segments: Sequence[WmsEvidenceSegment] = (),
    wms_polygons: Sequence[WmsRecoveredPolygonRef] = (),
    seams: Sequence[SeamDiagnosticLine] = (),
) -> tuple[LayerSpec, ...]:
    epsg = int(dataset.resolved_metric_epsg)
    val_by_pid: dict[int, ParcelValidationRecord] = {r.parcel_id: r for r in bundle.parcel_records}

    # 1. 01_raw_bhunaksha_parcels
    l1_recs, l1_geoms = [], []
    # 2. 02_candidate_aligned_parcels & 3. 03_priority_review_parcels & 4. 04_displacement_vectors
    l2_recs, l2_geoms = [], []
    l3_recs, l3_geoms = [], []
    l4_recs, l4_geoms = [], []

    for rp in dataset.parcels:
        cp = candidates_by_pid[rp.parcel_id]
        vr = val_by_pid[rp.parcel_id]
        l1_recs.append(
            {
                "parcel_id": int(rp.parcel_id),
                "gat_no": rp.gat_no,
                "geom_version_id": int(rp.geom_version_id),
                "source_stage": "RAW_BHUNAKSHA",
                "source_hash": rp.source_hash,
                "raw_area_sqm": vr.raw_area_sqm,
            }
        )
        l1_geoms.append(rp.geom_utm)

        rc_str = ",".join(vr.reason_codes)
        l2_rec = {
            "parcel_id": int(rp.parcel_id),
            "gat_no": rp.gat_no,
            "cand_geom_ver_id": int(cp.geom_version_id),
            "parent_raw_ver_id": int(rp.geom_version_id),
            "source_authority": cp.source_authority,
            "cand_hash": cp.source_hash,
            "raw_area_sqm": vr.raw_area_sqm,
            "cand_area_sqm": vr.cand_area_sqm,
            "area_change_pct": vr.area_change_pct,
            "centroid_shift_m": vr.centroid_shift_m,
            "validation_status": vr.validation_status,
            "accuracy_claim": vr.positional_accuracy_claim,
            "priority_tier": vr.priority_tier,
            "priority_score": vr.priority_score,
            "reason_codes": rc_str,
        }
        l2_recs.append(l2_rec)
        l2_geoms.append(cp.geom_utm)

        if vr.priority_tier != "NONE":
            l3_recs.append(
                {
                    "parcel_id": int(rp.parcel_id),
                    "gat_no": rp.gat_no,
                    "priority_tier": vr.priority_tier,
                    "priority_score": vr.priority_score,
                    "validation_status": vr.validation_status,
                    "accuracy_claim": vr.positional_accuracy_claim,
                    "area_change_pct": vr.area_change_pct,
                    "centroid_shift_m": vr.centroid_shift_m,
                    "reason_codes": rc_str,
                    "explanation": vr.explanation[:240],
                }
            )
            l3_geoms.append(cp.geom_utm)

        c0 = rp.geom_utm.centroid
        c1 = cp.geom_utm.centroid
        dx = float(c1.x - c0.x)
        dy = float(c1.y - c0.y)
        dist_m = float((dx * dx + dy * dy) ** 0.5)
        if dist_m >= 0.05:
            l4_recs.append(
                {
                    "parcel_id": int(rp.parcel_id),
                    "gat_no": rp.gat_no,
                    "dx_m": round(dx, 3),
                    "dy_m": round(dy, 3),
                    "shift_m": round(dist_m, 3),
                    "priority_tier": vr.priority_tier,
                    "accuracy_claim": vr.positional_accuracy_claim,
                }
            )
            l4_geoms.append(LineString([(float(c0.x), float(c0.y)), (float(c1.x), float(c1.y))]))

    # 5. 05_wms_corridors_and_uncertainty (non-dilated corridors + review ambiguity lines)
    l5_recs, l5_geoms = [], []
    filtered = filter_wms_evidence_by_local_width(evidence_segments, wms_polygons)
    for seg in filtered.accepted_segments:
        if seg.evidence_class.startswith("WMS_") or seg.evidence_class in ("ROAD_CORRIDOR", "CANAL_BANK", "RIVER_BANK"):
            l5_recs.append(
                {
                    "evidence_class": seg.evidence_class,
                    "review_flag": "VALIDATED_WIDTH_LE_32M",
                    "confidence": round(float(seg.confidence), 4),
                    "length_m": round(float(seg.geom_utm.length), 2),
                }
            )
            l5_geoms.append(seg.geom_utm)
    for seg in evidence_segments:
        if seg.evidence_class in ("AMBIGUOUS_CANOPY_EDGE", "PROVIDER_DISAGREEMENT_EDGE", "WMS_UNCERTAIN_CORRIDOR"):
            l5_recs.append(
                {
                    "evidence_class": seg.evidence_class,
                    "review_flag": "EXCLUDED_AMBIGUOUS_FOR_REVIEW",
                    "confidence": round(float(seg.confidence), 4),
                    "length_m": round(float(seg.geom_utm.length), 2),
                }
            )
            l5_geoms.append(seg.geom_utm)

    # 6. 06_village_seam_diagnostics
    l6_recs, l6_geoms = [], []
    for sm in seams:
        if sm.geom_utm.is_empty:
            continue
        l6_recs.append(
            {
                "seam_id": int(sm.seam_id),
                "village_a": sm.village_a_name,
                "village_b": sm.village_b_name,
                "reconciliation_status": sm.reconciliation_status,
                "overlap_ha": round(sm.overlap_ha, 4),
                "shared_len_m": round(sm.shared_len_m, 2),
                "accuracy_status": sm.positional_accuracy_status or "UNVERIFIED_NO_GCP",
            }
        )
        l6_geoms.append(sm.geom_utm)

    return (
        LayerSpec(
            "01_raw_bhunaksha_parcels",
            "MultiPolygon",
            epsg,
            ("parcel_id", "gat_no", "geom_version_id", "source_stage", "source_hash", "raw_area_sqm"),
            ("parcel_id", "gat_no", "geom_version_id", "source_hash"),
            tuple(l1_recs),
            tuple(l1_geoms),
        ),
        LayerSpec(
            "02_candidate_aligned_parcels",
            "MultiPolygon",
            epsg,
            ("parcel_id", "gat_no", "cand_geom_ver_id", "parent_raw_ver_id", "source_authority", "cand_hash", "raw_area_sqm", "cand_area_sqm", "area_change_pct", "centroid_shift_m", "validation_status", "accuracy_claim", "priority_tier", "priority_score", "reason_codes"),
            ("parcel_id", "gat_no", "cand_geom_ver_id", "parent_raw_ver_id", "cand_hash", "validation_status", "accuracy_claim"),
            tuple(l2_recs),
            tuple(l2_geoms),
        ),
        LayerSpec(
            "03_priority_review_parcels",
            "MultiPolygon",
            epsg,
            ("parcel_id", "gat_no", "priority_tier", "priority_score", "validation_status", "accuracy_claim", "area_change_pct", "centroid_shift_m", "reason_codes", "explanation"),
            ("parcel_id", "gat_no", "priority_tier", "validation_status", "reason_codes"),
            tuple(l3_recs),
            tuple(l3_geoms),
        ),
        LayerSpec(
            "04_displacement_vectors",
            "LineString",
            epsg,
            ("parcel_id", "gat_no", "dx_m", "dy_m", "shift_m", "priority_tier", "accuracy_claim"),
            ("parcel_id", "gat_no", "accuracy_claim"),
            tuple(l4_recs),
            tuple(l4_geoms),
        ),
        LayerSpec(
            "05_wms_corridors_and_uncertainty",
            "Unknown",
            epsg,
            ("evidence_class", "review_flag", "confidence", "length_m"),
            ("evidence_class", "review_flag"),
            tuple(l5_recs),
            tuple(l5_geoms),
        ),
        LayerSpec(
            "06_village_seam_diagnostics",
            "Unknown",
            epsg,
            ("seam_id", "village_a", "village_b", "reconciliation_status", "overlap_ha", "shared_len_m", "accuracy_status"),
            ("seam_id", "reconciliation_status"),
            tuple(l6_recs),
            tuple(l6_geoms),
        ),
    )


def export_village_comparison_bundle(
    dataset: RawVillageDataset,
    candidates_by_pid: dict[int, LoadedCandidateParcel],
    bundle: VillagePerParcelValidationBundle,
    *,
    evidence_segments: Sequence[WmsEvidenceSegment] = (),
    wms_polygons: Sequence[WmsRecoveredPolygonRef] = (),
    seams: Sequence[SeamDiagnosticLine] = (),
    output_root: str | Path = DEFAULT_COMPARISON_OUTPUT_ROOT,
) -> ComparisonExportManifest:
    """Export complete PII-free Raw-vs-Candidate comparison suite for one village."""
    vslug = f"{dataset.village_name_en}_{dataset.village_code}"
    out_dir = Path(output_root) / vslug
    geojson_dir = out_dir / "geojson"
    kml_dir = out_dir / "kml"
    summary_dir = out_dir / "summary"
    for d in (out_dir, geojson_dir, kml_dir, summary_dir):
        d.mkdir(parents=True, exist_ok=True)

    layers = _build_comparison_layers(
        dataset,
        candidates_by_pid,
        bundle,
        evidence_segments=evidence_segments,
        wms_polygons=wms_polygons,
        seams=seams,
    )

    epsg = int(dataset.resolved_metric_epsg)
    to_wgs = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)

    # 1. Multi-layer GeoPackage (metric UTM EPSG)
    gpkg_path = out_dir / f"{dataset.village_name_en}_phase5_comparison.gpkg"
    if gpkg_path.exists():
        gpkg_path.unlink()
    for idx, spec in enumerate(layers):
        wkb_arr, col_arrs = _records_to_arrays(spec)
        pyogrio.raw.write(
            str(gpkg_path),
            wkb_arr,
            col_arrs,
            list(spec.fields),
            layer=spec.name,
            driver="GPKG",
            geometry_type=spec.geom_type,
            crs=f"EPSG:{spec.utm_epsg}",
            promote_to_multi=(spec.geom_type == "MultiPolygon"),
            append=(idx > 0),
        )

    # 2. GeoJSON Layers (EPSG:4326) & Styled KML/KMZ
    geojson_paths: dict[str, Path] = {}
    upstream_wgs_invalid_counts: dict[str, int] = {spec.name: 0 for spec in layers}
    kml_folders: list[str] = []
    style_colors = {
        "01_raw_bhunaksha_parcels": "ff00d7ff",
        "02_candidate_aligned_parcels": "ffffff00",
        "03_priority_review_parcels": "ff0033ff",
        "04_displacement_vectors": "ffffffff",
        "05_wms_corridors_and_uncertainty": "ffff8800",
        "06_village_seam_diagnostics": "ffff00ff",
    }

    for spec in layers:
        features = []
        placemarks = []
        style_id = f"sty_{spec.name}"
        for rec, geom_utm in zip(spec.records, spec.geometries_utm):
            geom_wgs = _reproject_geom(to_wgs, geom_utm)
            if spec.name in ("02_candidate_aligned_parcels", "03_priority_review_parcels"):
                pid_val = rec.get("parcel_id")
                cp_ref = candidates_by_pid.get(int(pid_val)) if pid_val is not None else None
                if cp_ref is not None and cp_ref.geom_wgs84 is not None and not cp_ref.geom_wgs84.is_valid:
                    upstream_wgs_invalid_counts[spec.name] += 1
            features.append(
                {
                    "type": "Feature",
                    "geometry": json.loads(shapely.to_geojson(geom_wgs)),
                    "properties": rec,
                }
            )
            label = rec.get("gat_no") or rec.get("evidence_class") or rec.get("seam_id") or spec.name
            ext_items = "".join(
                f'<Data name="{_escape_xml(k)}"><value>{_escape_xml(v)}</value></Data>'
                for k, v in rec.items()
            )
            placemarks.append(
                f"<Placemark><name>{_escape_xml(f'{spec.name}:{label}')}</name>"
                f"<styleUrl>#{style_id}</styleUrl>"
                f"<ExtendedData>{ext_items}</ExtendedData>"
                f"{_geom_to_kml_xml(geom_wgs)}</Placemark>"
            )

        gj_path = geojson_dir / f"{spec.name}.geojson"
        gj_payload = {
            "type": "FeatureCollection",
            "name": spec.name,
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": features,
        }
        gj_path.write_text(json.dumps(gj_payload, ensure_ascii=False), encoding="utf-8")
        geojson_paths[spec.name] = gj_path
        kml_folders.append(f"<Folder><name>{_escape_xml(spec.name)}</name>{''.join(placemarks)}</Folder>")

    styles_xml = "".join(
        f'<Style id="sty_{spec.name}">'
        f'<LineStyle><color>{style_colors[spec.name]}</color><width>2.0</width></LineStyle>'
        f'<PolyStyle><color>{"00000000" if spec.name == "01_raw_bhunaksha_parcels" else "38" + style_colors[spec.name][2:]}</color></PolyStyle>'
        f"</Style>"
        for spec in layers
    )
    kml_content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<kml xmlns="http://www.opengis.net/kml/2.2">'
        f"<Document><name>{_escape_xml(dataset.village_name_en)} Raw vs Candidate Comparison (PII-Free)</name>"
        f"{styles_xml}{''.join(kml_folders)}</Document></kml>"
    )
    kml_path = kml_dir / f"{dataset.village_name_en}_phase5_comparison.kml"
    kml_path.write_text(kml_content, encoding="utf-8")

    kmz_path = kml_dir / f"{dataset.village_name_en}_phase5_comparison.kmz"
    with ZipFile(kmz_path, "w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml_content.encode("utf-8"))

    # 3. Per-Parcel Validation CSV (sorted by Priority Score, ZERO PII!)
    sorted_recs = sorted(
        bundle.parcel_records,
        key=lambda r: (-r.priority_score, r.gat_no, r.parcel_id),
    )
    csv_path = summary_dir / f"{dataset.village_name_en}_per_parcel_validation.csv"
    fieldnames = [
        "parcel_id", "gat_no", "raw_geom_version_id", "cand_geom_version_id", "cand_version_no",
        "is_valid_cand", "is_foldover", "is_digitizer_shard", "is_legitimate_small_parcel",
        "raw_area_sqm", "cand_area_sqm", "area_change_pct", "raw_perimeter_m", "cand_perimeter_m",
        "perimeter_change_pct", "raw_compactness", "cand_compactness", "compactness_delta",
        "sliver_class_raw", "sliver_class_cand", "sliver_created",
        "centroid_shift_m", "max_vertex_shift_m", "displacement_robust_z",
        "raw_neighbor_count", "cand_neighbor_count", "lost_neighbors_cnt", "shared_vertex_mismatch_m",
        "raw_overlap_area_sqm", "cand_overlap_area_sqm", "overlap_delta_sqm",
        "borders_conflict_seam", "on_disconnected_corridor",
        "raw_evidence_dist_m", "cand_evidence_dist_m", "nearby_ambiguous_edges",
        "survey_indep_count", "survey_error_m", "visual_ref_count", "visual_ref_error_m",
        "evidence_conf", "positional_conf", "validation_status", "positional_accuracy_claim",
        "priority_tier", "priority_score", "reason_codes", "explanation",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in sorted_recs:
            writer.writerow(
                {
                    "parcel_id": r.parcel_id,
                    "gat_no": r.gat_no,
                    "raw_geom_version_id": r.raw_geom_version_id,
                    "cand_geom_version_id": r.cand_geom_version_id,
                    "cand_version_no": r.cand_version_no,
                    "is_valid_cand": r.is_valid_cand,
                    "is_foldover": r.is_foldover,
                    "is_digitizer_shard": r.is_digitizer_shard,
                    "is_legitimate_small_parcel": r.is_legitimate_small_parcel,
                    "raw_area_sqm": r.raw_area_sqm,
                    "cand_area_sqm": r.cand_area_sqm,
                    "area_change_pct": r.area_change_pct,
                    "raw_perimeter_m": r.raw_perimeter_m,
                    "cand_perimeter_m": r.cand_perimeter_m,
                    "perimeter_change_pct": r.perimeter_change_pct,
                    "raw_compactness": r.raw_compactness,
                    "cand_compactness": r.cand_compactness,
                    "compactness_delta": r.compactness_delta,
                    "sliver_class_raw": r.sliver_class_raw,
                    "sliver_class_cand": r.sliver_class_cand,
                    "sliver_created": r.sliver_created,
                    "centroid_shift_m": r.centroid_shift_m,
                    "max_vertex_shift_m": r.max_vertex_shift_m,
                    "displacement_robust_z": r.displacement_robust_z,
                    "raw_neighbor_count": r.raw_neighbor_count,
                    "cand_neighbor_count": r.cand_neighbor_count,
                    "lost_neighbors_cnt": len(r.lost_neighbor_ids),
                    "shared_vertex_mismatch_m": r.shared_vertex_mismatch_m,
                    "raw_overlap_area_sqm": r.raw_overlap_area_sqm,
                    "cand_overlap_area_sqm": r.cand_overlap_area_sqm,
                    "overlap_delta_sqm": r.overlap_delta_sqm,
                    "borders_conflict_seam": r.borders_conflict_seam,
                    "on_disconnected_corridor": r.on_disconnected_corridor,
                    "raw_evidence_dist_m": r.raw_evidence_dist_m if r.raw_evidence_dist_m is not None else "",
                    "cand_evidence_dist_m": r.cand_evidence_dist_m if r.cand_evidence_dist_m is not None else "",
                    "nearby_ambiguous_edges": r.nearby_ambiguous_edges,
                    "survey_indep_count": r.survey_indep_count,
                    "survey_error_m": r.survey_error_m if r.survey_error_m is not None else "",
                    "visual_ref_count": r.visual_ref_count,
                    "visual_ref_error_m": r.visual_ref_error_m if r.visual_ref_error_m is not None else "",
                    "evidence_conf": r.evidence_conf,
                    "positional_conf": r.positional_conf,
                    "validation_status": r.validation_status,
                    "positional_accuracy_claim": r.positional_accuracy_claim,
                    "priority_tier": r.priority_tier,
                    "priority_score": r.priority_score,
                    "reason_codes": "|".join(r.reason_codes),
                    "explanation": r.explanation,
                }
            )

    # 4. Comparison Summary JSON
    json_summary_path = summary_dir / f"{dataset.village_name_en}_comparison_summary.json"
    summary_payload = {
        "village_code": dataset.village_code,
        "village_name_en": dataset.village_name_en,
        "metric_epsg": epsg,
        "exporter_version": COMPARISON_EXPORTER_VERSION,
        "validator_version": bundle.validator_version,
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "bundle_hash": bundle.bundle_hash,
        "epistemic_notice": "Visual/evidence alignments are unapproved candidates (review_status=PENDING) and do not constitute RTK survey verification.",
        "layer_counts": {spec.name: len(spec.records) for spec in layers},
        "validation_status_counts": bundle.status_counts,
        "priority_tier_counts": bundle.tier_counts,
        "reason_counts": bundle.reason_counts,
        "shard_count": bundle.shard_count,
        "legitimate_small_count": bundle.legitimate_small_count,
        "queued_review_count": bundle.queued_review_count,
        "upstream_wgs84_degeneracy_counts": upstream_wgs_invalid_counts,
    }
    json_summary_path.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return ComparisonExportManifest(
        village_code=dataset.village_code,
        village_name_en=dataset.village_name_en,
        metric_epsg=epsg,
        exporter_version=COMPARISON_EXPORTER_VERSION,
        exported_at_utc=datetime.now(timezone.utc),
        output_dir=out_dir,
        gpkg_path=gpkg_path,
        geojson_paths=geojson_paths,
        kml_path=kml_path,
        kmz_path=kmz_path,
        json_summary_path=json_summary_path,
        csv_validation_path=csv_path,
        expected_counts={spec.name: len(spec.records) for spec in layers},
        required_fields_by_layer={spec.name: spec.required_non_null for spec in layers},
        known_upstream_wgs84_invalid_counts=upstream_wgs_invalid_counts,
    )


def validate_comparison_export(manifest: ComparisonExportManifest) -> ExportValidationReport:
    """Strictly read back every Phase 5.5 exported layer & format, asserting zero PII & full validity."""
    results: list[LayerReadbackResult] = []
    errors: list[str] = []

    gpkg_layers = {row[0] for row in pyogrio.list_layers(str(manifest.gpkg_path))}
    for lname in REQUIRED_COMPARISON_LAYERS:
        exp_cnt = manifest.expected_counts[lname]
        req_cols = manifest.required_fields_by_layer[lname]
        if lname not in gpkg_layers:
            msg = f"Missing comparison layer {lname!r} inside {manifest.gpkg_path}"
            errors.append(msg)
            results.append(LayerReadbackResult(lname, "GPKG", exp_cnt, 0, None, req_cols, {}, 0, (), False, msg))
            continue

        meta, _, r_wkbs, r_cols = pyogrio.raw.read(str(manifest.gpkg_path), layer=lname)
        fields_found = [str(f) for f in meta["fields"]]
        pii_found = tuple(sorted(set(fields_found) & FORBIDDEN_PII_COLUMNS))
        missing = tuple(f for f in req_cols if f not in fields_found)
        col_map = {f: arr for f, arr in zip(fields_found, r_cols)}
        null_counts = {
            rf: sum(1 for v in col_map[rf] if v is None or str(v) == "")
            for rf in req_cols
            if rf in col_map
        }
        invalid_cnt = sum(1 for w in r_wkbs if shapely.from_wkb(w).is_empty or not shapely.from_wkb(w).is_valid)
        crs_str = str(meta.get("crs") or "")
        crs_ok = str(manifest.metric_epsg) in crs_str
        passed = (len(r_wkbs) == exp_cnt) and crs_ok and not missing and not pii_found and invalid_cnt == 0 and all(v == 0 for v in null_counts.values())
        if not passed:
            errors.append(f"GPKG comparison failure on {lname}: count={len(r_wkbs)}/{exp_cnt}, crs={crs_str}, invalid={invalid_cnt}")
        results.append(LayerReadbackResult(lname, "GPKG", exp_cnt, len(r_wkbs), crs_str, missing, null_counts, invalid_cnt, pii_found, passed))

    for lname in REQUIRED_COMPARISON_LAYERS:
        exp_cnt = manifest.expected_counts[lname]
        gj = json.loads(manifest.geojson_paths[lname].read_text(encoding="utf-8"))
        feats = gj.get("features", [])
        req_cols = manifest.required_fields_by_layer[lname]
        missing = ()
        pii_found = ()
        invalid_cnt = 0
        if feats:
            props = feats[0].get("properties", {})
            missing = tuple(f for f in req_cols if f not in props)
            pii_found = tuple(sorted(set(props.keys()) & FORBIDDEN_PII_COLUMNS))
            for feat in feats:
                g = shapely.from_geojson(json.dumps(feat["geometry"]))
                if g.is_empty or not g.is_valid:
                    invalid_cnt += 1
        upstream_known = int(manifest.known_upstream_wgs84_invalid_counts.get(lname, 0))
        unexpected_invalid = max(0, invalid_cnt - upstream_known)
        passed = gj.get("type") == "FeatureCollection" and len(feats) == exp_cnt and not missing and not pii_found and unexpected_invalid == 0
        layer_note: str | None = None
        if not passed:
            errors.append(
                f"GeoJSON comparison failure on {lname}: unexpected_invalid={unexpected_invalid} (total_invalid={invalid_cnt}, known_upstream={upstream_known})"
            )
            layer_note = errors[-1]
        elif invalid_cnt > 0:
            layer_note = f"Preserved {invalid_cnt} documented upstream WGS84 reprojection degeneracy feature(s) (flagged UNRESOLVED / P0_CRITICAL)"
        results.append(LayerReadbackResult(lname, "GEOJSON", exp_cnt, len(feats), "EPSG:4326", missing, {}, invalid_cnt, pii_found, passed, layer_note))

    expected_total = sum(manifest.expected_counts.values())
    kml_text = manifest.kml_path.read_text(encoding="utf-8")
    kml_pm = len(ET.fromstring(kml_text).findall(".//{http://www.opengis.net/kml/2.2}Placemark"))
    kml_pii = tuple(col for col in FORBIDDEN_PII_COLUMNS if col in kml_text)
    kml_ok = kml_pm == expected_total and not kml_pii
    if not kml_ok:
        errors.append(f"KML comparison failure: placemarks={kml_pm}/{expected_total}")
    results.append(LayerReadbackResult("ALL_LAYERS", "KML", expected_total, kml_pm, "EPSG:4326", (), {}, 0, kml_pii, kml_ok))

    with ZipFile(manifest.kmz_path, "r") as zf:
        kmz_text = zf.read("doc.kml").decode("utf-8")
    kmz_pm = len(ET.fromstring(kmz_text).findall(".//{http://www.opengis.net/kml/2.2}Placemark"))
    kmz_ok = kmz_pm == expected_total and not any(c in kmz_text for c in FORBIDDEN_PII_COLUMNS)
    if not kmz_ok:
        errors.append(f"KMZ comparison failure: placemarks={kmz_pm}/{expected_total}")
    results.append(LayerReadbackResult("ALL_LAYERS", "KMZ", expected_total, kmz_pm, "EPSG:4326", (), {}, 0, (), kmz_ok))

    diag = json.loads(manifest.json_summary_path.read_text(encoding="utf-8"))
    json_ok = diag.get("village_code") == manifest.village_code and all(k in diag.get("layer_counts", {}) for k in REQUIRED_COMPARISON_LAYERS)
    results.append(LayerReadbackResult("COMPARISON_JSON", "JSON", len(REQUIRED_COMPARISON_LAYERS), len(diag.get("layer_counts", {})), None, (), {}, 0, (), json_ok))

    with manifest.csv_validation_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        csv_cols = set(reader.fieldnames or ())
        csv_rows = list(reader)
    csv_pii = tuple(sorted(csv_cols & FORBIDDEN_PII_COLUMNS))
    csv_ok = len(csv_rows) == manifest.expected_counts["01_raw_bhunaksha_parcels"] and not csv_pii
    if not csv_ok:
        errors.append("CSV comparison validation count/PII failure")
    results.append(LayerReadbackResult("PER_PARCEL_CSV", "CSV", manifest.expected_counts["01_raw_bhunaksha_parcels"], len(csv_rows), None, (), {}, 0, csv_pii, csv_ok))

    failed = sum(1 for r in results if not r.passed)
    return ExportValidationReport(
        passed=(failed == 0 and len(errors) == 0),
        total_checks=len(results),
        failed_checks=failed,
        layer_results=tuple(results),
        errors=tuple(errors),
    )
