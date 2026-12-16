export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

export type UserRole =
  | "viewer"
  | "operator"
  | "gis_engineer"
  | "qa_approver"
  | "admin";

export interface AuthUser {
  user_id: number;
  username: string;
  role: UserRole;
}

export interface LoginResponse extends AuthUser {
  access_token: string;
  token_type: string;
}

export interface GeoFilterOption {
  id: number;
  code: string;
  name: string;
  parent_id: number | null;
}

export interface ExecutiveVillageRow {
  village_id: number;
  village_code: string;
  village_name_en: string;
  taluka_id: number;
  processing_status: string;
  raw_parcels: number;
  candidate_v1: number;
  candidate_v2: number;
  human_approved: number;
  verified_parcels: number;
  pending_reviews: number;
  seam_conflicts: number;
}

export interface ExecutiveDashboardSummary {
  data_source: string;
  queried_at: string;
  epistemic_status: string;
  epistemic_notice: string;
  reference_baseline: {
    label: string;
    villages: number;
    raw_bhunaksha: number;
    candidate_v1: number;
    candidate_v2: number;
    pending_reviews: number;
    human_approved: number;
    verified_parcels: number;
  };
  total_villages: number;
  total_parcels_all: number;
  raw_parcel_count: number;
  candidate_v1_count: number;
  candidate_v2_count: number;
  human_approved_count: number;
  verified_parcel_count: number;
  pending_reviews: number;
  pending_parcel_reviews: number;
  pending_seam_reviews: number;
  p0_critical_count: number;
  p1_high_count: number;
  p2_medium_count: number;
  seam_conflicts_count: number;
  rtk_survey_gcp_count: number;
  visual_gcp_count: number;
  districts: GeoFilterOption[];
  talukas: GeoFilterOption[];
  villages_filter: GeoFilterOption[];
  villages: ExecutiveVillageRow[];
  pii_excluded: boolean;
}

export interface SystemHealthResponse {
  status: string;
  environment: string;
  auth_secret_configured: boolean;
  token_revocations_table_present: boolean;
  alembic_revision: string | null;
  database_connected: boolean;
  database_name: string;
  postgis_version: string | null;
  active_admin_count: number;
}

export interface AuditLogItem {
  audit_id: number;
  user_id: number | null;
  action: string;
  entity_type: string;
  entity_id: string;
  before_hash: string | null;
  after_hash: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

export interface AuditLogListResponse {
  total_matching: number;
  limit: number;
  offset: number;
  items: AuditLogItem[];
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiRequest<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    cache: "no-store",
  });

  const text = await res.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!res.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `HTTP ${res.status}`;
    throw new ApiError(res.status, detail);
  }
  return parsed as T;
}

export function loginRequest(username: string, password: string) {
  return apiRequest<LoginResponse>("/api/v1/auth/login", {
    method: "POST",
    body: { username, password },
  });
}

export function fetchMe(token: string) {
  return apiRequest<AuthUser>("/api/v1/auth/me", { token });
}

export function logoutRequest(token: string) {
  return apiRequest<{ revoked: boolean; jti: string }>("/api/v1/auth/logout", {
    method: "POST",
    token,
  });
}

export function fetchDashboardSummary(
  token: string,
  filters: {
    district_id?: number;
    taluka_id?: number;
    village_id?: number;
    status_filter?: string;
    gat_search?: string;
  } = {}
) {
  const params = new URLSearchParams();
  if (filters.district_id) params.set("district_id", String(filters.district_id));
  if (filters.taluka_id) params.set("taluka_id", String(filters.taluka_id));
  if (filters.village_id) params.set("village_id", String(filters.village_id));
  if (filters.status_filter) params.set("status_filter", filters.status_filter);
  if (filters.gat_search) params.set("gat_search", filters.gat_search);
  const qs = params.toString();
  return apiRequest<ExecutiveDashboardSummary>(
    `/api/v1/dashboard/summary${qs ? `?${qs}` : ""}`,
    { token }
  );
}

export function fetchSystemHealth(token: string) {
  return apiRequest<SystemHealthResponse>("/api/v1/admin/health", { token });
}

export function fetchAuditLogs(token: string, limit = 50, offset = 0) {
  return apiRequest<AuditLogListResponse>(
    `/api/v1/admin/audit-logs?limit=${limit}&offset=${offset}`,
    { token }
  );
}

export function fetchVillageBounds(token: string, villageId: number) {
  return apiRequest<{
    village_id: number;
    village_code: string;
    village_name_en: string;
    bbox: [number, number, number, number];
  }>(`/api/v1/tiles/villages/${villageId}/bounds`, { token });
}

