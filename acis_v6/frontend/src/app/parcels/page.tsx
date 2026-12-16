"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, Map, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  fetchDashboardSummary,
  GeoFilterOption,
  ParcelSearchResponse,
  searchParcels,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function ParcelExplorerPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();

  const [gatNo, setGatNo] = useState("");
  const [villageId, setVillageId] = useState<number | undefined>();
  const [villages, setVillages] = useState<GeoFilterOption[]>([]);
  const [res, setRes] = useState<ParcelSearchResponse | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const limit = 25;

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchDashboardSummary(token)
      .then((d) => setVillages(d.villages_filter))
      .catch(() => setVillages([]));
  }, [token]);

  async function runSearch(nextOffset = 0) {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const out = await searchParcels(token, {
        gat_no: gatNo.trim() || undefined,
        village_id: villageId,
        limit,
        offset: nextOffset,
      });
      setRes(out);
      setOffset(nextOffset);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Parcel search failed");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (token) runSearch(0);
  }, [token]);

  if (authLoading || !user) return null;

  return (
    <AppShell title="Gat & Parcel Explorer">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          runSearch(0);
        }}
        className="mb-4 rounded-lg border border-slate-800 bg-[#0f172a] p-3 flex flex-wrap items-end gap-3"
      >
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Gat Number</label>
          <input
            type="text"
            value={gatNo}
            onChange={(e) => setGatNo(e.target.value)}
            placeholder="e.g. 132"
            className="w-40 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          />
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">
            Village Context
          </label>
          <select
            aria-label="Filter parcels by village"
            value={villageId ?? ""}
            onChange={(e) =>
              setVillageId(e.target.value ? Number(e.target.value) : undefined)
            }
            className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
          >
            <option value="">All 117 Villages</option>
            {villages.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} ({v.code})
              </option>
            ))}
          </select>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded bg-sky-600 hover:bg-sky-500 px-3 py-1.5 text-xs font-semibold text-white"
        >
          <Search size={13} /> Search Parcels
        </button>
      </form>

      {res?.ambiguous_across_villages && (
        <div className="mb-4 rounded-lg border border-amber-700/60 bg-amber-950/40 px-4 py-2.5 text-xs text-amber-200 flex items-center gap-2">
          <AlertTriangle size={15} className="shrink-0" />
          <span>
            Matching Gat numbers appear across multiple villages. Verify the
            village name before selecting a parcel.
          </span>
        </div>
      )}

      {error && (
        <div role="alert" className="mb-4 rounded-lg border border-red-800 bg-red-950/60 p-3 text-xs text-red-200">
          {error}
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex justify-between text-xs">
          <span className="font-semibold text-slate-100">
            {res?.total_matching.toLocaleString() ?? 0} Matching Parcels
          </span>
          <span className="text-slate-400">Read-Only · Zero PII</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2">Gat No</th>
                <th className="px-3 py-2">Village</th>
                <th className="px-3 py-2">Kind</th>
                <th className="px-3 py-2">Current Stage</th>
                <th className="px-3 py-2">Versions</th>
                <th className="px-3 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {res && res.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                    No parcels match your search criteria.
                  </td>
                </tr>
              ) : (
                res?.items.map((p) => (
                  <tr key={p.parcel_id} className="hover:bg-slate-800/40">
                    <td className="px-3 py-2 font-mono font-semibold text-sky-300">
                      <Link href={`/parcels/${p.parcel_id}`} className="hover:underline">
                        {p.gat_no}
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-slate-100">
                      {p.village_name_en}{" "}
                      <span className="text-slate-500 font-mono">({p.village_code})</span>
                    </td>
                    <td className="px-3 py-2 text-slate-300">{p.parcel_kind}</td>
                    <td className="px-3 py-2 font-mono text-slate-300">
                      {p.current_stage ?? "—"}
                    </td>
                    <td className="px-3 py-2 text-[11px]">
                      RAW {p.has_v1 ? "· v1" : ""} {p.has_v2 ? "· v2" : ""}{" "}
                      {p.has_human_approved ? "· APPROVED" : ""}
                    </td>
                    <td className="px-3 py-2 text-right space-x-2">
                      <Link
                        href={`/parcels/${p.parcel_id}`}
                        className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200"
                      >
                        Details
                      </Link>
                      <Link
                        href={`/map?village_id=${p.village_id}&parcel_id=${p.parcel_id}`}
                        className="inline-flex items-center gap-1 rounded bg-sky-600/20 border border-sky-500/40 px-2 py-1 text-[11px] text-sky-300"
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

        {res && res.total_matching > limit && (
          <div className="px-4 py-2.5 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
            <span>
              Showing {offset + 1}–{Math.min(offset + limit, res.total_matching)} of{" "}
              {res.total_matching.toLocaleString()}
            </span>
            <div className="space-x-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => runSearch(Math.max(0, offset - limit))}
                className="rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= res.total_matching}
                onClick={() => runSearch(offset + limit)}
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
