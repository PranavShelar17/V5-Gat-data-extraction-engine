"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Compass,
  Cpu,
  FileSpreadsheet,
  FolderTree,
  LayoutDashboard,
  LogOut,
  Map,
  Menu,
  Search,
  ShieldAlert,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";

interface NavItem {
  href: string;
  label: string;
  icon: React.ReactNode;
  badge?: string;
  roles?: string[];
}

export function AppShell({
  title,
  epistemicStatus,
  children,
}: {
  title: string;
  epistemicStatus?: string;
  children: React.ReactNode;
}) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const navItems: NavItem[] = [
    { href: "/dashboard", label: "Executive Dashboard", icon: <LayoutDashboard size={18} /> },
    { href: "/geography", label: "Geography Explorer", icon: <FolderTree size={18} /> },
    { href: "/parcels", label: "Parcel Explorer", icon: <Search size={18} /> },
    { href: "/map", label: "GIS Map Workspace", icon: <Map size={18} /> },
    { href: "/review", label: "Human Review", icon: <ShieldCheck size={18} /> },
    { href: "/survey-gcp", label: "Survey / GCP", icon: <Compass size={18} /> },
    { href: "/analysis", label: "Async Analysis", icon: <Cpu size={18} /> },
    { href: "/exports", label: "Reports & Exports", icon: <FileSpreadsheet size={18} />, badge: "6.7" },
    {
      href: "/admin/audit",
      label: "Audit Logs",
      icon: <ShieldCheck size={18} />,
      roles: ["qa_approver", "admin"],
    },
    {
      href: "/admin/settings",
      label: "System Health",
      icon: <Activity size={18} />,
      roles: ["admin"],
    },
    {
      href: "/admin/users",
      label: "User Management",
      icon: <Users size={18} />,
      badge: "API",
      roles: ["admin"],
    },
  ];

  const visibleNav = navItems.filter(
    (item) => !item.roles || (user && item.roles.includes(user.role))
  );

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen flex bg-[#0b1120] text-slate-100">
      {/* Mobile drawer overlay */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/60 md:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Left Sidebar Rail */}
      <aside
        className={`fixed md:static inset-y-0 left-0 z-50 flex flex-col border-r border-slate-800 bg-[#0f172a] transition-all duration-200 ${
          collapsed ? "w-16" : "w-60"
        } ${mobileOpen ? "translate-x-0" : "-translate-x-full md:translate-x-0"}`}
      >
        <div className="flex items-center justify-between h-14 px-3 border-b border-slate-800">
          {!collapsed && (
            <div className="flex items-center gap-2">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-sky-600 text-xs font-bold">
                V6
              </span>
              <span className="text-sm font-semibold tracking-wide">ACIS V6</span>
            </div>
          )}
          <button
            type="button"
            aria-label="Toggle sidebar"
            onClick={() => setCollapsed((c) => !c)}
            className="hidden md:inline-flex p-1.5 rounded hover:bg-slate-800 text-slate-400"
          >
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          </button>
          <button
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
            className="md:hidden p-1.5 rounded hover:bg-slate-800 text-slate-400"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="flex-1 p-2 space-y-1 overflow-y-auto">
          {visibleNav.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={`flex items-center justify-between px-2.5 py-2 rounded-md text-sm transition-colors ${
                  active
                    ? "bg-sky-600/20 text-sky-300 border border-sky-500/30"
                    : "text-slate-300 hover:bg-slate-800/70"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  {!collapsed && <span>{item.label}</span>}
                </span>
                {!collapsed && item.badge && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 border border-slate-700">
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        {!collapsed && (
          <div className="p-3 border-t border-slate-800 text-[11px] text-slate-400">
            <div>Subphase 6.2 Shell</div>
            <div className="text-slate-500">PII-Free Read-Only UI</div>
          </div>
        )}
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-slate-800 bg-[#0f172a]/90 px-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
              className="md:hidden p-1.5 rounded hover:bg-slate-800 text-slate-300"
            >
              <Menu size={18} />
            </button>
            <h1 className="text-sm md:text-base font-semibold truncate">{title}</h1>
          </div>

          <div className="flex items-center gap-2.5">
            <span
              title="Independent RTK/GNSS verification status"
              className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
                epistemicStatus === "SURVEY_CHECKPOINTS_AVAILABLE"
                  ? "bg-emerald-950/60 text-emerald-300 border-emerald-700/60"
                  : "bg-amber-950/70 text-amber-200 border-amber-700/60"
              }`}
            >
              <ShieldAlert size={13} />
              {epistemicStatus ?? "UNVERIFIED_NO_GCP"}
            </span>

            {user && (
              <span className="px-2.5 py-1 rounded-md bg-slate-800 border border-slate-700 text-xs text-slate-200">
                {user.username}{" "}
                <span className="text-sky-400 font-semibold">({user.role})</span>
              </span>
            )}

            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200"
            >
              <LogOut size={14} />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
