"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { ApiError, AuditLogItem, fetchAuditLogs } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function AuditLogsPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();
  const [items, setItems] = useState<AuditLogItem[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchAuditLogs(token, 50, 0)
      .then((res) => {
        setItems(res.items);
        setTotal(res.total_matching);
      })
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load audit logs")
      );
  }, [token]);

  if (authLoading || !user) return null;

  return (
    <AppShell title="Immutable Audit Log Explorer">
      {error ? (
        <div className="rounded-lg border border-red-800 bg-red-950/60 p-4 text-sm text-red-200">
          {error}
        </div>
      ) : (
        <div className="rounded-lg border border-slate-800 bg-[#0f172a] overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 text-xs text-slate-300 flex justify-between">
            <span className="font-semibold">Audit Trail (Read-Only)</span>
            <span>{total.toLocaleString()} total entries</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="px-3 py-2">ID</th>
                  <th className="px-3 py-2">Action</th>
                  <th className="px-3 py-2">Entity</th>
                  <th className="px-3 py-2">User ID</th>
                  <th className="px-3 py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {items.map((a) => (
                  <tr key={a.audit_id}>
                    <td className="px-3 py-2 font-mono">{a.audit_id}</td>
                    <td className="px-3 py-2 font-medium text-sky-300">{a.action}</td>
                    <td className="px-3 py-2">
                      {a.entity_type} #{a.entity_id}
                    </td>
                    <td className="px-3 py-2 font-mono">{a.user_id ?? "system"}</td>
                    <td className="px-3 py-2 text-slate-400">
                      {new Date(a.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </AppShell>
  );
}