export interface GeographyTreeResponse {
  data_source: string;
  districts: {
    district_id: number;
    district_code: string;
    district_name: string;
    state_name: string;
  }[];
  talukas: {
    taluka_id: number;
    district_id: number;
    taluka_code: string;
    taluka_name: string;
    category: string;
  }[];
  total_matching_villages: number;
  limit: number;
  offset: number;
  villages: {
    village_id: number;
    village_code: string;
    village_name_en: string;
    village_name_mr: string | null;
    taluka_id: number;
    taluka_name: string;
    district_id: number;
    district_name: string;
    processing_status: string;
    raw_parcels: number;
    candidate_v1: number;
    candidate_v2: number;
    human_approved: number;
    verified_parcels: number;
    pending_reviews: number;
    bbox: [number, number, number, number] | null;
  }[];
  pii_excluded: boolean;
}

export interface VillageDetailResponse {
  data_source: string;
  epistemic_status: string;
  village_id: number;
  village_code: string;
  village_name_en: string;
  village_name_mr: string | null;
  taluka_id: number;
  taluka_name: string;
  district_id: number;
  district_name: string;
  processing_status: string;
  utm_epsg: number;
  bbox: [number, number, number, number] | null;
  raw_parcels: number;
  candidate_v1: number;
  candidate_v2: number;
  human_approved: number;
  verified_parcels: number;
  pending_reviews: number;
  seam_conflicts: number;
  quality_summary: { issue_category: string; severity: string; count: number }[];
  pii_excluded: boolean;
}

export interface ParcelSearchItem {
  parcel_id: number;
  gat_no: string;
  parcel_kind: string;
  village_id: number;
  village_code: string;
  village_name_en: string;
  current_stage: string | null;
  has_v1: boolean;
  has_v2: boolean;
  has_human_approved: boolean;
  pending_review: boolean;
  bbox: [number, number, number, number] | null;
}

export interface ParcelSearchResponse {
  total_matching: number;
  ambiguous_across_villages: boolean;
  limit: number;
  offset: number;
  items: ParcelSearchItem[];
  pii_excluded: boolean;
}

export interface ParcelDetailResponse {
  parcel_id: number;
  gat_no: string;
  survey_no: string | null;
  parcel_kind: string;
  village_id: number;
  village_code: string;
  village_name_en: string;
  taluka_name: string;
  district_name: string;
  recorded_area_ha: number | null;
  recorded_area_note: string;
  current_stage: string | null;
  validation_status: string | null;
  pending_review_id: number | null;
  pending_review_decision: string | null;
  epistemic_note: string;
  bbox: [number, number, number, number] | null;
  versions: {
    geom_version_id: number;
    stage: string;
    version_no: number;
    is_current: boolean;
    area_sqm: number;
    area_change_pct: number | null;
    is_valid_geom: boolean;
    validity_reason: string | null;
    source_authority: string;
    source_hash: string;
    source_dataset: string;
    algorithm_version: string | null;
    review_status: string;
    created_at: string;
  }[];
  quality_issues: {
    issue_id: number;
    issue_category: string;
    severity: string;
    source_stage: string;
    metric_value: number | null;
    diagnostic_msg: string | null;
    recommended_action: string | null;
  }[];
  adjacencies: {
    adjacency_id: number;
    neighbor_parcel_id: number;
    neighbor_gat_no: string | null;
    neighbor_village_id: number;
    adjacency_type: string;
    shared_edge_count: number;
    shared_boundary_len_m: number | null;
    overlap_area_sqm: number | null;
    is_cross_village: boolean;
  }[];
  topology_issues: {
    topo_issue_id: number;
    issue_domain: string;
    issue_type: string;
    severity: string;
    area_sqm: number | null;
    min_separation_m: number | null;
    diagnostic_msg: string | null;
    recommended_action: string | null;
  }[];
  pii_excluded: boolean;
}

export function fetchGeographyTree(
  token: string,
  params: {
    district_id?: number;
    taluka_id?: number;
    village_search?: string;
    limit?: number;
    offset?: number;
  } = {}
) {
  const qs = new URLSearchParams();
  if (params.district_id) qs.set("district_id", String(params.district_id));
  if (params.taluka_id) qs.set("taluka_id", String(params.taluka_id));
  if (params.village_search) qs.set("village_search", params.village_search);
  if (params.limit) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  return apiRequest<GeographyTreeResponse>(
    `/api/v1/geography/tree?${qs.toString()}`,
    { token }
  );
}

