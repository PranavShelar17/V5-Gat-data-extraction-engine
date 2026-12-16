"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { ApiError, fetchSystemHealth, SystemHealthResponse } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function SystemHealthPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && !user) router.replace("/login");
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchSystemHealth(token)
      .then(setHealth)
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Failed to load system health")
      );
  }, [token]);

  if (authLoading || !user) return null;

  return (
    <AppShell title="System Health & Configuration">
      {error ? (
        <div className="rounded-lg border border-red-800 bg-red-950/60 p-4 text-sm text-red-200">
          {error}
        </div>
      ) : health ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-3xl">
          {[
            ["Status", health.status],
            ["Environment", health.environment],
            ["Database", `${health.database_name} (connected: ${health.database_connected})`],
            ["PostGIS Version", health.postgis_version ?? "unknown"],
            ["Alembic Revision", health.alembic_revision ?? "unknown"],
            ["ACIS_AUTH_SECRET Configured", String(health.auth_secret_configured)],
            ["token_revocations Table", String(health.token_revocations_table_present)],
            ["Active Admin Count", String(health.active_admin_count)],
          ].map(([k, v]) => (
            <div key={k} className="rounded-lg border border-slate-800 bg-[#0f172a] p-4">
              <div className="text-xs text-slate-400">{k}</div>
              <div className="mt-1 text-sm font-semibold font-mono text-slate-100">{v}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="text-sm text-slate-400">Loading system health...</div>
      )}
    </AppShell>
  );
}
