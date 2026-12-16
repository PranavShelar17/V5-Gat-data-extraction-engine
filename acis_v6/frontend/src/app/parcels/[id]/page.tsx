"use client";

import React, { use, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Map, ShieldAlert } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiError, fetchParcelDetail, ParcelDetailResponse } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function ParcelDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [detail, setDetail] = useState<ParcelDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchParcelDetail(token, Number(id))
      .then(setDetail)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load parcel")
      );
  }, [token, id]);

  if (authLoading || !user) return null;

  return (
    <AppShell title={detail ? `Parcel Gat ${detail.gat_no}` : "Parcel Detail"}>
      <div className="mb-4 flex items-center justify-between">
        <Link
          href="/parcels"
          className="inline-flex items-center gap-1.5 text-xs text-sky-300 hover:underline"
        >
          <ArrowLeft size={14} /> Back to Parcel Explorer
        </Link>
        {detail && (
          <Link
            href={`/map?village_id=${detail.village_id}&parcel_id=${detail.parcel_id}`}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-semibold text-white"
          >
            <Map size={14} /> Highlight on Map
          </Link>
        )}
      </div>

      {error ? (
        <div className="rounded-lg border border-red-800 bg-red-950/60 p-4 text-sm text-red-200">
          {error}
        </div>
      ) : !detail ? (
        <div className="text-sm text-slate-400">Loading parcel detail...</div>
      ) : (
        <div className="space-y-5">
          <div className="rounded-lg border border-amber-700/60 bg-amber-950/40 px-4 py-2.5 text-xs text-amber-200 flex items-start gap-2">
            <ShieldAlert size={16} className="shrink-0 mt-0.5" />
            <span>{detail.epistemic_note}</span>
          </div>

          {/* Core Non-Sensitive Metadata */}
          <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4 grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
            <div>
              <div className="text-slate-400">Gat No / Parcel ID</div>
              <div className="font-mono font-semibold text-slate-100 mt-0.5">
                {detail.gat_no} (#{detail.parcel_id})
              </div>
            </div>
            <div>
              <div className="text-slate-400">Village</div>
              <div className="font-medium text-slate-100 mt-0.5">
                {detail.village_name_en} ({detail.village_code})
              </div>
            </div>
            <div>
              <div className="text-slate-400">Current Stage / Review</div>
              <div className="font-mono text-sky-300 mt-0.5">
                {detail.current_stage ?? "—"} · {detail.pending_review_decision ?? "NONE"}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Source Recorded Area (Ha)</div>
              <div className="font-mono text-slate-100 mt-0.5">
                {detail.recorded_area_ha !== null ? detail.recorded_area_ha.toFixed(4) : "—"}
              </div>
              <div className="text-[10px] text-slate-500">{detail.recorded_area_note}</div>
            </div>
          </div>

          {/* Geometry Version Comparison */}
          <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
            <div className="px-4 py-2.5 border-b border-slate-800 text-sm font-semibold">
              Geometry Version Lineage & Comparison
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="px-3 py-2">Stage</th>
                    <th className="px-3 py-2">Ver</th>
                    <th className="px-3 py-2">Current</th>
                    <th className="px-3 py-2 text-right">Geom Area (sq m)</th>
                    <th className="px-3 py-2 text-right">Delta %</th>
                    <th className="px-3 py-2">Valid</th>
                    <th className="px-3 py-2">Authority</th>
                    <th className="px-3 py-2">Source Hash</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {detail.versions.map((v) => (
                    <tr key={v.geom_version_id}>
                      <td className="px-3 py-2 font-mono text-sky-300">{v.stage}</td>
                      <td className="px-3 py-2 font-mono">v{v.version_no}</td>
                      <td className="px-3 py-2">{v.is_current ? "YES" : "NO"}</td>
                      <td className="px-3 py-2 text-right font-mono">{v.area_sqm.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right font-mono">
                        {v.area_change_pct !== null ? `${v.area_change_pct.toFixed(2)}%` : "—"}
                      </td>
                      <td className="px-3 py-2">{v.is_valid_geom ? "VALID" : "INVALID"}</td>
                      <td className="px-3 py-2">{v.source_authority}</td>
                      <td className="px-3 py-2 font-mono text-slate-400">
                        {v.source_hash.slice(0, 12)}...
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Adjacencies */}
            <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4">
              <h3 className="text-sm font-semibold mb-2">
                Planar Adjacencies ({detail.adjacencies.length})
              </h3>
              {detail.adjacencies.length === 0 ? (
                <p className="text-xs text-slate-400">No planar adjacency records.</p>
              ) : (
                <div className="space-y-1.5 text-xs max-h-64 overflow-y-auto">
                  {detail.adjacencies.map((a) => (
                    <div
                      key={a.adjacency_id}
                      className="flex items-center justify-between rounded border border-slate-800 bg-slate-900/60 px-3 py-1.5"
                    >
                      <span>
                        <Link
                          href={`/parcels/${a.neighbor_parcel_id}`}
                          className="font-mono text-sky-300 hover:underline"
                        >
                          Gat {a.neighbor_gat_no ?? a.neighbor_parcel_id}
                        </Link>{" "}
                        <span className="text-slate-400">
                          · {a.adjacency_type}
                          {a.is_cross_village ? " (Cross-Village)" : ""}
                        </span>
                      </span>
                      <span className="font-mono text-slate-300">
                        {a.shared_boundary_len_m !== null
                          ? `${a.shared_boundary_len_m.toFixed(1)} m`
                          : "—"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Quality & Topology Issues */}
            <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4">
              <h3 className="text-sm font-semibold mb-2">
                Quality ({detail.quality_issues.length}) & Topology ({detail.topology_issues.length}) Diagnostics
              </h3>
              {detail.quality_issues.length === 0 && detail.topology_issues.length === 0 ? (
                <p className="text-xs text-slate-400">No quality or topology issues flagged.</p>
              ) : (
                <div className="space-y-1.5 text-xs max-h-64 overflow-y-auto">
                  {detail.quality_issues.map((q) => (
                    <div
                      key={`q-${q.issue_id}`}
                      className="rounded border border-slate-800 bg-slate-900/60 px-3 py-1.5"
                    >
                      <span className="font-semibold text-amber-300">
                        [Quality · {q.severity}] {q.issue_category}
                      </span>
                      {q.diagnostic_msg && (
                        <div className="text-slate-400 mt-0.5">{q.diagnostic_msg}</div>
                      )}
                    </div>
                  ))}
                  {detail.topology_issues.map((t) => (
                    <div
                      key={`t-${t.topo_issue_id}`}
                      className="rounded border border-slate-800 bg-slate-900/60 px-3 py-1.5"
                    >
                      <span className="font-semibold text-red-300">
                        [Topology · {t.severity}] {t.issue_type}
                      </span>
                      {t.diagnostic_msg && (
                        <div className="text-slate-400 mt-0.5">{t.diagnostic_msg}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
