"use client";

import React from "react";
import { AppShell } from "@/components/AppShell";

export default function PlannedSubphasePlaceholder() {
  return (
    <AppShell title="Scheduled for Upcoming Subphase">
      <div className="rounded-lg border border-slate-800 bg-[#0f172a] p-6 max-w-2xl">
        <h2 className="text-base font-semibold text-slate-100">
          Module Reserved for Subphase 6.3+
        </h2>
        <p className="mt-2 text-sm text-slate-400">
          Subphase 6.2 scope covers only the Next.js application shell, login,
          Executive Dashboard, and read-only admin health/audit views. The GIS
          Map Workspace (6.3), Geography Explorer (6.4), Review Workbench (6.5),
          Survey/GCP (6.6), and Exports (6.7) await separate approval.
        </p>
      </div>
    </AppShell>
  );
}
