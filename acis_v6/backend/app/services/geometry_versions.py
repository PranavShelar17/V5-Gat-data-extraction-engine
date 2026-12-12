"""Geometry version lifecycle service guaranteeing immutability of RAW_BHUNAKSHA."""

from __future__ import annotations

from decimal import Decimal
import uuid

from geoalchemy2.shape import from_shape
from shapely.geometry import MultiPolygon
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.geometry_topology import ParcelGeometryVersion
from app.models.governance import HumanReview

ALLOWED_STAGES = (
    "RAW_BHUNAKSHA",
    "WMS_RECOVERED",
    "PLANAR_RAW",
    "CANDIDATE_ALIGNED",
    "TOPOLOGY_CORRECTED",
    "SEAM_RECONCILED",
    "HUMAN_APPROVED",
)


def create_geometry_version(
    session: Session,
    *,
    parcel_id: int,
    stage: str,
    geom_wgs84: MultiPolygon,
    geom_utm: MultiPolygon,
    source_dataset: str,
    source_feature_id: str | None,
    source_crs_original: str,
    target_utm_epsg: int,
    area_sqm: float,
    source_authority: str,
    source_hash: str,
    batch_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    algorithm_version: str | None = None,
    model_version: str | None = None,
    area_change_pct: float | None = None,
    is_valid_geom: bool = True,
    validation_status: str = "UNVALIDATED",
    approved_review_id: int | None = None,
    metadata_json: dict | None = None,
    idempotent_same_hash: bool = True,
) -> ParcelGeometryVersion:
    """Append a new immutable geometry version row; never overwrites RAW_BHUNAKSHA.

    When idempotent_same_hash=True and an identical (parcel_id, stage, source_hash)
    already exists, returns the existing row without creating duplicate records.
    """
    if stage not in ALLOWED_STAGES:
        raise ValueError(f"Unsupported geometry stage: {stage!r}")

    if idempotent_same_hash:
        existing_same = session.execute(
            select(ParcelGeometryVersion)
            .where(
                ParcelGeometryVersion.parcel_id == parcel_id,
                ParcelGeometryVersion.stage == stage,
                ParcelGeometryVersion.source_hash == source_hash,
            )
            .order_by(ParcelGeometryVersion.version_no.desc())
            .limit(1)
        ).scalar_one_or_none()
        if existing_same is not None:
            return existing_same

    review_status = "PENDING"
    if stage == "HUMAN_APPROVED":
        if approved_review_id is None:
            raise PermissionError(
                "Candidate geometry cannot become HUMAN_APPROVED without a linked HumanReview approval."
            )
        review = session.get(HumanReview, approved_review_id)
        if review is None or review.decision != "APPROVED":
            raise PermissionError(
                "HumanReview record missing or decision != 'APPROVED'; cannot promote to HUMAN_APPROVED."
            )
        review_status = "APPROVED"

    max_ver = session.execute(
        select(ParcelGeometryVersion.version_no)
        .where(
            ParcelGeometryVersion.parcel_id == parcel_id,
            ParcelGeometryVersion.stage == stage,
        )
        .order_by(ParcelGeometryVersion.version_no.desc())
        .limit(1)
    ).scalar_one_or_none()
    next_ver = (int(max_ver) + 1) if max_ver is not None else 1

    # Demote previous current marker without deleting or mutating historical rows
    session.execute(
        update(ParcelGeometryVersion)
        .where(ParcelGeometryVersion.parcel_id == parcel_id, ParcelGeometryVersion.is_current.is_(True))
        .values(is_current=False)
    )

    row = ParcelGeometryVersion(
        parcel_id=parcel_id,
        job_id=job_id,
        batch_id=batch_id,
        stage=stage,
        version_no=next_ver,
        is_current=True,
        geom_wgs84=from_shape(geom_wgs84, srid=4326),
        geom_utm=from_shape(geom_utm, srid=target_utm_epsg),
        source_dataset=source_dataset,
        source_feature_id=source_feature_id,
        source_crs_original=source_crs_original,
        target_utm_epsg=target_utm_epsg,
        algorithm_version=algorithm_version,
        model_version=model_version,
        area_sqm=Decimal(f"{area_sqm:.4f}"),
        area_change_pct=Decimal(f"{area_change_pct:.4f}") if area_change_pct is not None else None,
        is_valid_geom=is_valid_geom,
        source_authority=source_authority,
        source_hash=source_hash,
        validation_status=validation_status,
        review_status=review_status,
        metadata_json=metadata_json,
    )
    session.add(row)
    session.flush()
    return row
