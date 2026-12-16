"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Map, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiError, fetchGeographyTree, GeographyTreeResponse } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function GeographyPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [data, setData] = useState<GeographyTreeResponse | null>(null);
  const [districtId, setDistrictId] = useState<number | undefined>();
  const [talukaId, setTalukaId] = useState<number | undefined>();
  const [villageSearch, setVillageSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const limit = 25;

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  async function loadTree(nextOffset = offset) {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchGeographyTree(token, {
        district_id: districtId,
        taluka_id: talukaId,
        village_search: villageSearch.trim() || undefined,
        limit,
        offset: nextOffset,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load geography tree");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (token) loadTree(offset);
  }, [token, districtId, talukaId, offset]);

  if (authLoading || !user) return null;

  return (
    <AppShell title="Administrative Geography Explorer">
      <div className="mb-4 rounded-lg border border-slate-800 bg-[#0f172a] p-3 flex flex-wrap items-end gap-3">
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">District</label>
          <select
            aria-label="Select district"
            value={districtId ?? ""}
            onChange={(e) => {
              setDistrictId(e.target.value ? Number(e.target.value) : undefined);
              setTalukaId(undefined);
              setOffset(0);
            }}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Districts</option>
            {data?.districts.map((d) => (
              <option key={d.district_id} value={d.district_id}>
                {d.district_name} ({d.state_name})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Taluka</label>
          <select
            aria-label="Select taluka"
            value={talukaId ?? ""}
            onChange={(e) => {
              setTalukaId(e.target.value ? Number(e.target.value) : undefined);
              setOffset(0);
            }}
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Talukas</option>
            {data?.talukas
              .filter((t) => !districtId || t.district_id === districtId)
              .map((t) => (
                <option key={t.taluka_id} value={t.taluka_id}>
                  {t.taluka_name}
                </option>
              ))}
          </select>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            setOffset(0);
            loadTree(0);
          }}
          className="flex items-end gap-2"
        >
          <div>
            <label className="block text-[11px] text-slate-400 mb-1">
              Search Village
            </label>
            <input
              type="text"
              value={villageSearch}
              onChange={(e) => setVillageSearch(e.target.value)}
              placeholder="Name or code..."
              className="w-48 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-semibold text-white"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            Search
          </button>
        </form>
      </div>

      {error && (
        <div role="alert" className="mb-4 rounded-lg border border-red-800 bg-red-950/60 p-3 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between text-xs">
          <span className="font-semibold text-slate-100">
            Villages ({data?.total_matching_villages ?? 0} matching · Live PostgreSQL)
          </span>
          <span className="text-slate-400">Zero PII</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2">Village</th>
                <th className="px-3 py-2">Taluka / District</th>
                <th className="px-3 py-2">Code</th>
                <th className="px-3 py-2 text-right">RAW</th>
                <th className="px-3 py-2 text-right">v1</th>
                <th className="px-3 py-2 text-right">v2</th>
                <th className="px-3 py-2 text-right">Pending</th>
                <th className="px-3 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {loading && !data ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-400">
                    Loading villages...
                  </td>
                </tr>
              ) : data && data.villages.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-400">
                    No villages match the selected filters.
                  </td>
                </tr>
              ) : (
                data?.villages.map((v) => (
                  <tr key={v.village_id} className="hover:bg-slate-800/40">
                    <td className="px-3 py-2 font-medium text-slate-100">
                      <Link href={`/villages/${v.village_id}`} className="text-sky-300 hover:underline">
                        {v.village_name_en}
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-slate-400">
                      {v.taluka_name} · {v.district_name}
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-400">{v.village_code}</td>
                    <td className="px-3 py-2 text-right font-mono">{v.raw_parcels.toLocaleString()}</td>
                    <td className="px-3 py-2 text-right font-mono">{v.candidate_v1.toLocaleString()}</td>
                    <td className="px-3 py-2 text-right font-mono text-sky-300">{v.candidate_v2.toLocaleString()}</td>
                    <td className="px-3 py-2 text-right font-mono text-amber-300">{v.pending_reviews}</td>
                    <td className="px-3 py-2 text-right space-x-2">
                      <Link
                        href={`/villages/${v.village_id}`}
                        className="inline-block rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                      >
                        Details
                      </Link>
                      <Link
                        href={`/map?village_id=${v.village_id}`}
                        className="inline-flex items-center gap-1 rounded bg-sky-600/20 border border-sky-500/40 px-2 py-1 text-[11px] text-sky-300 hover:bg-sky-600/30"
                      >
                        <Map size={11} /> Map
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {data && data.total_matching_villages > limit && (
          <div className="px-4 py-2.5 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
            <span>
              Showing {offset + 1}–{Math.min(offset + limit, data.total_matching_villages)} of{" "}
              {data.total_matching_villages}
            </span>
            <div className="space-x-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= data.total_matching_villages}
                onClick={() => setOffset(offset + limit)}
                className="rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
