"""Strict PII-Free Pydantic Schemas for ACIS V6 Phase 5.8 Human Review API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=4, max_length=128)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    role: str


class VillageProgressItem(BaseModel):
    village_id: int
    village_code: str
    village_name_en: str
    total_parcels: int
    v2_proposals: int
    pending_reviews: int
    approved_reviews: int
    rejected_reviews: int
    gcp_pinned_reviews: int
    unresolved_parcels: int
    human_approved_geoms: int


class DashboardSummaryResponse(BaseModel):
    total_villages: int
    total_parcels: int
    total_v2_proposals: int
    pending_total: int
    pending_parcel_reviews: int
    pending_seam_reviews: int
    p0_critical_count: int
    p1_high_count: int
    p2_medium_count: int
    approved_count: int
    rejected_count: int
    gcp_pinned_count: int
    unresolved_count: int
    human_approved_geom_count: int
    verified_survey_count: int
    epistemic_notice: str
    villages: list[VillageProgressItem]


class ReviewQueueItem(BaseModel):
    review_id: int
    parcel_id: int | None
    seam_id: int | None
    village_code: str
    village_name_en: str
    gat_no: str | None
    decision: str
    priority_tier: str
    priority_score: float
    validation_status: str
    has_v2_proposal: bool
    recommended_action: str | None
    reason_codes: list[str]
    reviewed_at: datetime | None


class ReviewQueueResponse(BaseModel):
    total_matching: int
    limit: int
    offset: int
    items: list[ReviewQueueItem]


class VersionGeometryInfo(BaseModel):
    geom_version_id: int
    stage: str
    version_no: int
    is_current: bool
    area_sqm: float
    area_change_pct: float | None
    is_valid_geom: bool
    utm_clearance_m: float
    source_authority: str
    source_hash: str
    review_status: str
    geojson: dict


class ParcelComparisonResponse(BaseModel):
    parcel_id: int
    review_id: int | None
    review_decision: str | None
    village_code: str
    village_name_en: str
    gat_no: str
    parcel_kind: str
    validation_status: str
    positional_accuracy_claim: str
    priority_tier: str
    priority_score: float
    reason_codes: list[str]
    explanation: str
    raw_version: VersionGeometryInfo
    candidate_v1: VersionGeometryInfo | None
    candidate_v2: VersionGeometryInfo | None
    human_approved: VersionGeometryInfo | None
    neighbors_geojson: list[dict]
    seam_diagnostics: list[dict]
    evidence_summary: dict
    audit_history: list[dict]
    pii_excluded: bool = True


class ReviewActionRequest(BaseModel):
    action: Literal["APPROVE", "REJECT", "REQUEST_INVESTIGATION", "PIN_GCP"]
    selected_version_no: Literal[1, 2] | None = None
    reason: str = Field(min_length=5, max_length=1000)
    gcp_target_lon: float | None = Field(default=None, ge=72.0, le=81.5)
    gcp_target_lat: float | None = Field(default=None, ge=15.5, le=22.5)
    gcp_source: Literal["QGIS_PIN", "OSM_INTERSECTION", "BENCHMARK_KMZ"] = "QGIS_PIN"


class RollbackRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class ReviewActionResponse(BaseModel):
    review_id: int
    parcel_id: int | None
    action: str
    new_decision: str
    promoted_geom_version_id: int | None
    audit_log_id: int
    reviewer_username: str
    reviewer_role: str
    reviewed_at_utc: datetime
    epistemic_notice: str
