"""Pydantic Schemas for ACIS V6 Subphase 6.4 Geography & Parcel Explorer (Strictly PII-Free)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class DistrictOut(BaseModel):
    district_id: int
    district_code: str
    district_name: str
    state_name: str


class TalukaOut(BaseModel):
    taluka_id: int
    district_id: int
    taluka_code: str
    taluka_name: str
    category: str


class VillageSummaryItem(BaseModel):
    village_id: int
    village_code: str
    village_name_en: str
    village_name_mr: str | None
    taluka_id: int
    taluka_name: str
    district_id: int
    district_name: str
    processing_status: str
    raw_parcels: int
    candidate_v1: int
    candidate_v2: int
    human_approved: int
    verified_parcels: int
    pending_reviews: int
    bbox: list[float] | None


class GeographyTreeResponse(BaseModel):
    data_source: str = "LIVE_POSTGRESQL"
    districts: list[DistrictOut]
    talukas: list[TalukaOut]
    total_matching_villages: int
    limit: int
    offset: int
    villages: list[VillageSummaryItem]
    pii_excluded: bool = True


class QualityCategoryCount(BaseModel):
    issue_category: str
    severity: str
    count: int


class VillageDetailResponse(BaseModel):
    data_source: str = "LIVE_POSTGRESQL"
    epistemic_status: str
    village_id: int
    village_code: str
    village_name_en: str
    village_name_mr: str | None
    taluka_id: int
    taluka_name: str
    district_id: int
    district_name: str
    processing_status: str
    utm_epsg: int
    bbox: list[float] | None
    raw_parcels: int
    candidate_v1: int
    candidate_v2: int
    human_approved: int
    verified_parcels: int
    pending_reviews: int
    seam_conflicts: int
    quality_summary: list[QualityCategoryCount]
    pii_excluded: bool = True


class ParcelSearchItem(BaseModel):
    parcel_id: int
    gat_no: str
    parcel_kind: str
    village_id: int
    village_code: str
    village_name_en: str
    current_stage: str | None
    has_v1: bool
    has_v2: bool
    has_human_approved: bool
    pending_review: bool
    bbox: list[float] | None


class ParcelSearchResponse(BaseModel):
    total_matching: int
    ambiguous_across_villages: bool
    limit: int
    offset: int
    items: list[ParcelSearchItem]
    pii_excluded: bool = True


class ParcelVersionOut(BaseModel):
    geom_version_id: int
    stage: str
    version_no: int
    is_current: bool
    area_sqm: float
    area_change_pct: float | None
    is_valid_geom: bool
    validity_reason: str | None
    source_authority: str
    source_hash: str
    source_dataset: str
    algorithm_version: str | None
    review_status: str
    created_at: datetime


class ParcelQualityIssueOut(BaseModel):
    issue_id: int
    issue_category: str
    severity: str
    source_stage: str
    metric_value: float | None
    diagnostic_msg: str | None
    recommended_action: str | None


class ParcelAdjacencyOut(BaseModel):
    adjacency_id: int
    neighbor_parcel_id: int
    neighbor_gat_no: str | None
    neighbor_village_id: int
    adjacency_type: str
    shared_edge_count: int
    shared_boundary_len_m: float | None
    overlap_area_sqm: float | None
    is_cross_village: bool


class ParcelTopologyIssueOut(BaseModel):
    topo_issue_id: int
    issue_domain: str
    issue_type: str
    severity: str
    area_sqm: float | None
    min_separation_m: float | None
    diagnostic_msg: str | None
    recommended_action: str | None


class ParcelDetailResponse(BaseModel):
    parcel_id: int
    gat_no: str
    survey_no: str | None
    parcel_kind: str
    village_id: int
    village_code: str
    village_name_en: str
    taluka_name: str
    district_name: str
    recorded_area_ha: float | None
    recorded_area_note: str
    current_stage: str | None
    validation_status: str | None
    pending_review_id: int | None
    pending_review_decision: str | None
    epistemic_note: str
    bbox: list[float] | None
    versions: list[ParcelVersionOut]
    quality_issues: list[ParcelQualityIssueOut]
    adjacencies: list[ParcelAdjacencyOut]
    topology_issues: list[ParcelTopologyIssueOut]
    pii_excluded: bool = True
