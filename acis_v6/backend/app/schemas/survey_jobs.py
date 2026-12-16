"""Pydantic Schemas for ACIS V6 Subphase 6.6 Survey / RTK-GNSS Control & Async Diagnostic Jobs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SurveySourceType = Literal[
    "RTK_GNSS",
    "SURVEY_RECORD",
    "BENCHMARK_KMZ",
    "OSM_INTERSECTION",
    "QGIS_PIN",
    "IMAGERY_REFERENCE",
    "OTHER",
]
SplitRoleType = Literal["FIT", "VALIDATE", "AUDIT"]
DiagnosticJobType = Literal[
    "GEOMETRY_VALIDITY_AUDIT",
    "TOPOLOGY_AND_ADJACENCY_AUDIT",
    "VILLAGE_SEAM_AUDIT",
    "GCP_DISTRIBUTION_AUDIT",
]
JobScopeType = Literal["VILLAGE", "TALUKA"]


class SurveyPointInput(BaseModel):
    point_id: str = Field(min_length=1, max_length=80)
    village_code: str | None = Field(default=None, max_length=40)
    source_type: SurveySourceType
    split_role: SplitRoleType
    crs: str = Field(default="EPSG:4326", max_length=32)
    x: float
    y: float
    stated_accuracy_m: float = Field(gt=0, le=500.0)
    instrument_or_method: str | None = Field(default=None, max_length=120)
    survey_date: str | None = Field(default=None, max_length=40)
    organization_ref: str | None = Field(default=None, max_length=120)


class SurveyImportValidationRequest(BaseModel):
    batch_label: str = Field(min_length=3, max_length=120)
    source_filename: str = Field(min_length=1, max_length=160)
    points: list[SurveyPointInput] = Field(min_length=1, max_length=500)


class SurveyImportRowOutcome(BaseModel):
    row_index: int
    point_id: str
    source_type: str
    split_role: str
    survey_grade_eligible: bool
    status: Literal["VALIDATED_DRY_RUN", "QUARANTINED"]
    reasons: list[str]
    lon_wgs84: float | None = None
    lat_wgs84: float | None = None


class SurveyImportValidationResponse(BaseModel):
    batch_label: str
    source_filename: str
    dry_run_only: bool = True
    geometry_mutated: bool = False
    auto_approved: bool = False
    total_submitted: int
    validated_count: int
    quarantined_count: int
    survey_grade_validated_count: int
    visual_reference_validated_count: int
    audit_log_id: int
    rows: list[SurveyImportRowOutcome]


class DiagnosticJobSubmitRequest(BaseModel):
    job_type: DiagnosticJobType
    scope_type: JobScopeType = "TALUKA"
    village_id: int | None = Field(default=None, ge=1)


class DiagnosticJobOut(BaseModel):
    job_id: str
    job_type: str
    scope_type: str
    scope_id: str
    status: str
    celery_task_id: str | None
    requested_by_user_id: int | None
    progress_pct: int
    retry_count: int
    runtime_sec: float | None
    sanitized_error: str | None
    result_summary: dict | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    read_only_geometry: bool = True


class DiagnosticJobListResponse(BaseModel):
    total_matching: int
    limit: int
    offset: int
    items: list[DiagnosticJobOut]
