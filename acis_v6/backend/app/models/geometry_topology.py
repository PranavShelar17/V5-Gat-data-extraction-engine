"""Versioned geometry lifecycle and shared planar topology tables."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import uuid

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class ParcelGeometryVersion(Base):
    """Immutable geometry stage snapshots preserving RAW_BHUNAKSHA lineage."""

    __tablename__ = "parcel_geometry_versions"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('RAW_BHUNAKSHA', 'WMS_RECOVERED', 'PLANAR_RAW', 'CANDIDATE_ALIGNED', "
            "'TOPOLOGY_CORRECTED', 'SEAM_RECONCILED', 'HUMAN_APPROVED')",
            name="geom_stage_valid",
        ),
        CheckConstraint(
            "source_authority IN ('AUTHORITATIVE_VECTOR', 'RASTER_RECOVERED', 'MANUAL_BENCHMARK', 'RTK_SURVEY', 'AI_ALIGNED')",
            name="source_authority_valid",
        ),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        UniqueConstraint("parcel_id", "stage", "version_no", name="uq_geom_parcel_stage_ver"),
        Index(
            "ix_geom_versions_current_wgs84",
            "geom_wgs84",
            postgresql_using="gist",
            postgresql_where=text("is_current = true"),
        ),
        Index(
            "ix_geom_versions_current_utm",
            "geom_utm",
            postgresql_using="gist",
            postgresql_where=text("is_current = true"),
        ),
        Index("ix_geom_versions_parcel_stage", "parcel_id", "stage"),
    )

    geom_version_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    parcel_id: Mapped[int] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="RESTRICT"), nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.job_id", ondelete="SET NULL"), nullable=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_batches.batch_id", ondelete="SET NULL"), nullable=True
    )

    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    geom_wgs84: Mapped[object] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326, spatial_index=True), nullable=False
    )
    geom_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=32643, spatial_index=True), nullable=False
    )

    source_dataset: Mapped[str] = mapped_column(String(160), nullable=False)
    source_feature_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_crs_original: Mapped[str] = mapped_column(String(60), nullable=False)
    target_utm_epsg: Mapped[int] = mapped_column(Integer, nullable=False, default=32643)

    algorithm_version: Mapped[str | None] = mapped_column(String(60), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(60), nullable=True)

    area_sqm: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    area_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)
    is_valid_geom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    validity_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    source_authority: Mapped[str] = mapped_column(String(40), nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNVALIDATED")
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    parcel: Mapped["Parcel"] = relationship(back_populates="geometry_versions")


class PlanarVertex(Base):
    __tablename__ = "planar_vertices"
    __table_args__ = (
        Index("ix_planar_vertices_village_tag", "village_id", "version_tag"),
        Index("ix_planar_vertices_graph_run_id", "graph_run_id"),
        Index(
            "uq_planar_vertices_run_coord",
            "graph_run_id",
            "coord_key",
            unique=True,
            postgresql_where=text("graph_run_id IS NOT NULL AND coord_key IS NOT NULL"),
        ),
    )

    vertex_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    seam_id: Mapped[int | None] = mapped_column(
        ForeignKey("village_seams.seam_id", ondelete="SET NULL"), nullable=True
    )
    graph_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=True
    )
    coord_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version_tag: Mapped[str] = mapped_column(String(50), nullable=False)
    orig_pt_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="POINT", srid=32643, spatial_index=True), nullable=False
    )
    curr_pt_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="POINT", srid=32643, spatial_index=True), nullable=False
    )
    degree: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    is_junction: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_seam_vertex: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    incident_parcel_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_high_degree_suspect: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class PlanarEdge(Base):
    __tablename__ = "planar_edges"
    __table_args__ = (
        CheckConstraint(
            "edge_type IN ('PARCEL_BOUNDARY', 'ROAD_EDGE', 'CANAL_EDGE', 'VILLAGE_SEAM')",
            name="planar_edge_type_valid",
        ),
        Index("ix_planar_edges_village_id", "village_id"),
        Index("ix_planar_edges_graph_run_id", "graph_run_id"),
        Index(
            "uq_planar_edges_run_hash",
            "graph_run_id",
            "start_vertex_id",
            "end_vertex_id",
            "edge_hash",
            unique=True,
            postgresql_where=text("graph_run_id IS NOT NULL AND edge_hash IS NOT NULL"),
        ),
    )

    edge_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    graph_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=True
    )
    start_vertex_id: Mapped[int] = mapped_column(
        ForeignKey("planar_vertices.vertex_id", ondelete="CASCADE"), nullable=False
    )
    end_vertex_id: Mapped[int] = mapped_column(
        ForeignKey("planar_vertices.vertex_id", ondelete="CASCADE"), nullable=False
    )
    left_parcel_id: Mapped[int | None] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="SET NULL"), nullable=True)
    right_parcel_id: Mapped[int | None] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="SET NULL"), nullable=True)
    edge_type: Mapped[str] = mapped_column(String(30), nullable=False, default="PARCEL_BOUNDARY")
    edge_length_m: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    edge_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_shared: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_dangling: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_short_suspect: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    boundary_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    component_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_provenance_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    geom_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="LINESTRING", srid=32643, spatial_index=True), nullable=False
    )
