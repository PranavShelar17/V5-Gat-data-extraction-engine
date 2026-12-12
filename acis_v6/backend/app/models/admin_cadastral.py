"""Administrative hierarchy, cadastral parcels, and protected 7/12 ownership models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class State(Base):
    __tablename__ = "states"

    state_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_code: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    state_name: Mapped[str] = mapped_column(String(120), nullable=False)
    default_utm_epsg: Mapped[int] = mapped_column(Integer, nullable=False, default=32643)

    districts: Mapped[list["District"]] = relationship(back_populates="state")


class District(Base):
    __tablename__ = "districts"
    __table_args__ = (UniqueConstraint("state_id", "district_code", name="uq_districts_state_code"),)

    district_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_id: Mapped[int] = mapped_column(ForeignKey("states.state_id", ondelete="RESTRICT"), nullable=False)
    district_code: Mapped[str] = mapped_column(String(15), nullable=False)
    district_name: Mapped[str] = mapped_column(String(120), nullable=False)

    state: Mapped["State"] = relationship(back_populates="districts")
    talukas: Mapped[list["Taluka"]] = relationship(back_populates="district")


class Taluka(Base):
    __tablename__ = "talukas"
    __table_args__ = (UniqueConstraint("district_id", "taluka_code", name="uq_talukas_district_code"),)

    taluka_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.district_id", ondelete="RESTRICT"), nullable=False)
    taluka_code: Mapped[str] = mapped_column(String(15), nullable=False)
    taluka_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False, default="Rural")

    district: Mapped["District"] = relationship(back_populates="talukas")
    villages: Mapped[list["Village"]] = relationship(back_populates="taluka")


class Village(Base):
    __tablename__ = "villages"
    __table_args__ = (Index("ix_villages_taluka_id", "taluka_id"),)

    village_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    taluka_id: Mapped[int] = mapped_column(ForeignKey("talukas.taluka_id", ondelete="RESTRICT"), nullable=False)
    village_code: Mapped[str] = mapped_column(String(40), nullable=False)
    village_name_mr: Mapped[str | None] = mapped_column(String(160), nullable=True)
    village_name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    giscode: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    utm_epsg: Mapped[int] = mapped_column(Integer, nullable=False, default=32643)
    bbox_geom: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="POLYGON", srid=4326, spatial_index=True), nullable=True
    )
    processing_status: Mapped[str] = mapped_column(String(40), nullable=False, default="RAW_IMPORTED")

    taluka: Mapped["Taluka"] = relationship(back_populates="villages")
    parcels: Mapped[list["Parcel"]] = relationship(back_populates="village")


class Parcel(Base):
    __tablename__ = "parcels"
    __table_args__ = (
        UniqueConstraint("village_id", "gat_no", "parcel_kind", "plot_id_norm", name="uq_parcels_identity"),
        CheckConstraint(
            "parcel_kind IN ('SQLITE_GAT', 'SPLIT_GAT', 'ROAD', 'CANAL', 'RIVER', 'PUBLIC_UNNUMBERED')",
            name="parcel_kind_valid",
        ),
        Index("ix_parcels_village_gat", "village_id", "gat_no"),
    )

    parcel_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    village_id: Mapped[int] = mapped_column(ForeignKey("villages.village_id", ondelete="RESTRICT"), nullable=False)
    gat_no: Mapped[str] = mapped_column(String(60), nullable=False)
    survey_no: Mapped[str | None] = mapped_column(String(60), nullable=True)
    plot_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    plot_id_norm: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    parcel_kind: Mapped[str] = mapped_column(String(30), nullable=False, default="SQLITE_GAT")
    recorded_area_ha: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    pot_kharaba_ha: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    legacy_sqlite_field_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    village: Mapped["Village"] = relationship(back_populates="parcels")
    owners: Mapped[list["ParcelOwner"]] = relationship(back_populates="parcel")
    geometry_versions: Mapped[list["ParcelGeometryVersion"]] = relationship(back_populates="parcel")


class ParcelOwner(Base):
    """PII-protected 7/12 holder records. Never logged or exposed to AI prompts."""

    __tablename__ = "parcel_owners"
    __table_args__ = (
        Index("ix_parcel_owners_parcel_id", "parcel_id"),
        Index("ix_parcel_owners_khata_no", "khata_no"),
    )

    owner_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    parcel_id: Mapped[int] = mapped_column(ForeignKey("parcels.parcel_id", ondelete="CASCADE"), nullable=False)
    sub_survey_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    holder_name: Mapped[str] = mapped_column(Text, nullable=False)
    khata_no: Mapped[str | None] = mapped_column(String(60), nullable=True)
    recorded_area: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    pot_kharaba: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    holder_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    parcel: Mapped["Parcel"] = relationship(back_populates="owners")

    def __repr__(self) -> str:
        return f"<ParcelOwner owner_id={self.owner_id} parcel_id={self.parcel_id} holder_order={self.holder_order}>"
