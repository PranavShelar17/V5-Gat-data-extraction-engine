"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldAlert, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  fetchReviewGcpSummary,
  ReviewGcpSummaryResponse,
  SurveyImportValidationResponse,
  SurveyPointInput,
  validateSurveyImport,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function SurveyGcpPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [gcp, setGcp] = useState<ReviewGcpSummaryResponse | null>(null);
  const [batchLabel, setBatchLabel] = useState("RTK_DRY_RUN_BATCH");
  const [filename, setFilename] = useState("survey_points.json");
  const [jsonText, setJsonText] = useState(
    JSON.stringify(
      [
        {
          point_id: "RTK_VAL_01",
          source_type: "RTK_GNSS",
          split_role: "VALIDATE",
          crs: "EPSG:4326",
          x: 74.5025,
          y: 18.2085,
          stated_accuracy_m: 0.05,
          instrument_or_method: "Trimble R12i RTK",
          survey_date: "2026-12-16",
        },
      ],
      null,
      2
    )
  );
  const [validationRes, setValidationRes] =
    useState<SurveyImportValidationResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchReviewGcpSummary(token)
      .then(setGcp)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load GCP summary")
      );
  }, [token]);

  if (authLoading || !user) return null;

  const canValidate = ["gis_engineer", "qa_approver", "admin"].includes(user.role);

  async function handleValidate(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setError(null);
    setSubmitting(true);
    try {
      const parsed = JSON.parse(jsonText) as SurveyPointInput[];
      const res = await validateSurveyImport(token, {
        batch_label: batchLabel.trim(),
        source_filename: filename.trim(),
        points: parsed,
      });
      setValidationRes(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Validation failed"
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell
      title="Survey / RTK-GNSS Control & Reference Manager"
      epistemicStatus={
        (gcp?.rtk_survey_count ?? 0) === 0
          ? "UNVERIFIED_NO_GCP"
          : "SURVEY_CHECKPOINTS_AVAILABLE"
      }
    >
      <div className="mb-4 rounded-lg border border-amber-700/60 bg-amber-950/40 px-4 py-3 text-xs text-amber-100 flex items-start gap-2.5">
        <ShieldAlert size={16} className="shrink-0 text-amber-300 mt-0.5" />
        <span>
          {gcp?.epistemic_notice ??
            "Visual references are NOT survey checkpoints. Missing RTK accuracy is reported as Not available."}
        </span>
      </div>

      {/* Live GCP & Survey Metrics */}
      <div className="mb-5 grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-2.5 text-xs">
        {[
          ["RTK / Survey", gcp?.rtk_survey_count ?? 0],
          ["Visual Refs", gcp?.visual_reference_count ?? 0],
          ["Eligible VALIDATE", gcp?.eligible_validate_count ?? 0],
          ["RMSE (m)", gcp?.rmse_m ?? "Not available"],
          ["Mean Error (m)", gcp?.mean_error_m ?? "Not available"],
          ["Median Error (m)", gcp?.median_error_m ?? "Not available"],
          ["P95 Error (m)", gcp?.p95_error_m ?? "Not available"],
          ["Max Error (m)", gcp?.max_error_m ?? "Not available"],
        ].map(([k, v]) => (
          <div key={String(k)} className="rounded-lg border border-slate-800 bg-[#0f172a] p-3">
            <div className="text-[10px] text-slate-400">{k}</div>
            <div className="mt-1 font-mono font-bold text-sm text-slate-100">{String(v)}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* FIT / VALIDATE / AUDIT Separation Table */}
        <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 text-sm font-semibold">
            Live Ground Control Classification (FIT / VALIDATE / AUDIT)
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-3 py-2">Split Role</th>
                  <th className="px-3 py-2">Source Class</th>
                  <th className="px-3 py-2">Tier</th>
                  <th className="px-3 py-2 text-right">Count</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {gcp?.breakdown.map((b, i) => (
                  <tr key={i}>
                    <td className="px-3 py-2 font-mono text-sky-300">{b.split_role}</td>
                    <td className="px-3 py-2">{b.source}</td>
                    <td className="px-3 py-2">{b.constraint_tier}</td>
                    <td className="px-3 py-2 text-right font-mono">{b.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Dry-Run Survey Import Validator */}
        <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">
              Dry-Run Survey Import Validator (Zero Geometry Mutation)
            </h2>
            <span className="text-[11px] text-slate-400">Role: {user.role}</span>
          </div>

          <form onSubmit={handleValidate} className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                value={batchLabel}
                onChange={(e) => setBatchLabel(e.target.value)}
                placeholder="Batch label"
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5"
              />
              <input
                type="text"
                value={filename}
                onChange={(e) => setFilename(e.target.value)}
                placeholder="Source filename"
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5"
              />
            </div>

            <textarea
              rows={7}
              value={jsonText}
              onChange={(e) => setJsonText(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-900 p-2 font-mono text-[11px]"
            />

            {error && (
              <div role="alert" className="rounded border border-red-800 bg-red-950/60 p-2 text-red-200">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={!canValidate || submitting}
              className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-40 px-3 py-1.5 font-semibold text-white"
            >
              <Upload size={13} />
              {submitting ? "Validating..." : "Validate Survey Batch (Dry-Run)"}
            </button>
          </form>

          {validationRes && (
            <div className="rounded border border-slate-800 bg-slate-900/70 p-3 text-xs space-y-1.5">
              <div className="font-semibold text-slate-100">
                Validated: {validationRes.validated_count} · Quarantined:{" "}
                {validationRes.quarantined_count} (Audit #{validationRes.audit_log_id})
              </div>
              {validationRes.rows.map((r) => (
                <div key={r.row_index} className="flex justify-between text-[11px] border-t border-slate-800 pt-1">
                  <span className="font-mono">{r.point_id} ({r.source_type} / {r.split_role})</span>
                  <span className={r.status === "QUARANTINED" ? "text-red-300" : "text-emerald-300"}>
                    {r.status} {r.reasons.length ? `— ${r.reasons.join("; ")}` : ""}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
