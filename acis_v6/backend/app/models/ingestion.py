"""Safe ingestion lineage and non-silent rejection tracking tables."""

from __future__ import annotations

from datetime import datetime
import uuid

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    __table_args__ = (
        CheckConstraint(
            "source_format IN ('SQLITE', 'KML', 'KMZ', 'GEOJSON', 'SHAPEFILE', 'GPKG', 'TIFF')",
            name="ingestion_format_valid",
        ),
        CheckConstraint(
            "status IN ('STARTED', 'STAGED', 'IMPORTED', 'PARTIAL', 'FAILED')",
            name="ingestion_status_valid",
        ),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    initiated_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_format: Mapped[str] = mapped_column(String(20), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detected_crs: Mapped[str | None] = mapped_column(String(80), nullable=True)
    target_crs: Mapped[str] = mapped_column(String(80), nullable=False, default="EPSG:32643")
    total_features: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="STARTED")
    summary_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    rejections: Mapped[list["IngestionRejection"]] = relationship(back_populates="batch")


class IngestionRejection(Base):
    __tablename__ = "ingestion_rejections"
    __table_args__ = (Index("ix_ingestion_rejections_batch", "batch_id"),)

    rejection_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_batches.batch_id", ondelete="CASCADE"), nullable=False
    )
    source_feature_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    village_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gat_ref: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reason_code: Mapped[str] = mapped_column(String(50), nullable=False)
    reason_detail: Mapped[str] = mapped_column(Text, nullable=False)
    raw_wkt_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    batch: Mapped["IngestionBatch"] = relationship(back_populates="rejections")
