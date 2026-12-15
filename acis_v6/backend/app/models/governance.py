"""Cross-village seams, processing jobs, quality validation, human review, users & audit logs."""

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
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class VillageSeam(Base):
    __tablename__ = "village_seams"
    __table_args__ = (
        CheckConstraint("village_a_id < village_b_id", name="seam_canonical_order"),
        CheckConstraint(
            "reconciliation_status IN ('PENDING', 'RECONCILED', 'CONFLICT_FLAGGED')",
            name="seam_status_valid",
        ),
        UniqueConstraint("village_a_id", "village_b_id", name="uq_village_seams_pair"),
    )

    seam_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    village_a_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    village_b_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    shared_geom_utm: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTILINESTRING", srid=32643, spatial_index=True), nullable=True
    )
    overlap_ha: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    mismatch_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    shared_len_m: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    min_separation_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    geometric_consistency_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    positional_accuracy_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    has_ground_control_reference: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    v5_comparison_diagnosis: Mapped[str | None] = mapped_column(String(60), nullable=True)
    seam_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    has_duplicate_claim: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reconciliation_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")


class AlgorithmConfig(Base):
    __tablename__ = "algorithm_configs"
    __table_args__ = (UniqueConstraint("version_tag", "model_version", name="uq_algo_cfg_version"),)

    config_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_tag: Mapped[str] = mapped_column(String(60), nullable=False)
    model_version: Mapped[str] = mapped_column(String(60), nullable=False)
    params_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint("scope_type IN ('VILLAGE', 'BLOCK', 'TALUKA', 'INGESTION')", name="job_scope_valid"),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="job_status_valid",
        ),
        Index("ix_processing_jobs_status", "status"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scope_type: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_id: Mapped[str] = mapped_column(String(120), nullable=False)
    algorithm_config_id: Mapped[int | None] = mapped_column(
        ForeignKey("algorithm_configs.config_id", ondelete="SET NULL"), nullable=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    runtime_sec: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    error_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ValidationResult(Base):
    __tablename__ = "validation_results"
    __table_args__ = (
        CheckConstraint(
            "validation_status IN ('VERIFIED', 'VISUALLY_ALIGNED', 'NEEDS_REVIEW', 'UNRESOLVED')",
            name="val_status_valid",
        ),
        Index("ix_validation_results_village_status", "village_id", "validation_status"),
    )

    val_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.job_id", ondelete="SET NULL"), nullable=True
    )
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="CASCADE"), nullable=False)
    parcel_id: Mapped[int | None] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=True)

    mean_error_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    median_error_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    p95_error_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    max_error_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    indep_check_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    overlap_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gap_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invalid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    foldover_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    area_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(9, 4), nullable=True)

    evidence_conf: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    positional_conf: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    validation_status: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('viewer', 'operator', 'gis_engineer', 'qa_approver', 'admin')",
            name="user_role_valid",
        ),
    )

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(160), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class HumanReview(Base):
    __tablename__ = "human_reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('PENDING', 'APPROVED', 'REJECTED', 'GCP_PINNED')",
            name="review_decision_valid",
        ),
        Index("ix_human_reviews_decision", "decision"),
    )

    review_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    val_id: Mapped[int] = mapped_column(ForeignKey("validation_results.val_id", ondelete="CASCADE"), nullable=False)
    parcel_id: Mapped[int | None] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=True)
    seam_id: Mapped[int | None] = mapped_column(ForeignKey("village_seams.seam_id", ondelete="SET NULL"), nullable=True)
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    decision: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id"),)

    audit_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(80), nullable=False)
    before_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    after_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
