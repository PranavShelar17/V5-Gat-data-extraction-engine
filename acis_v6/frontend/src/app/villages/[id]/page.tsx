"use client";

import React, { use, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Map, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  fetchVillageDetail,
  ParcelSearchResponse,
  searchParcels,
  VillageDetailResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function VillageDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [detail, setDetail] = useState<VillageDetailResponse | null>(null);
  const [gatQuery, setGatQuery] = useState("");
  const [parcels, setParcels] = useState<ParcelSearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchVillageDetail(token, Number(id))
      .then(setDetail)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load village")
      );
    searchParcels(token, { village_id: Number(id), limit: 25, offset: 0 })
      .then(setParcels)
      .catch(() => setParcels(null));
  }, [token, id]);

  async function handleGatSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    const res = await searchParcels(token, {
      village_id: Number(id),
      gat_no: gatQuery.trim() || undefined,
      limit: 25,
      offset: 0,
    });
    setParcels(res);
  }

  if (authLoading || !user) return null;

  return (
    <AppShell
      title={detail ? `Village: ${detail.village_name_en}` : "Village Details"}
      epistemicStatus={detail?.epistemic_status}
    >
      <div className="mb-4 flex items-center justify-between">
        <Link
          href="/geography"
          className="inline-flex items-center gap-1.5 text-xs text-sky-300 hover:underline"
        >
          <ArrowLeft size={14} /> Back to Geography Explorer
        </Link>
        {detail && (
          <Link
            href={`/map?village_id=${detail.village_id}`}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-semibold text-white"
          >
            <Map size={14} /> Open Village in Map
          </Link>
        )}
      </div>

      {error ? (
        <div className="rounded-lg border border-red-800 bg-red-950/60 p-4 text-sm text-red-200">
          {error}
        </div>
      ) : !detail ? (
        <div className="text-sm text-slate-400">Loading village details...</div>
      ) : (
        <div className="space-y-5">
          <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4">
            <div className="flex flex-wrap justify-between gap-2 mb-3">
              <div>
                <h2 className="text-base font-semibold text-slate-100">
                  {detail.village_name_en}{" "}
                  {detail.village_name_mr ? `(${detail.village_name_mr})` : ""}
                </h2>
                <p className="text-xs text-slate-400">
                  {detail.taluka_name} Taluka · {detail.district_name} District ·
                  Code: <span className="font-mono">{detail.village_code}</span> · UTM EPSG:
                  {detail.utm_epsg}
                </p>
              </div>
              <span className="self-start px-2.5 py-1 rounded bg-slate-800 border border-slate-700 text-xs text-slate-200">
                {detail.processing_status}
              </span>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3 text-xs">
              {[
                ["RAW Parcels", detail.raw_parcels],
                ["Candidate v1", detail.candidate_v1],
                ["Candidate v2", detail.candidate_v2],
                ["HUMAN_APPROVED", detail.human_approved],
                ["VERIFIED", detail.verified_parcels],
                ["Pending Reviews", detail.pending_reviews],
                ["Seam Conflicts", detail.seam_conflicts],
              ].map(([k, v]) => (
                <div key={String(k)} className="rounded border border-slate-800 bg-slate-900/70 p-2.5">
                  <div className="text-[11px] text-slate-400">{k}</div>
                  <div className="mt-1 text-base font-bold font-mono text-slate-100">
                    {Number(v).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {/* Quality Indicators */}
            <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-4">
              <h3 className="text-sm font-semibold text-slate-100 mb-3">
                Geometry Quality Indicators
              </h3>
              {detail.quality_summary.length === 0 ? (
                <p className="text-xs text-slate-400">No quality issues recorded.</p>
              ) : (
                <div className="space-y-2 text-xs">
                  {detail.quality_summary.map((q, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between rounded border border-slate-800 bg-slate-900/60 px-3 py-2"
                    >
                      <span className="text-slate-200">
                        {q.issue_category}{" "}
                        <span className="text-[10px] text-amber-300">({q.severity})</span>
                      </span>
                      <span className="font-mono font-semibold text-slate-100">
                        {q.count}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Gat Search in Village */}
            <div className="lg:col-span-2 rounded-lg border border-slate-800 bg-[#0f172a] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <h3 className="text-sm font-semibold text-slate-100">
                  Parcels in {detail.village_name_en} ({parcels?.total_matching ?? 0})
                </h3>
                <form onSubmit={handleGatSearch} className="flex gap-2">
                  <input
                    type="text"
                    value={gatQuery}
                    onChange={(e) => setGatQuery(e.target.value)}
                    placeholder="Filter Gat no..."
                    className="w-36 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded bg-sky-600 px-2.5 py-1 text-xs font-semibold text-white"
                  >
                    <Search size={12} /> Find
                  </button>
                </form>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="px-2.5 py-2">Gat No</th>
                      <th className="px-2.5 py-2">Kind</th>
                      <th className="px-2.5 py-2">Current Stage</th>
                      <th className="px-2.5 py-2">Versions</th>
                      <th className="px-2.5 py-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {parcels?.items.map((p) => (
                      <tr key={p.parcel_id} className="hover:bg-slate-800/40">
                        <td className="px-2.5 py-1.5 font-mono font-semibold text-sky-300">
                          <Link href={`/parcels/${p.parcel_id}`} className="hover:underline">
                            {p.gat_no}
                          </Link>
                        </td>
                        <td className="px-2.5 py-1.5 text-slate-300">{p.parcel_kind}</td>
                        <td className="px-2.5 py-1.5 font-mono text-slate-300">
                          {p.current_stage ?? "—"}
                        </td>
                        <td className="px-2.5 py-1.5 text-[11px]">
                          RAW {p.has_v1 ? "· v1" : ""} {p.has_v2 ? "· v2" : ""}{" "}
                          {p.has_human_approved ? "· APPROVED" : ""}
                        </td>
                        <td className="px-2.5 py-1.5 text-right space-x-2">
                          <Link
                            href={`/parcels/${p.parcel_id}`}
                            className="text-sky-300 hover:underline"
                          >
                            Inspect
                          </Link>
                          <Link
                            href={`/map?village_id=${p.village_id}&parcel_id=${p.parcel_id}`}
                            className="text-emerald-300 hover:underline"
                          >
                            Map
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
