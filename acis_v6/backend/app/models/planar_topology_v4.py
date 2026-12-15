"""Phase 4 additive PostGIS models for shared planar topology, quality, and seam analytics."""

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
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class PlanarGraphRun(Base):
    """Deterministic processing run registry for NO-MOVE Phase 4 topology extractions."""

    __tablename__ = "planar_graph_runs"
    __table_args__ = (
        CheckConstraint("run_scope IN ('VILLAGE', 'TALUKA_SEAMS')", name="planar_run_scope_valid"),
        CheckConstraint(
            "source_stage IN ('RAW_BHUNAKSHA', 'PLANAR_RAW', 'CANDIDATE_ALIGNED')",
            name="planar_run_source_stage_valid",
        ),
        CheckConstraint("snap_tolerance_m >= 0.0", name="planar_run_snap_non_neg"),
        CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'FAILED')", name="planar_run_status_valid"),
        Index(
            "uq_planar_runs_idempotent_village",
            "village_id",
            "run_scope",
            "source_stage",
            "algorithm_version",
            "run_hash",
            unique=True,
            postgresql_where=text("village_id IS NOT NULL"),
        ),
        Index(
            "uq_planar_runs_idempotent_taluka",
            "run_scope",
            "source_stage",
            "algorithm_version",
            "run_hash",
            unique=True,
            postgresql_where=text("village_id IS NULL"),
        ),
        Index("ix_planar_graph_runs_village", "village_id", "source_stage"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.job_id", ondelete="SET NULL"), nullable=True
    )
    village_id: Mapped[int | None] = mapped_column(
        ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=True
    )
    run_scope: Mapped[str] = mapped_column(String(20), nullable=False, default="VILLAGE")
    source_stage: Mapped[str] = mapped_column(String(40), nullable=False, default="RAW_BHUNAKSHA")
    metric_epsg: Mapped[int] = mapped_column(Integer, nullable=False, default=32643)
    snap_tolerance_m: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, default=Decimal("0.000000"))
    algorithm_version: Mapped[str] = mapped_column(String(60), nullable=False)
    run_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    vertex_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    face_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dangling_edge_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    component_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    adjacency_pair_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quality_issue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    topology_issue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="RUNNING")
    runtime_sec: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ParcelFaceRelationshipRow(Base):
    """Many-to-many linkage between elementary planar faces and source parcels."""

    __tablename__ = "parcel_face_relationships"
    __table_args__ = (
        CheckConstraint(
            "face_role IN ('PARCEL_FACE', 'OVERLAP_FACE', 'ENCLOSED_GAP_FACE')",
            name="face_role_valid",
        ),
        Index(
            "uq_face_rel_parcel",
            "graph_run_id",
            "face_index",
            "parcel_id",
            unique=True,
            postgresql_where=text("parcel_id IS NOT NULL"),
        ),
        Index(
            "uq_face_rel_gap",
            "graph_run_id",
            "face_index",
            unique=True,
            postgresql_where=text("parcel_id IS NULL"),
        ),
        Index("ix_face_rel_village_parcel", "village_id", "parcel_id"),
    )

    face_rel_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    graph_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    face_index: Mapped[int] = mapped_column(Integer, nullable=False)
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    parcel_id: Mapped[int | None] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=True)
    geom_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcel_geometry_versions.geom_version_id", ondelete="RESTRICT"), nullable=True
    )
    gat_no: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    face_role: Mapped[str] = mapped_column(String(30), nullable=False)
    edge_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    covering_parcel_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    area_sqm: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    perimeter_m: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    parcel_area_share_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)
    face_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    geom_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="POLYGON", srid=32643, spatial_index=True), nullable=False
    )


class ParcelAdjacencyRow(Base):
    """Edge/vertex/overlap parcel adjacency derived strictly from PlanarGraph topology."""

    __tablename__ = "parcel_adjacencies"
    __table_args__ = (
        CheckConstraint("parcel_a_id < parcel_b_id", name="adj_canonical_pair"),
        CheckConstraint(
            "adjacency_type IN ('SHARED_EDGE', 'VERTEX_TOUCH', 'OVERLAP', 'SHARED_EDGE_AND_OVERLAP')",
            name="adj_type_valid",
        ),
        UniqueConstraint("graph_run_id", "parcel_a_id", "parcel_b_id", "adjacency_type", name="uq_adj_run_pair_type"),
        Index("ix_parcel_adjacencies_villages", "village_a_id", "village_b_id"),
    )

    adjacency_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    graph_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    parcel_a_id: Mapped[int] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=False)
    parcel_b_id: Mapped[int] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=False)
    village_a_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    village_b_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    geom_version_a_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcel_geometry_versions.geom_version_id", ondelete="RESTRICT"), nullable=True
    )
    geom_version_b_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcel_geometry_versions.geom_version_id", ondelete="RESTRICT"), nullable=True
    )
    gat_no_a: Mapped[str] = mapped_column(String(50), nullable=False)
    gat_no_b: Mapped[str] = mapped_column(String(50), nullable=False)
    source_hash_a: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_hash_b: Mapped[str | None] = mapped_column(String(64), nullable=True)
    adjacency_type: Mapped[str] = mapped_column(String(40), nullable=False)
    shared_edge_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shared_boundary_len_m: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("0"))
    overlap_area_sqm: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False, default=Decimal("0"))
    edge_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    touch_vertex_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    overlap_face_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_cross_village: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class GeometryQualityIssueRow(Base):
    """Non-destructive diagnostic quality flags emitted by Module 2 (GeometryQualityEngine)."""

    __tablename__ = "geometry_quality_issues"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO')",
            name="geom_quality_severity_valid",
        ),
        CheckConstraint(
            "review_status IN ('UNREVIEWED', 'ACKNOWLEDGED', 'RESOLVED', 'DEFERRED')",
            name="geom_quality_review_valid",
        ),
        Index(
            "uq_geom_quality_parcel",
            "graph_run_id",
            "parcel_id",
            "issue_category",
            "source_stage",
            unique=True,
            postgresql_where=text("parcel_id IS NOT NULL"),
        ),
        Index(
            "uq_geom_quality_null_parcel",
            "graph_run_id",
            "gat_no",
            "issue_category",
            "source_stage",
            unique=True,
            postgresql_where=text("parcel_id IS NULL"),
        ),
        Index("ix_geom_quality_village_sev", "village_id", "severity"),
    )

    issue_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    graph_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    parcel_id: Mapped[int | None] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=True)
    source_geom_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcel_geometry_versions.geom_version_id", ondelete="RESTRICT"), nullable=True
    )
    source_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gat_no: Mapped[str] = mapped_column(String(50), nullable=False)
    issue_category: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    source_stage: Mapped[str] = mapped_column(String(40), nullable=False, default="RAW_BHUNAKSHA")
    metric_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    diagnostic_msg: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(String(100), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(60), nullable=False)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNREVIEWED")
    issue_geom_utm: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="GEOMETRY", srid=32643, spatial_index=True), nullable=True
    )