export function fetchVillageDetail(token: string, villageId: number) {
  return apiRequest<VillageDetailResponse>(`/api/v1/villages/${villageId}`, {
    token,
  });
}

export function searchParcels(
  token: string,
  params: {
    gat_no?: string;
    village_id?: number;
    parcel_kind?: string;
    limit?: number;
    offset?: number;
  } = {}
) {
  const qs = new URLSearchParams();
  if (params.gat_no) qs.set("gat_no", params.gat_no);
  if (params.village_id) qs.set("village_id", String(params.village_id));
  if (params.parcel_kind) qs.set("parcel_kind", params.parcel_kind);
  if (params.limit) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  return apiRequest<ParcelSearchResponse>(
    `/api/v1/parcels/search?${qs.toString()}`,
    { token }
  );
}

export function fetchParcelDetail(token: string, parcelId: number) {
  return apiRequest<ParcelDetailResponse>(
    `/api/v1/parcels/${parcelId}/detail`,
    { token }
  );
}

export interface ReviewConfigResponse {
  review_decisions_enabled: boolean;
  environment: string;
  restriction_notice: string;
}

export interface ReviewGcpSummaryResponse {
  rtk_survey_count: number;
  visual_reference_count: number;
  eligible_validate_count: number;
  rmse_m: number | null;
  mean_error_m: number | null;
  median_error_m: number | null;
  p95_error_m: number | null;
  max_error_m: number | null;
  breakdown: {
    split_role: string;
    source: string;
    constraint_tier: string;
    count: number;
    min_accuracy_m: number | null;
    max_accuracy_m: number | null;
  }[];
  epistemic_notice: string;
}

export interface ReviewDashboardResponse {
  total_villages: number;
  total_parcels: number;
  total_v2_proposals: number;
  pending_total: number;
  pending_parcel_reviews: number;
  pending_seam_reviews: number;
  p0_critical_count: number;
  p1_high_count: number;
  p2_medium_count: number;
  approved_count: number;
  rejected_count: number;
  gcp_pinned_count: number;
  unresolved_count: number;
  human_approved_geom_count: number;
  verified_survey_count: number;
  epistemic_notice: string;
  villages: {
    village_id: number;
    village_code: string;
    village_name_en: string;
    total_parcels: number;
    v2_proposals: number;
    pending_reviews: number;
  }[];
}

export interface ReviewQueueItem {
  review_id: number;
  parcel_id: number | null;
  seam_id: number | null;
  village_code: string;
  village_name_en: string;
  gat_no: string | null;
  decision: string;
  priority_tier: string;
  priority_score: number;
  validation_status: string;
  has_v2_proposal: boolean;
  recommended_action: string | null;
  reason_codes: string[];
  reviewed_at: string | null;
}

export interface ReviewQueueResponse {
  total_matching: number;
  limit: number;
  offset: number;
  items: ReviewQueueItem[];
}

export interface ReviewVersionGeometryInfo {
  geom_version_id: number;
  stage: string;
  version_no: number;
  is_current: boolean;
  area_sqm: number;
  area_change_pct: number | null;
  is_valid_geom: boolean;
  utm_clearance_m: number;
  source_authority: string;
  source_hash: string;
  review_status: string;
  geojson: Record<string, unknown>;
}

export interface ReviewParcelComparisonResponse {
  parcel_id: number;
  review_id: number | null;
  review_decision: string | null;
  village_code: string;
  village_name_en: string;
  gat_no: string;
  parcel_kind: string;
  validation_status: string;
  positional_accuracy_claim: string;
  priority_tier: string;
  priority_score: number;
  reason_codes: string[];
  explanation: string;
  raw_version: ReviewVersionGeometryInfo;
  candidate_v1: ReviewVersionGeometryInfo | null;
  candidate_v2: ReviewVersionGeometryInfo | null;
  human_approved: ReviewVersionGeometryInfo | null;
  neighbors_geojson: Record<string, unknown>[];
  seam_diagnostics: Record<string, unknown>[];
  evidence_summary: Record<string, unknown>;
  audit_history: Record<string, unknown>[];
  pii_excluded: boolean;
}

export function fetchReviewConfig(token: string) {
  return apiRequest<ReviewConfigResponse>("/api/v1/review/config", { token });
}

export function fetchReviewGcpSummary(token: string, villageId?: number) {
  const qs = villageId ? `?village_id=${villageId}` : "";
  return apiRequest<ReviewGcpSummaryResponse>(
    `/api/v1/review/gcp-summary${qs}`,
    { token }
  );
}

