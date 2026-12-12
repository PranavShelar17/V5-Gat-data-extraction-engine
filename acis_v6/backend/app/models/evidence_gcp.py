"""Ground control points, imagery sources, and multi-source boundary evidence tables."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class GroundControlPoint(Base):
    __tablename__ = "ground_control_points"
    __table_args__ = (
        CheckConstraint(
            "source IN ('RTK_GNSS', 'SURVEY_RECORD', 'OSM_INTERSECTION', 'QGIS_PIN', 'BENCHMARK_KMZ')",
            name="gcp_source_valid",
        ),
        CheckConstraint("split_role IN ('FIT', 'VALIDATE', 'AUDIT')", name="gcp_split_role_valid"),
        CheckConstraint("constraint_tier IN ('HARD', 'SOFT')", name="gcp_tier_valid"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="gcp_confidence_range"),
        Index("ix_gcp_village_split", "village_id", "split_role"),
    )

    gcp_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    orig_pt_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="POINT", srid=32643, spatial_index=True), nullable=False
    )
    target_pt_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="POINT", srid=32643, spatial_index=True), nullable=False
    )
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    horizontal_accuracy_m: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    split_role: Mapped[str] = mapped_column(String(20), nullable=False)
    constraint_tier: Mapped[str] = mapped_column(String(10), nullable=False, default="SOFT")
    collected_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ImagerySource(Base):
    __tablename__ = "imagery_sources"

    imagery_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    acquisition_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    zoom_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resolution_m: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    footprint_wgs84: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="POLYGON", srid=4326, spatial_index=True), nullable=True
    )
    tile_uri: Mapped[str] = mapped_column(Text, nullable=False)
    registration_residual_m: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BoundaryEvidence(Base):
    __tablename__ = "boundary_evidence"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="evidence_confidence_range"),
        Index("ix_boundary_evidence_village_id", "village_id"),
    )

    evidence_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    imagery_id: Mapped[int | None] = mapped_column(
        ForeignKey("imagery_sources.imagery_id", ondelete="SET NULL"), nullable=True
    )
    evidence_class: Mapped[str] = mapped_column(String(40), nullable=False)
    geom_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="LINESTRING", srid=32643, spatial_index=True), nullable=False
    )
    persistence_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(60), nullable=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
