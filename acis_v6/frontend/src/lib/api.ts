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