class TopologyIssueRow(Base):
    """Non-destructive gap, overlap, sliver, and separation diagnostics (Modules 5 & 6)."""

    __tablename__ = "topology_issues"
    __table_args__ = (
        CheckConstraint(
            "issue_domain IN ('GAP', 'OVERLAP', 'SLIVER', 'CORRIDOR_SEPARATION')",
            name="topo_issue_domain_valid",
        ),
        CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO')",
            name="topo_issue_severity_valid",
        ),
        CheckConstraint(
            "review_status IN ('UNREVIEWED', 'ACKNOWLEDGED', 'RESOLVED', 'DEFERRED')",
            name="topo_issue_review_valid",
        ),
        UniqueConstraint(
            "graph_run_id",
            "issue_domain",
            "issue_type",
            "issue_hash",
            name="uq_topo_issue_run_domain_hash",
        ),
        Index("ix_topology_issues_village_domain", "village_id", "issue_domain", "issue_type"),
    )

    topo_issue_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    graph_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    issue_domain: Mapped[str] = mapped_column(String(30), nullable=False)
    issue_type: Mapped[str] = mapped_column(String(60), nullable=False)
    primary_parcel_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=True
    )
    secondary_parcel_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=True
    )
    primary_geom_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcel_geometry_versions.geom_version_id", ondelete="RESTRICT"), nullable=True
    )
    secondary_geom_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("parcel_geometry_versions.geom_version_id", ondelete="RESTRICT"), nullable=True
    )
    affected_parcel_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    affected_edge_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    affected_face_ids_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    area_sqm: Mapped[Decimal | None] = mapped_column(Numeric(16, 4), nullable=True)
    perimeter_m: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    compactness: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    minor_width_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    major_len_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    min_separation_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    detection_method: Mapped[str] = mapped_column(String(50), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(60), nullable=False)
    diagnostic_msg: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(String(100), nullable=False)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNREVIEWED")
    issue_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    issue_geom_utm: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="GEOMETRY", srid=32643, spatial_index=True), nullable=True
    )


class VillageSeamSegmentRow(Base):
    """Segment-level cross-village seam classifications (Module 7) linked to village_seams."""

    __tablename__ = "village_seam_segments"
    __table_args__ = (
        CheckConstraint(
            "segment_type IN ('SHARED_EDGE', 'BORDER_GAP', 'BORDER_OVERLAP', "
            "'DISCONNECTED_SEGMENT', 'ENDPOINT_MISMATCH', 'DUPLICATE_SEGMENT')",
            name="seam_segment_type_valid",
        ),
        CheckConstraint(
            "review_status IN ('UNREVIEWED', 'ACKNOWLEDGED', 'RESOLVED', 'DEFERRED')",
            name="seam_segment_review_valid",
        ),
        UniqueConstraint("seam_id", "graph_run_id", "segment_index", "segment_type", name="uq_seam_segment_run_idx"),
        Index("ix_village_seam_segments_seam_id", "seam_id"),
    )

    segment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    seam_id: Mapped[int] = mapped_column(ForeignKey("village_seams.seam_id", ondelete="CASCADE"), nullable=False)
    graph_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("planar_graph_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    segment_type: Mapped[str] = mapped_column(String(40), nullable=False)
    length_m: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("0"))
    overlap_sqm: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False, default=Decimal("0"))
    gap_width_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    edge_ids_a_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    edge_ids_b_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    parcels_a_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    parcels_b_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    v5_reference_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    algorithm_version: Mapped[str] = mapped_column(String(60), nullable=False)
    diagnostic_msg: Mapped[str] = mapped_column(Text, nullable=False)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="UNREVIEWED")
    geom_utm: Mapped[object] = mapped_column(
        Geometry(geometry_type="GEOMETRY", srid=32643, spatial_index=True), nullable=False
    )
