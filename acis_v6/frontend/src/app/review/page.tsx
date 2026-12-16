"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, ShieldAlert } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ReviewMapCompare } from "@/components/ReviewMapCompare";
import {
  ApiError,
  fetchReviewConfig,
  fetchReviewDashboard,
  fetchReviewGcpSummary,
  fetchReviewParcelComparison,
  fetchReviewQueue,
  ReviewConfigResponse,
  ReviewDashboardResponse,
  ReviewGcpSummaryResponse,
  ReviewParcelComparisonResponse,
  ReviewQueueItem,
  ReviewQueueResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function HumanReviewWorkbenchPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [config, setConfig] = useState<ReviewConfigResponse | null>(null);
  const [dash, setDash] = useState<ReviewDashboardResponse | null>(null);
  const [gcpSummary, setGcpSummary] = useState<ReviewGcpSummaryResponse | null>(null);
  const [queue, setQueue] = useState<ReviewQueueResponse | null>(null);
  const [selectedItem, setSelectedItem] = useState<ReviewQueueItem | null>(null);
  const [comparison, setComparison] = useState<ReviewParcelComparisonResponse | null>(null);

  const [villageCode, setVillageCode] = useState("");
  const [priorityTier, setPriorityTier] = useState("");
  const [decision, setDecision] = useState("PENDING");
  const [hasV2Only, setHasV2Only] = useState(false);
  const [gatSearch, setGatSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [activeTab, setActiveTab] = useState<"map" | "diff" | "gcp" | "history">("map");
  const [reason, setReason] = useState("");
  const [selectedVersionNo, setSelectedVersionNo] = useState<1 | 2>(1);
  const [error, setError] = useState<string | null>(null);
  const limit = 25;

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchReviewConfig(token).then(setConfig).catch(() => null);
    fetchReviewDashboard(token).then(setDash).catch(() => null);
    fetchReviewGcpSummary(token).then(setGcpSummary).catch(() => null);
  }, [token]);

  async function loadQueue(nextOffset = 0) {
    if (!token) return;
    setError(null);
    try {
      const res = await fetchReviewQueue(token, {
        village_code: villageCode || undefined,
        priority_tier: priorityTier || undefined,
        decision,
        has_v2_only: hasV2Only,
        gat_search: gatSearch.trim() || undefined,
        limit,
        offset: nextOffset,
      });
      setQueue(res);
      setOffset(nextOffset);
      const firstParcel = res.items.find((i) => i.parcel_id !== null) ?? null;
      if (firstParcel && (!selectedItem || !res.items.some((i) => i.review_id === selectedItem.review_id))) {
        selectItem(firstParcel);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load review queue");
    }
  }

  async function selectItem(item: ReviewQueueItem) {
    setSelectedItem(item);
    if (!token || !item.parcel_id) {
      setComparison(null);
      return;
    }
    try {
      const comp = await fetchReviewParcelComparison(token, item.parcel_id);
      setComparison(comp);
      setSelectedVersionNo(comp.candidate_v2 ? 2 : 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load parcel comparison");
    }
  }

  useEffect(() => {
    if (token) loadQueue(0);
  }, [token, villageCode, priorityTier, decision, hasV2Only]);

  if (authLoading || !user) return null;

  const decisionsDisabled = !(config?.review_decisions_enabled ?? false);
  const canTriageRole = ["operator", "gis_engineer", "qa_approver", "admin"].includes(user.role);
  const canApproveRole = ["gis_engineer", "qa_approver", "admin"].includes(user.role);

  return (
    <AppShell
      title="MapLibre Human Review Workbench"
      epistemicStatus="UNVERIFIED_NO_GCP"
    >
      {/* Production Restriction Banner */}
      <div className="mb-4 rounded-lg border border-red-700/70 bg-red-950/50 px-4 py-3 text-xs text-red-100 flex items-start gap-2.5">
        <Lock size={16} className="shrink-0 text-red-300 mt-0.5" />
        <div>
          <div className="font-semibold text-red-200">
            Production Decision Execution Disabled (Read-Only Inspection Mode)
          </div>
          <p className="mt-0.5">
            {config?.restriction_notice ??
              "Review decisions are disabled in this environment. Implementation and validation are permitted only using isolated test data until separate production authorization is granted."}
          </p>
        </div>
      </div>

      {/* Live Review Summary Strip */}
      {dash && (
        <div className="mb-4 grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-2 text-xs">
          {[
            ["Pending Total", dash.pending_total],
            ["Parcel Pending", dash.pending_parcel_reviews],
            ["Seam Pending", dash.pending_seam_reviews],
            ["P0 Critical", dash.p0_critical_count],
            ["P1 High", dash.p1_high_count],
            ["P2 Medium", dash.p2_medium_count],
            ["HUMAN_APPROVED", dash.human_approved_geom_count],
            ["VERIFIED", dash.verified_survey_count],
          ].map(([lbl, val]) => (
            <div key={String(lbl)} className="rounded border border-slate-800 bg-[#0f172a] p-2.5">
              <div className="text-[10px] text-slate-400">{lbl}</div>
              <div className="font-mono font-bold text-sm text-slate-100 mt-0.5">
                {Number(val).toLocaleString()}
              </div>
            </div>
          ))}
        </div>
      )}

      {error && (
        <div role="alert" className="mb-4 rounded border border-red-800 bg-red-950/60 p-3 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left Queue Sidebar */}
        <div className="xl:col-span-4 rounded-lg border border-slate-800 bg-[#0f172a] flex flex-col max-h-[760px]">
          <div className="p-3 border-b border-slate-800 space-y-2">
            <div className="text-xs font-semibold text-slate-100 flex justify-between">
              <span>Review Queue ({queue?.total_matching.toLocaleString() ?? 0})</span>
              <span className="text-slate-400">Role: {user.role}</span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <select
                aria-label="Filter village"
                value={villageCode}
                onChange={(e) => setVillageCode(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs"
              >
                <option value="">All Villages</option>
                {dash?.villages.map((v) => (
                  <option key={v.village_id} value={v.village_code}>
                    {v.village_name_en}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter priority"
                value={priorityTier}
                onChange={(e) => setPriorityTier(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs"
              >
                <option value="">All Priorities</option>
                <option value="P0_CRITICAL">P0_CRITICAL</option>
                <option value="P1_HIGH">P1_HIGH</option>
                <option value="P2_MEDIUM">P2_MEDIUM</option>
              </select>
              <select
                aria-label="Filter decision"
                value={decision}
                onChange={(e) => setDecision(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs"
              >
                <option value="PENDING">PENDING</option>
                <option value="APPROVED">APPROVED</option>
                <option value="REJECTED">REJECTED</option>
                <option value="GCP_PINNED">GCP_PINNED</option>
              </select>
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 px-1">
                <input
                  type="checkbox"
                  checked={hasV2Only}
                  onChange={(e) => setHasV2Only(e.target.checked)}
                />
                v2 Proposals Only
              </label>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                loadQueue(0);
              }}
              className="flex gap-1.5"
            >
              <input
                type="text"
                value={gatSearch}
                onChange={(e) => setGatSearch(e.target.value)}
                placeholder="Search Gat number..."
                className="flex-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs"
              />
              <button
                type="submit"
                className="rounded bg-sky-600 px-2.5 py-1 text-xs font-semibold text-white"
              >
                Filter
              </button>
            </form>
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
            {queue?.items.map((item) => (
              <button
                key={item.review_id}
                type="button"
                onClick={() => selectItem(item)}
                className={`w-full text-left rounded border p-2.5 text-xs transition-colors ${
                  selectedItem?.review_id === item.review_id
                    ? "border-sky-500 bg-sky-950/30"
                    : "border-slate-800 bg-slate-900/60 hover:bg-slate-800/50"
                }`}
              >
                <div className="flex justify-between font-semibold">
                  <span className="text-slate-100">
                    {item.gat_no ? `Gat ${item.gat_no}` : `Seam #${item.seam_id}`} ·{" "}
                    {item.village_name_en}
                  </span>
                  <span className="text-amber-300">{item.priority_tier}</span>
                </div>
                <div className="mt-1 text-[11px] text-slate-400 flex justify-between">
                  <span>
                    #{item.review_id} · {item.decision}
                    {item.has_v2_proposal ? " · V2" : ""}
                  </span>
                  <span>{item.validation_status}</span>
                </div>
              </button>
            ))}
          </div>

          {queue && queue.total_matching > limit && (
            <div className="p-2 border-t border-slate-800 flex justify-between text-xs text-slate-400">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => loadQueue(Math.max(0, offset - limit))}
                className="rounded border border-slate-700 px-2 py-1 disabled:opacity-40"
              >
                Prev
              </button>
              <span>
                {offset + 1}–{Math.min(offset + limit, queue.total_matching)} /{" "}
                {queue.total_matching}
              </span>
              <button
                type="button"
                disabled={offset + limit >= queue.total_matching}
                onClick={() => loadQueue(offset + limit)}
                className="rounded border border-slate-700 px-2 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </div>

        {/* Main Comparison & Decision Panel */}
        <div className="xl:col-span-8 space-y-4">
          {!comparison ? (
            <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-6 text-xs text-slate-400">
              Select a parcel review item from the queue to inspect RAW vs V1 vs V2 geometry comparison.
            </div>
          ) : (
            <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-slate-100">
                    Gat {comparison.gat_no} — {comparison.village_name_en} (Review #
                    {comparison.review_id})
                  </h2>
                  <p className="text-[11px] text-slate-400">
                    {comparison.explanation} · Accuracy Claim:{" "}
                    <span className="text-amber-300">{comparison.positional_accuracy_claim}</span>
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5 text-[10px] font-semibold">
                  <span className="px-2 py-0.5 rounded bg-amber-950/70 border border-amber-700 text-amber-300">
                    RAW SOURCE GEOMETRY
                  </span>
                  {comparison.candidate_v1 && (
                    <span className="px-2 py-0.5 rounded bg-cyan-950/70 border border-cyan-700 text-cyan-300">
                      V1 CANDIDATE
                    </span>
                  )}
                  {comparison.candidate_v2 && (
                    <span className="px-2 py-0.5 rounded bg-purple-950/70 border border-purple-700 text-purple-300">
                      V2 CANDIDATE
                    </span>
                  )}
                  {comparison.human_approved && (
                    <span className="px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-700 text-emerald-300">
                      HUMAN APPROVED
                    </span>
                  )}
                </div>
              </div>

              {/* Sub-navigation Tabs */}
              <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 text-xs">
                {[
                  ["map", "MapLibre Comparison"],
                  ["diff", "Difference Analysis"],
                  ["gcp", "GCP & Survey Reference"],
                  ["history", "Audit & Review History"],
                ].map(([k, lbl]) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => setActiveTab(k as typeof activeTab)}
                    className={`rounded px-3 py-1 font-medium ${
                      activeTab === k
                        ? "bg-sky-600 text-white"
                        : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>

              {activeTab === "map" && <ReviewMapCompare comparison={comparison} />}

              {activeTab === "diff" && (
                <div className="space-y-3 text-xs">
                  <div className="overflow-x-auto">
                    <table className="w-full text-left">
                      <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                        <tr>
                          <th className="px-3 py-2">Label</th>
                          <th className="px-3 py-2 text-right">Area (sq m)</th>
                          <th className="px-3 py-2 text-right">Area Delta %</th>
                          <th className="px-3 py-2 text-right">UTM Clearance (m)</th>
                          <th className="px-3 py-2">Valid</th>
                          <th className="px-3 py-2">Authority</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800">
                        {([
                          ["RAW SOURCE GEOMETRY", comparison.raw_version],
                          ["V1 CANDIDATE", comparison.candidate_v1],
                          ["V2 CANDIDATE", comparison.candidate_v2],
                          ["HUMAN APPROVED", comparison.human_approved],
                        ] as [string, typeof comparison.candidate_v1][])
                          .filter(([, v]) => v !== null)
                          .map(([lbl, ver]) => {
                            const v = ver!;
                            return (
                              <tr key={String(lbl)}>
                                <td className="px-3 py-2 font-semibold">{String(lbl)}</td>
                                <td className="px-3 py-2 text-right font-mono">
                                  {v.area_sqm.toFixed(2)}
                                </td>
                                <td className="px-3 py-2 text-right font-mono">
                                  {v.area_change_pct !== null
                                    ? `${v.area_change_pct.toFixed(2)}%`
                                    : "Not available"}
                                </td>
                                <td className="px-3 py-2 text-right font-mono">
                                  {v.utm_clearance_m.toFixed(3)}
                                </td>
                                <td className="px-3 py-2">{v.is_valid_geom ? "VALID" : "INVALID"}</td>
                                <td className="px-3 py-2">{v.source_authority}</td>
                              </tr>
                            );
                          })}
                      </tbody>
                    </table>
                  </div>
                  <div className="rounded border border-slate-800 bg-slate-900/60 p-3 text-[11px] text-slate-300">
                    Adjacent Neighbor Polygons Rendered: {comparison.neighbors_geojson.length} ·
                    Seam Diagnostics: {comparison.seam_diagnostics.length} · Survey Positional
                    Error: <span className="text-amber-300">Not available (0 RTK checkpoints)</span>
                  </div>
                </div>
              )}

              {activeTab === "gcp" && (
                <div className="space-y-3 text-xs">
                  <div className="rounded border border-amber-700/60 bg-amber-950/40 p-3 text-amber-200 flex items-start gap-2">
                    <ShieldAlert size={16} className="shrink-0 mt-0.5" />
                    <span>{gcpSummary?.epistemic_notice}</span>
                  </div>
                  <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
                    {[
                      ["RTK / Survey", gcpSummary?.rtk_survey_count ?? 0],
                      ["Visual Refs", gcpSummary?.visual_reference_count ?? 0],
                      ["Eligible VALIDATE", gcpSummary?.eligible_validate_count ?? 0],
                      ["RMSE (m)", gcpSummary?.rmse_m ?? "Not available"],
                      ["P95 Error (m)", gcpSummary?.p95_error_m ?? "Not available"],
                    ].map(([k, v]) => (
                      <div key={String(k)} className="rounded border border-slate-800 bg-slate-900 p-2.5">
                        <div className="text-[10px] text-slate-400">{k}</div>
                        <div className="font-mono font-semibold mt-0.5">{String(v)}</div>
                      </div>
                    ))}
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left">
                      <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                        <tr>
                          <th className="px-3 py-2">Split Role</th>
                          <th className="px-3 py-2">Source</th>
                          <th className="px-3 py-2">Tier</th>
                          <th className="px-3 py-2 text-right">Count</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800">
                        {gcpSummary?.breakdown.map((b, i) => (
                          <tr key={i}>
                            <td className="px-3 py-1.5 font-mono">{b.split_role}</td>
                            <td className="px-3 py-1.5">{b.source}</td>
                            <td className="px-3 py-1.5">{b.constraint_tier}</td>
                            <td className="px-3 py-1.5 text-right font-mono">{b.count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {activeTab === "history" && (
                <div className="space-y-2 text-xs">
                  {comparison.audit_history.length === 0 ? (
                    <p className="text-slate-400">
                      No review decision audit records recorded yet for Review #{comparison.review_id}.
                    </p>
                  ) : (
                    comparison.audit_history.map((a, idx) => (
                      <div key={idx} className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
                        <pre className="text-[11px] text-slate-300 whitespace-pre-wrap">
                          {JSON.stringify(a, null, 2)}
                        </pre>
                      </div>
                    ))
                  )}
                </div>
              )}

              {/* Decision Controls — Strictly Disabled in Production */}
              <div className="border-t border-slate-800 pt-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-slate-200">
                    Reviewer Decision Controls (Role: {user.role})
                  </span>
                  <div className="flex items-center gap-2">
                    <label className="text-slate-400">Candidate Version:</label>
                    <select
                      aria-label="Select candidate version"
                      disabled={decisionsDisabled}
                      value={selectedVersionNo}
                      onChange={(e) => setSelectedVersionNo(Number(e.target.value) as 1 | 2)}
                      className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs disabled:opacity-50"
                    >
                      <option value={1}>V1 CANDIDATE</option>
                      {comparison.candidate_v2 && <option value={2}>V2 CANDIDATE</option>}
                    </select>
                  </div>
                </div>

                <textarea
                  disabled={decisionsDisabled}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Decision execution is disabled in this environment pending separate production authorization."
                  rows={2}
                  className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs disabled:opacity-50"
                />

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={decisionsDisabled || !canApproveRole}
                    className="rounded bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    APPROVE
                  </button>
                  <button
                    type="button"
                    disabled={decisionsDisabled || !canTriageRole}
                    className="rounded bg-red-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    REJECT
                  </button>
                  <button
                    type="button"
                    disabled={decisionsDisabled || !canTriageRole}
                    className="rounded bg-amber-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    REQUEST_INVESTIGATION
                  </button>
                  <button
                    type="button"
                    disabled={decisionsDisabled || !canApproveRole}
                    className="rounded bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    PIN_GCP
                  </button>
                  <button
                    type="button"
                    disabled={decisionsDisabled || !canApproveRole}
                    className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 disabled:opacity-40 disabled:cursor-not-allowed"
                  >
                    ROLLBACK
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
