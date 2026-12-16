"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Database,
  RefreshCw,
  ShieldAlert,
  Info,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  ExecutiveDashboardSummary,
  fetchDashboardSummary,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function DashboardPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [data, setData] = useState<ExecutiveDashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [districtId, setDistrictId] = useState<number | undefined>();
  const [talukaId, setTalukaId] = useState<number | undefined>();
  const [villageId, setVillageId] = useState<number | undefined>();
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [gatSearch, setGatSearch] = useState<string>("");

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login");
    }
  }, [authLoading, user, router]);

  async function loadSummary() {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchDashboardSummary(token, {
        district_id: districtId,
        taluka_id: talukaId,
        village_id: villageId,
        status_filter: statusFilter || undefined,
        gat_search: gatSearch.trim() || undefined,
      });
      setData(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Failed to load live dashboard summary"
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (token) {
      loadSummary();
    }
  }, [token, districtId, talukaId, villageId, statusFilter]);

  if (authLoading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#0b1120] text-slate-400 text-sm">
        Verifying session...
      </div>
    );
  }

  return (
    <AppShell
      title="Executive Cadastral Dashboard"
      epistemicStatus={data?.epistemic_status}
    >
      {/* Epistemic Honesty Banner */}
      <div className="mb-4 rounded-lg border border-amber-700/60 bg-amber-950/40 px-4 py-3 text-xs text-amber-100 flex items-start gap-2.5">
        <ShieldAlert size={18} className="shrink-0 text-amber-300 mt-0.5" />
        <div>
          <div className="font-semibold text-amber-200">
            Epistemic Status: {data?.epistemic_status ?? "UNVERIFIED_NO_GCP"} — No
            Independent Accuracy % Claimed
          </div>
          <p className="mt-0.5 text-amber-100/90">
            {data?.epistemic_notice ??
              "Visual/evidence alignments are not survey-grade verification. VERIFIED status requires RTK_GNSS or SURVEY_RECORD checkpoints."}
          </p>
        </div>
      </div>

      {/* Live DB vs Static Baseline Provenance Strip */}
      {data && (
        <div className="mb-5 grid grid-cols-1 lg:grid-cols-2 gap-3">
          <div className="rounded-lg border border-emerald-800/50 bg-emerald-950/25 px-4 py-2.5 text-xs flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-emerald-200">
              <Database size={15} />
              <span>
                <strong>Live Source:</strong> {data.data_source} (Queried{" "}
                {new Date(data.queried_at).toLocaleString()})
              </span>
            </div>
            <span className="px-2 py-0.5 rounded bg-emerald-900/60 text-emerald-200 font-medium">
              PII Excluded
            </span>
          </div>

          <div className="rounded-lg border border-slate-700 bg-slate-900/80 px-4 py-2.5 text-xs text-slate-300 flex items-center gap-2">
            <Info size={15} className="shrink-0 text-sky-400" />
            <span>
              <strong>{data.reference_baseline.label}:</strong>{" "}
              {data.reference_baseline.villages} villages ·{" "}
              {data.reference_baseline.raw_bhunaksha.toLocaleString()} RAW ·{" "}
              {data.reference_baseline.candidate_v2.toLocaleString()} v2 ·{" "}
              {data.reference_baseline.pending_reviews.toLocaleString()} PENDING
            </span>
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="mb-5 rounded-lg border border-slate-800 bg-[#0f172a] p-3 flex flex-wrap items-end gap-3">
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">District</label>
          <select
            aria-label="Filter by district"
            value={districtId ?? ""}
            onChange={(e) => {
              setDistrictId(e.target.value ? Number(e.target.value) : undefined);
              setTalukaId(undefined);
              setVillageId(undefined);
            }}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Districts</option>
            {data?.districts.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Taluka</label>
          <select
            aria-label="Filter by taluka"
            value={talukaId ?? ""}
            onChange={(e) => {
              setTalukaId(e.target.value ? Number(e.target.value) : undefined);
              setVillageId(undefined);
            }}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Talukas</option>
            {data?.talukas
              .filter((t) => !districtId || t.parent_id === districtId)
              .map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Village</label>
          <select
            aria-label="Filter by village"
            value={villageId ?? ""}
            onChange={(e) =>
              setVillageId(e.target.value ? Number(e.target.value) : undefined)
            }
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Villages (117)</option>
            {data?.villages_filter
              .filter((v) => !talukaId || v.parent_id === talukaId)
              .map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} ({v.code})
                </option>
              ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Status</label>
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Statuses</option>
            <option value="HAS_PENDING">Has Pending Reviews</option>
            <option value="HAS_V2">Has Candidate v2</option>
            <option value="HAS_SEAM_CONFLICT">Has Seam Conflicts</option>
          </select>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadSummary();
          }}
          className="flex items-end gap-2"
        >
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">
              Gat Number
            </label>
            <input
              type="text"
              value={gatSearch}
              onChange={(e) => setGatSearch(e.target.value)}
              placeholder="e.g. 132"
              className="w-28 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-semibold text-white"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            Apply
          </button>
        </form>
      </div>

      {error && (
        <div
          role="alert"
          className="mb-5 rounded-lg border border-red-800 bg-red-950/60 px-4 py-3 text-sm text-red-200"
        >
          {error}
        </div>
      )}

      {/* Live KPI Cards */}
      {loading && !data ? (
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3 mb-6">
          {Array.from({ length: 12 }).map((_, i) => (
            <div
              key={i}
              className="h-20 rounded-lg border border-slate-800 bg-slate-900/60 animate-pulse"
            />
          ))}
        </div>
      ) : data ? (
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3 mb-6">
          <KpiCard label="Villages (Live)" value={data.total_villages} />
          <KpiCard
            label="RAW_BHUNAKSHA"
            value={data.raw_parcel_count}
            sub={`${data.total_parcels_all.toLocaleString()} total parcels`}
          />
          <KpiCard label="Candidate v1" value={data.candidate_v1_count} />
          <KpiCard
            label="Candidate v2"
            value={data.candidate_v2_count}
            tone="sky"
          />
          <KpiCard
            label="HUMAN_APPROVED"
            value={data.human_approved_count}
            tone="emerald"
          />
          <KpiCard
            label="Survey VERIFIED"
            value={data.verified_parcel_count}
            sub="Requires RTK/Survey"
            tone="amber"
          />
          <KpiCard
            label="Pending Reviews"
            value={data.pending_reviews}
            sub={`${data.pending_parcel_reviews.toLocaleString()} parcel / ${data.pending_seam_reviews} seam`}
            tone="amber"
          />
          <KpiCard label="P0 Critical" value={data.p0_critical_count} tone="red" />
          <KpiCard label="P1 High" value={data.p1_high_count} tone="amber" />
          <KpiCard label="P2 Medium" value={data.p2_medium_count} />
          <KpiCard
            label="Seam Conflicts"
            value={data.seam_conflicts_count}
            tone="red"
          />
          <KpiCard
            label="Survey GCPs (RTK)"
            value={data.rtk_survey_gcp_count}
            sub={`${data.visual_gcp_count} visual refs`}
            tone="amber"
          />
        </div>
      ) : null}

      {/* Village Progress Table */}
      <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">
            Village Progress ({data?.villages.length ?? 0} matching)
          </h2>
          <span className="text-xs text-slate-400">
            Live PostgreSQL aggregation · Zero PII
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/90 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2.5">Village</th>
                <th className="px-3 py-2.5">Code</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">RAW</th>
                <th className="px-3 py-2.5 text-right">v1</th>
                <th className="px-3 py-2.5 text-right">v2</th>
                <th className="px-3 py-2.5 text-right">Approved</th>
                <th className="px-3 py-2.5 text-right">Verified</th>
                <th className="px-3 py-2.5 text-right">Pending</th>
                <th className="px-3 py-2.5 text-right">Seams</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {data && data.villages.length === 0 ? (
                <tr>
                  <td
                    colSpan={10}
                    className="px-4 py-8 text-center text-slate-400"
                  >
                    No villages match the selected filters.
                  </td>
                </tr>
              ) : (
                data?.villages.map((v) => (
                  <tr key={v.village_id} className="hover:bg-slate-800/40">
                    <td className="px-3 py-2 font-medium text-slate-100">
                      {v.village_name_en}
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-400">
                      {v.village_code}
                    </td>
                    <td className="px-3 py-2">
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[11px]">
                        {v.processing_status}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {v.raw_parcels.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {v.candidate_v1.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-sky-300">
                      {v.candidate_v2.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-emerald-300">
                      {v.human_approved.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-amber-300">
                      {v.verified_parcels.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {v.pending_reviews.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-red-300">
                      {v.seam_conflicts}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}

function KpiCard({
  label,
  value,
  sub,
  tone = "default",
}: {
  label: string;
  value: number;
  sub?: string;
  tone?: "default" | "sky" | "emerald" | "amber" | "red";
}) {
  const toneClass =
    tone === "sky"
      ? "text-sky-300"
      : tone === "emerald"
        ? "text-emerald-300"
        : tone === "amber"
          ? "text-amber-300"
          : tone === "red"
            ? "text-red-300"
            : "text-slate-100";

  return (
    <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-3.5">
      <div className="text-[11px] font-medium text-slate-400">{label}</div>
      <div className={`mt-1 text-xl font-bold font-mono ${toneClass}`}>
        {value.toLocaleString()}
      </div>
      {sub && <div className="mt-0.5 text-[11px] text-slate-500">{sub}</div>}
    </div>
  );
}
