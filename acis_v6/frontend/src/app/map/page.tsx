"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { MapWorkspace } from "@/components/MapWorkspace";
import {
  ExecutiveDashboardSummary,
  fetchDashboardSummary,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

function MapPageInner() {
  const { token, user, loading: authLoading } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [summary, setSummary] = useState<ExecutiveDashboardSummary | null>(null);

  const vParam = searchParams.get("village_id");
  const pParam = searchParams.get("parcel_id");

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
      <MapWorkspace
        token={token}
        summary={summary}
        initialVillageId={vParam ? Number(vParam) : undefined}
        initialParcelId={pParam ? Number(pParam) : undefined}
      />
    </AppShell>
  );
}

export default function MapPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-[#0b1120] text-slate-400 text-sm">
          Loading GIS Map Workspace...
        </div>
      }
    >
      <MapPageInner />
    </Suspense>
  );
}
