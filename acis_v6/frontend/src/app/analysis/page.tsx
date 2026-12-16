"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Play, RefreshCw, XCircle } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  cancelDiagnosticJob,
  DiagnosticJobOut,
  DiagnosticJobType,
  fetchDashboardSummary,
  fetchDiagnosticJobs,
  GeoFilterOption,
  submitDiagnosticJob,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function AsyncAnalysisPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [jobs, setJobs] = useState<DiagnosticJobOut[]>([]);
  const [villages, setVillages] = useState<GeoFilterOption[]>([]);
  const [jobType, setJobType] = useState<DiagnosticJobType>("GEOMETRY_VALIDITY_AUDIT");
  const [scopeType, setScopeType] = useState<"TALUKA" | "VILLAGE">("TALUKA");
  const [villageId, setVillageId] = useState<number | undefined>();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  async function refreshJobs() {
    if (!token) return;
    try {
      const res = await fetchDiagnosticJobs(token, 25, 0);
      setJobs(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load diagnostic jobs");
    }
  }

  useEffect(() => {
    if (!token) return;
    refreshJobs();
    fetchDashboardSummary(token)
      .then((d) => setVillages(d.villages_filter))
      .catch(() => setVillages([]));
  }, [token]);

  if (authLoading || !user) return null;

  const canSubmit = ["gis_engineer", "qa_approver", "admin"].includes(user.role);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setSubmitting(true);
    try {
      await submitDiagnosticJob(token, {
        job_type: jobType,
        scope_type: scopeType,
        village_id: scopeType === "VILLAGE" ? villageId : undefined,
      });
      await refreshJobs();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Job submission failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCancel(jobId: string) {
    if (!token) return;
    try {
      await cancelDiagnosticJob(token, jobId);
      await refreshJobs();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Cancel failed");
    }
  }

  return (
    <AppShell title="Asynchronous Read-Only GIS Diagnostics (Redis & Celery)">
      <div className="mb-4 rounded-lg border border-sky-800/50 bg-sky-950/30 px-4 py-2.5 text-xs text-sky-200">
        All background diagnostic jobs execute read-only queries against existing tables and write
        only to <code>processing_jobs</code> and <code>audit_logs</code> (zero geometry or approval mutations).
      </div>

      <form
        onSubmit={handleSubmit}
        className="mb-5 rounded-lg border border-slate-800 bg-[#0f172a] p-4 flex flex-wrap items-end gap-3 text-xs"
      >
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Diagnostic Job Type</label>
          <select
            aria-label="Job type"
            value={jobType}
            onChange={(e) => setJobType(e.target.value as DiagnosticJobType)}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5"
          >
            <option value="GEOMETRY_VALIDITY_AUDIT">GEOMETRY_VALIDITY_AUDIT</option>
            <option value="TOPOLOGY_AND_ADJACENCY_AUDIT">TOPOLOGY_AND_ADJACENCY_AUDIT</option>
            <option value="VILLAGE_SEAM_AUDIT">VILLAGE_SEAM_AUDIT</option>
            <option value="GCP_DISTRIBUTION_AUDIT">GCP_DISTRIBUTION_AUDIT</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Scope</label>
          <select
            aria-label="Scope type"
            value={scopeType}
            onChange={(e) => setScopeType(e.target.value as "TALUKA" | "VILLAGE")}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5"
          >
            <option value="TALUKA">TALUKA (Baramati 117)</option>
            <option value="VILLAGE">SINGLE VILLAGE</option>
          </select>
        </div>

        {scopeType === "VILLAGE" && (
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">Village</label>
            <select
              aria-label="Target village"
              value={villageId ?? ""}
              onChange={(e) => setVillageId(e.target.value ? Number(e.target.value) : undefined)}
              className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5"
            >
              <option value="">Select Village...</option>
              {villages.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} ({v.code})
                </option>
              ))}
            </select>
          </div>
        )}

        <button
          type="submit"
          disabled={!canSubmit || submitting}
          className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-40 px-3 py-1.5 font-semibold text-white"
        >
          <Play size={13} />
          {submitting ? "Submitting..." : "Submit Diagnostic Job"}
        </button>

        <button
          type="button"
          onClick={refreshJobs}
          className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-slate-200"
        >
          <RefreshCw size={13} /> Refresh
        </button>
      </form>

      {error && (
        <div role="alert" className="mb-4 rounded border border-red-800 bg-red-950/60 p-3 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 text-xs font-semibold">
          Diagnostic Job Queue & Results ({jobs.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2">Job Type / Scope</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Progress</th>
                <th className="px-3 py-2">Summary / Error</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {jobs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-slate-400">
                    No async diagnostic jobs submitted yet.
                  </td>
                </tr>
              ) : (
                jobs.map((j) => (
                  <tr key={j.job_id}>
                    <td className="px-3 py-2">
                      <div className="font-mono font-semibold text-sky-300">{j.job_type}</div>
                      <div className="text-[11px] text-slate-400">{j.scope_id}</div>
                    </td>
                    <td className="px-3 py-2 font-mono">{j.status}</td>
                    <td className="px-3 py-2 font-mono">{j.progress_pct}%</td>
                    <td className="px-3 py-2 text-[11px] text-slate-300 max-w-md">
                      {j.sanitized_error ? (
                        <span className="text-red-300">{j.sanitized_error}</span>
                      ) : j.result_summary ? (
                        <code className="text-emerald-300">{JSON.stringify(j.result_summary)}</code>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {canSubmit && (j.status === "QUEUED" || j.status === "RUNNING") && (
                        <button
                          type="button"
                          onClick={() => handleCancel(j.job_id)}
                          className="inline-flex items-center gap-1 rounded border border-red-800 px-2 py-1 text-[11px] text-red-300"
                        >
                          <XCircle size={12} /> Cancel
                        </button>
                      )}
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