export function fetchReviewDashboard(token: string) {
  return apiRequest<ReviewDashboardResponse>("/api/v1/review/dashboard", {
    token,
  });
}

export function fetchReviewQueue(
  token: string,
  params: {
    village_code?: string;
    priority_tier?: string;
    decision?: string;
    has_v2_only?: boolean;
    gat_search?: string;
    limit?: number;
    offset?: number;
  } = {}
) {
  const qs = new URLSearchParams();
  if (params.village_code) qs.set("village_code", params.village_code);
  if (params.priority_tier) qs.set("priority_tier", params.priority_tier);
  if (params.decision) qs.set("decision", params.decision);
  if (params.has_v2_only) qs.set("has_v2_only", "true");
  if (params.gat_search) qs.set("gat_search", params.gat_search);
  if (params.limit) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  return apiRequest<ReviewQueueResponse>(
    `/api/v1/review/queue?${qs.toString()}`,
    { token }
  );
}

export function fetchReviewParcelComparison(token: string, parcelId: number) {
  return apiRequest<ReviewParcelComparisonResponse>(
    `/api/v1/review/parcels/${parcelId}`,
    { token }
  );
}

export interface SurveyPointInput {
  point_id: string;
  village_code?: string;
  source_type:
    | "RTK_GNSS"
    | "SURVEY_RECORD"
    | "BENCHMARK_KMZ"
    | "OSM_INTERSECTION"
    | "QGIS_PIN"
    | "IMAGERY_REFERENCE"
    | "OTHER";
  split_role: "FIT" | "VALIDATE" | "AUDIT";
  crs: string;
  x: number;
  y: number;
  stated_accuracy_m: number;
  instrument_or_method?: string;
  survey_date?: string;
  organization_ref?: string;
}

export interface SurveyImportValidationResponse {
  batch_label: string;
  source_filename: string;
  dry_run_only: boolean;
  geometry_mutated: boolean;
  auto_approved: boolean;
  total_submitted: number;
  validated_count: number;
  quarantined_count: number;
  survey_grade_validated_count: number;
  visual_reference_validated_count: number;
  audit_log_id: number;
  rows: {
    row_index: number;
    point_id: string;
    source_type: string;
    split_role: string;
    survey_grade_eligible: boolean;
    status: "VALIDATED_DRY_RUN" | "QUARANTINED";
    reasons: string[];
    lon_wgs84: number | null;
    lat_wgs84: number | null;
  }[];
}

export type DiagnosticJobType =
  | "GEOMETRY_VALIDITY_AUDIT"
  | "TOPOLOGY_AND_ADJACENCY_AUDIT"
  | "VILLAGE_SEAM_AUDIT"
  | "GCP_DISTRIBUTION_AUDIT";

export interface DiagnosticJobOut {
  job_id: string;
  job_type: string;
  scope_type: string;
  scope_id: string;
  status: string;
  celery_task_id: string | null;
  requested_by_user_id: number | null;
  progress_pct: number;
  retry_count: number;
  runtime_sec: number | null;
  sanitized_error: string | null;
  result_summary: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  read_only_geometry: boolean;
}

export interface DiagnosticJobListResponse {
  total_matching: number;
  limit: number;
  offset: number;
  items: DiagnosticJobOut[];
}

export function validateSurveyImport(
  token: string,
  payload: {
    batch_label: string;
    source_filename: string;
    points: SurveyPointInput[];
  }
) {
  return apiRequest<SurveyImportValidationResponse>(
    "/api/v1/survey/validate-import",
    { method: "POST", token, body: payload }
  );
}

export function submitDiagnosticJob(
  token: string,
  payload: {
    job_type: DiagnosticJobType;
    scope_type: "VILLAGE" | "TALUKA";
    village_id?: number;
  }
) {
  return apiRequest<DiagnosticJobOut>("/api/v1/analysis/jobs", {
    method: "POST",
    token,
    body: payload,
  });
}

export function fetchDiagnosticJobs(
  token: string,
  limit = 25,
  offset = 0
) {
  return apiRequest<DiagnosticJobListResponse>(
    `/api/v1/analysis/jobs?limit=${limit}&offset=${offset}`,
    { token }
  );
}

export function cancelDiagnosticJob(token: string, jobId: string) {
  return apiRequest<DiagnosticJobOut>(
    `/api/v1/analysis/jobs/${jobId}/cancel`,
    { method: "POST", token }
  );
}
