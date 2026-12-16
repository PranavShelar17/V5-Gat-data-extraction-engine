"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { MapWorkspace } from "@/components/MapWorkspace";
import {
  ExecutiveDashboardSummary,
  fetchDashboardSummary,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function MapPage() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();
  const [summary, setSummary] = useState<ExecutiveDashboardSummary | null>(null);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    if (!token) return;
    fetchDashboardSummary(token)
      .then(setSummary)
      .catch(() => setSummary(null));
  }, [token]);

  if (authLoading || !user || !token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#0b1120] text-slate-400 text-sm">
        Loading GIS Map Workspace...
      </div>
    );
  }

  return (
    <AppShell
      title="GIS Map Workspace (PostGIS MVT)"
      epistemicStatus={summary?.epistemic_status}
    >
      <MapWorkspace token={token} summary={summary} />
    </AppShell>
  );
}
