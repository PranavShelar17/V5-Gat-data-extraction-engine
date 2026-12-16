"""Pydantic Schemas for ACIS V6 Subphase 6.2 Read-Only Executive Dashboard API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class GeoFilterOption(BaseModel):
    id: int
    code: str
    name: str
    parent_id: int | None = None


class ExecutiveVillageRow(BaseModel):
    village_id: int
    village_code: str
    village_name_en: str
    taluka_id: int
    processing_status: str
    raw_parcels: int
    candidate_v1: int
    candidate_v2: int
    human_approved: int
    verified_parcels: int
    pending_reviews: int
    seam_conflicts: int


class ExecutiveDashboardSummaryResponse(BaseModel):
    data_source: str = "LIVE_POSTGRESQL"
    queried_at: datetime
    epistemic_status: str
    epistemic_notice: str
    reference_baseline: dict[str, int | str]

    total_villages: int
    total_parcels_all: int
    raw_parcel_count: int
    candidate_v1_count: int
    candidate_v2_count: int
    human_approved_count: int
    verified_parcel_count: int

    pending_reviews: int
    pending_parcel_reviews: int
    pending_seam_reviews: int
    p0_critical_count: int
    p1_high_count: int
    p2_medium_count: int
    seam_conflicts_count: int

    rtk_survey_gcp_count: int
    visual_gcp_count: int

    districts: list[GeoFilterOption]
    talukas: list[GeoFilterOption]
    villages_filter: list[GeoFilterOption]
    villages: list[ExecutiveVillageRow]
    pii_excluded: bool = True
