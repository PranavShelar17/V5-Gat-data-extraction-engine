"""Module 1 — Raw Geometry Management Engine (ACIS V6 Phase 4.2).

Strict Engineering Guarantees:
- Reads authoritative RAW_BHUNAKSHA geometries from PostGIS strictly read-only.
- Never overwrites, repairs, snaps, or moves original RAW_BHUNAKSHA coordinates.
- Verifies geometry lineage hashes (SHA-256 WKB) on every loaded parcel.
- Resolves an appropriate metric projected UTM CRS dynamically (never hardcodes EPSG:32643).
- Produces immutable detached processing copies linking back to exact source version IDs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import uuid

from pyproj import Transformer
import shapely
from shapely import wkb as shapely_wkb
from shapely.geometry.base import BaseGeometry
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.gis.precision import resolve_utm_epsg

RAW_GEOMETRY_ALGORITHM_VERSION = "v6_raw_geom_1.0"


class RawLineageHashError(ValueError):
    """Raised if stored PostGIS WKB geometry no longer matches recorded source_hash."""


class RawGeometryTypeError(ValueError):
    """Raised if an unexpected non-polygonal geometry appears in parcel storage."""


@dataclass(frozen=True)
class ProcessingGeometryCopy:
    """Detached, traceable versioned processing copy for downstream Phase 4 analysis."""

    copy_id: uuid.UUID
    parcel_id: int
    village_id: int
    parent_geom_version_id: int
    source_hash: str
    stage_label: str
    algorithm_version: str
    metric_epsg: int
    created_at_utc: datetime
    geom_wgs84: BaseGeometry
    geom_utm: BaseGeometry


@dataclass(frozen=True)
class RawParcelContext:
    """Immutable RAW_BHUNAKSHA parcel context with verified lineage & dynamic UTM CRS."""

    parcel_id: int
    village_id: int
    village_code: str
    village_name_en: str
    village_name_mr: str | None
    giscode: str
    gat_no: str
    parcel_kind: str
    geom_version_id: int
    source_hash: str
    source_dataset: str
    source_feature_id: str | None
    source_crs_original: str
    declared_crs_raw: str | None
    interpreted_crs: str | None
    stored_utm_epsg: int
    resolved_metric_epsg: int
    geom_wgs84: BaseGeometry
    geom_utm: BaseGeometry
    measured_area_sqm: float
    perimeter_m: float
    recorded_area_ha: float | None

    def create_processing_copy(
        self,
        *,
        stage_label: str = "RAW_PROCESSING_COPY",
        algorithm_version: str = RAW_GEOMETRY_ALGORITHM_VERSION,
    ) -> ProcessingGeometryCopy:
        """Create an independent deep-copied Shapely pair traceable to RAW_BHUNAKSHA."""
        return ProcessingGeometryCopy(
            copy_id=uuid.uuid4(),
            parcel_id=self.parcel_id,
            village_id=self.village_id,
            parent_geom_version_id=self.geom_version_id,
            source_hash=self.source_hash,
            stage_label=stage_label,
            algorithm_version=algorithm_version,
            metric_epsg=self.resolved_metric_epsg,
            created_at_utc=datetime.now(timezone.utc),
            geom_wgs84=shapely_wkb.loads(self.geom_wgs84.wkb),
            geom_utm=shapely_wkb.loads(self.geom_utm.wkb),
        )


@dataclass(frozen=True)
class RejectedRawRecord:
    """Traceable source record rejected during ingestion (retained for QA visibility)."""

    rejection_id: int
    batch_id: str
    source_feature_ref: str | None
    village_ref: str | None
    gat_ref: str | None
    reason_code: str
    reason_detail: str
    raw_wkt_excerpt: str | None


@dataclass(frozen=True)
class RawVillageDataset:
    """Complete deterministic raw village snapshot loaded from PostGIS."""

    village_id: int
    village_code: str
    village_name_en: str
    village_name_mr: str | None
    giscode: str
    resolved_metric_epsg: int
    algorithm_version: str
    loaded_at_utc: datetime
    parcels: tuple[RawParcelContext, ...]
    rejected_records: tuple[RejectedRawRecord, ...]
    summary: dict


def build_raw_parcel_context(
    *,
    parcel_id: int,
    village_id: int,
    village_code: str,
    village_name_en: str,
    village_name_mr: str | None,
    giscode: str,
    gat_no: str,
    parcel_kind: str,
    geom_version_id: int,
    source_hash: str,
    source_dataset: str,
    source_feature_id: str | None,
    source_crs_original: str,
    declared_crs_raw: str | None,
    interpreted_crs: str | None,
    stored_utm_epsg: int,
    geom_wgs84: BaseGeometry,
    geom_utm_stored: BaseGeometry | None,
    recorded_area_ha: float | None,
    verify_lineage_hash: bool = True,
) -> RawParcelContext:
    """Validate geometry type, verify WKB SHA-256 lineage, and resolve exact metric UTM."""
    if geom_wgs84.is_empty or geom_wgs84.geom_type not in ("Polygon", "MultiPolygon"):
        raise RawGeometryTypeError(
            f"Parcel {parcel_id} (Gat {gat_no}) has unexpected/empty WGS84 geometry: {geom_wgs84.geom_type}"
        )

    actual_hash = hashlib.sha256(geom_wgs84.wkb).hexdigest()
    if verify_lineage_hash and actual_hash != source_hash:
        raise RawLineageHashError(
            f"Lineage hash mismatch for parcel_id={parcel_id}, geom_version_id={geom_version_id}: "
            f"expected {source_hash}, computed {actual_hash}"
        )

    centroid = geom_wgs84.centroid
    resolved_epsg = resolve_utm_epsg(float(centroid.x), float(centroid.y))

    if geom_utm_stored is not None and int(stored_utm_epsg) == resolved_epsg:
        if geom_utm_stored.is_empty or geom_utm_stored.geom_type not in ("Polygon", "MultiPolygon"):
            raise RawGeometryTypeError(
                f"Parcel {parcel_id} (Gat {gat_no}) has unexpected/empty UTM geometry: {geom_utm_stored.geom_type}"
            )
        metric_geom = geom_utm_stored
    else:
        tr = Transformer.from_crs(4326, resolved_epsg, always_xy=True)
        metric_geom = shapely.transform(geom_wgs84, tr.transform, interleaved=False)

    return RawParcelContext(
        parcel_id=int(parcel_id),
        village_id=int(village_id),
        village_code=str(village_code),
        village_name_en=str(village_name_en),
        village_name_mr=str(village_name_mr) if village_name_mr else None,
        giscode=str(giscode),
        gat_no=str(gat_no),
        parcel_kind=str(parcel_kind),
        geom_version_id=int(geom_version_id),
        source_hash=actual_hash,
        source_dataset=str(source_dataset),
        source_feature_id=str(source_feature_id) if source_feature_id else None,
        source_crs_original=str(source_crs_original),
        declared_crs_raw=declared_crs_raw,
        interpreted_crs=interpreted_crs,
        stored_utm_epsg=int(stored_utm_epsg),
        resolved_metric_epsg=int(resolved_epsg),
        geom_wgs84=geom_wgs84,
        geom_utm=metric_geom,
        measured_area_sqm=float(metric_geom.area),
        perimeter_m=float(metric_geom.length),
        recorded_area_ha=float(recorded_area_ha) if recorded_area_ha is not None else None,
    )


def load_village_rejected_raw_records(
    session: Session,
    *,
    village_name_en: str | None = None,
    village_name_mr: str | None = None,
) -> tuple[RejectedRawRecord, ...]:
    """Load non-PII ingestion rejection diagnostics matching a village reference."""
    refs = [r.strip() for r in (village_name_en, village_name_mr) if r and r.strip()]
    if not refs:
        return ()
    rows = session.execute(
        text(
            """
            SELECT rejection_id, batch_id::text, source_feature_ref, village_ref, gat_ref,
                   reason_code, reason_detail, raw_wkt_excerpt
            FROM ingestion_rejections
            WHERE village_ref = ANY(:refs)
            ORDER BY rejection_id ASC
            """
        ),
        {"refs": refs},
    ).mappings().all()
    return tuple(
        RejectedRawRecord(
            rejection_id=int(r["rejection_id"]),
            batch_id=str(r["batch_id"]),
            source_feature_ref=r["source_feature_ref"],
            village_ref=r["village_ref"],
            gat_ref=r["gat_ref"],
            reason_code=str(r["reason_code"]),
            reason_detail=str(r["reason_detail"]),
            raw_wkt_excerpt=r["raw_wkt_excerpt"],
        )
        for r in rows
    )


def load_village_raw_parcels(
    session: Session,
    *,
    village_code: str | None = None,
    village_name_en: str | None = None,
    village_id: int | None = None,
    expected_stage: str = "RAW_BHUNAKSHA",
    verify_lineage_hash: bool = True,
) -> RawVillageDataset:
    """Read an entire village's raw geometries cleanly without modifying PostGIS state."""
    filters = []
    params: dict[str, object] = {"stage": expected_stage}
    if village_id is not None:
        filters.append("village_id = :vid")
        params["vid"] = int(village_id)
    elif village_code is not None:
        filters.append("TRIM(village_code) = TRIM(:vcode)")
        params["vcode"] = str(village_code)
    elif village_name_en is not None:
        filters.append("LOWER(TRIM(village_name_en)) = LOWER(TRIM(:ven))")
        params["ven"] = str(village_name_en)
    else:
        raise ValueError("Provide one of village_id, village_code, or village_name_en.")

    v_row = session.execute(
        text(
            f"""
            SELECT village_id, village_code, village_name_en, village_name_mr, giscode, utm_epsg
            FROM villages
            WHERE {' AND '.join(filters)}
            """
        ),
        params,
    ).mappings().one_or_none()
    if v_row is None:
        raise LookupError(f"Village not found for filter parameters: {params}")

    vid = int(v_row["village_id"])
    rows = session.execute(
        text(
            """
            SELECT DISTINCT ON (p.parcel_id)
                p.parcel_id,
                p.gat_no,
                p.parcel_kind,
                p.recorded_area_ha,
                pgv.geom_version_id,
                pgv.source_hash,
                pgv.source_dataset,
                pgv.source_feature_id,
                pgv.source_crs_original,
                pgv.target_utm_epsg,
                pgv.metadata_json,
                ST_AsBinary(pgv.geom_wgs84, 'NDR') AS wkb_wgs84,
                ST_AsBinary(pgv.geom_utm, 'NDR') AS wkb_utm
            FROM parcels p
            JOIN parcel_geometry_versions pgv
              ON pgv.parcel_id = p.parcel_id
             AND pgv.stage = :stage
            WHERE p.village_id = :vid AND p.is_active = TRUE
            ORDER BY p.parcel_id ASC, pgv.is_current DESC, pgv.version_no DESC
            """
        ),
        {"vid": vid, "stage": expected_stage},
    ).mappings().all()

    contexts: list[RawParcelContext] = []
    null_rec_area = 0
    geom_types: dict[str, int] = {}
    utm_epsg_counts: dict[int, int] = {}

    for r in rows:
        g_wgs84 = shapely_wkb.loads(bytes(r["wkb_wgs84"]))
        g_utm_stored = shapely_wkb.loads(bytes(r["wkb_utm"])) if r["wkb_utm"] is not None else None
        meta_json = r["metadata_json"] or {}
        rec_ha = float(r["recorded_area_ha"]) if r["recorded_area_ha"] is not None else None
        if rec_ha is None:
            null_rec_area += 1

        ctx = build_raw_parcel_context(
            parcel_id=int(r["parcel_id"]),
            village_id=vid,
            village_code=str(v_row["village_code"]),
            village_name_en=str(v_row["village_name_en"]),
            village_name_mr=v_row["village_name_mr"],
            giscode=str(v_row["giscode"]),
            gat_no=str(r["gat_no"]),
            parcel_kind=str(r["parcel_kind"]),
            geom_version_id=int(r["geom_version_id"]),
            source_hash=str(r["source_hash"]),
            source_dataset=str(r["source_dataset"]),
            source_feature_id=r["source_feature_id"],
            source_crs_original=str(r["source_crs_original"]),
            declared_crs_raw=meta_json.get("declared_crs_raw"),
            interpreted_crs=meta_json.get("interpreted_crs"),
            stored_utm_epsg=int(r["target_utm_epsg"]),
            geom_wgs84=g_wgs84,
            geom_utm_stored=g_utm_stored,
            recorded_area_ha=rec_ha,
            verify_lineage_hash=verify_lineage_hash,
        )
        contexts.append(ctx)
        geom_types[ctx.geom_utm.geom_type] = geom_types.get(ctx.geom_utm.geom_type, 0) + 1
        utm_epsg_counts[ctx.resolved_metric_epsg] = utm_epsg_counts.get(ctx.resolved_metric_epsg, 0) + 1

    rejected = load_village_rejected_raw_records(
        session,
        village_name_en=str(v_row["village_name_en"]),
        village_name_mr=v_row["village_name_mr"],
    )

    dominant_epsg = (
        max(utm_epsg_counts.items(), key=lambda kv: kv[1])[0]
        if utm_epsg_counts
        else int(v_row["utm_epsg"])
    )
    total_measured_ha = sum(c.measured_area_sqm for c in contexts) / 10000.0
    total_recorded_ha = sum(c.recorded_area_ha for c in contexts if c.recorded_area_ha is not None)

    summary = {
        "parcel_count": len(contexts),
        "rejected_count": len(rejected),
        "hash_verified_count": len(contexts) if verify_lineage_hash else 0,
        "null_recorded_area_count": null_rec_area,
        "geometry_types": geom_types,
        "resolved_metric_epsgs": utm_epsg_counts,
        "total_measured_area_ha": round(total_measured_ha, 4),
        "total_recorded_area_ha": round(total_recorded_ha, 4),
    }

    return RawVillageDataset(
        village_id=vid,
        village_code=str(v_row["village_code"]),
        village_name_en=str(v_row["village_name_en"]),
        village_name_mr=v_row["village_name_mr"],
        giscode=str(v_row["giscode"]),
        resolved_metric_epsg=dominant_epsg,
        algorithm_version=RAW_GEOMETRY_ALGORITHM_VERSION,
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(contexts),
        rejected_records=rejected,
        summary=summary,
    )
