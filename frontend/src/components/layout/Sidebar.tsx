"use client";

import { useRef, useLayoutEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  Users,
  MessageSquareText,
  FileText,
  Sparkles,
  Brain,
  CheckSquare,
  UserCog,
  Globe,
  Settings,
  Shield,
  ClipboardList,
  BarChart3,
  FolderKanban,
  Activity,
  X,
  LogIn,
  LogOut,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: string;
  roles: Array<"owner" | "employee" | "client">;
  demoOnly?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard, roles: ["owner", "employee"] },
  { href: "/clients", label: "Clients", icon: Users, roles: ["owner", "employee"] },
  {
    href: "/projects",
    label: "Projects",
    icon: FolderKanban,
    roles: ["owner", "employee", "client"],
  },
  {
    href: "/inbox",
    label: "Inbox & Alerts",
    icon: MessageSquareText,
    roles: ["owner", "employee", "client"],
  },
  {
    href: "/analytics",
    label: "Analytics",
    icon: BarChart3,
    roles: ["owner", "employee", "client"],
  },
  {
    href: "/interactions",
    label: "Interactions",
    icon: MessageSquareText,
    roles: ["owner", "employee", "client"],
    demoOnly: true,
  },
  { href: "/documents", label: "Documents", icon: FileText, roles: ["owner", "employee"], demoOnly: true },
  {
    href: "/assistant",
    label: "AI Assistant",
    icon: Sparkles,
    badge: "AI",
    roles: ["owner", "employee"],
  },
  {
    href: "/memory",
    label: "Memory Intelligence",
    icon: Brain,
    badge: "Supabase",
    roles: ["owner", "employee"],
    demoOnly: true,
  },
  {
    href: "/commitments",
    label: "Commitments",
    icon: CheckSquare,
    roles: ["owner", "employee", "client"],
    demoOnly: true,
  },
  { href: "/team", label: "Team", icon: UserCog, roles: ["owner", "employee"] },
  {
    href: "/portal",
    label: "Client Portal",
    icon: Globe,
    roles: ["owner", "employee", "client"],
  },
  {
    href: "/settings",
    label: "Settings",
    icon: Settings,
    roles: ["owner", "employee"],
  },
];

const PLATFORM_NAV_ITEMS: Array<{
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { href: "/platform", label: "CEO Overview", icon: LayoutDashboard },
  { href: "/platform/companies", label: "Companies", icon: Globe },
  { href: "/platform/applications", label: "Applications", icon: ClipboardList },
  { href: "/platform/users", label: "Platform Users", icon: Users },
  { href: "/platform/projects", label: "Projects", icon: FolderKanban },
  { href: "/platform/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/platform/insights", label: "AI & Risks", icon: Sparkles },
  { href: "/platform/audit", label: "Audit Log", icon: Activity },
  { href: "/platform/settings", label: "CEO Security", icon: Shield },
];

export function Sidebar({
  mobileOpen,
  onCloseMobile,
}: {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}) {
  const pathname = usePathname();
  const auth = useAuthSession();
  const { workspace, activeRole, visibleCommitments } = useClientMind();

  const awaitingApprovalCount = visibleCommitments.filter(
    (c) => c.status === "awaiting_approval"
  ).length;

  const drawer = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = drawer.current;
    if (!mobileOpen || !dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, [mobileOpen]);

  const inPlatformPortal =
    !auth.isDemoMode &&
    auth.isPlatformCeo &&
    (pathname === "/platform" || pathname.startsWith("/platform/") || !auth.activeWorkspace);

  const items: NavItem[] = inPlatformPortal
    ? PLATFORM_NAV_ITEMS.map((item) => ({ ...item, roles: ["owner"] }))
    : NAV_ITEMS.filter((item) => {
        if (!auth.isDemoMode) {
          if (item.demoOnly) return false;
          const ws = auth.activeWorkspace;
          const role = ws?.role;
          if (!role) return false;
          if (item.href === "/portal" && role !== "client") return false;
          const isFounderOrOwner = Boolean(ws?.is_founder || role === "owner");
          const isDelegatedAdmin = !isFounderOrOwner && ws?.access_kind === "admin";
          const caps = ws?.capabilities ?? [];
          if (item.href === "/team") {
            return isFounderOrOwner || (isDelegatedAdmin && caps.includes("team"));
          }
          if (isDelegatedAdmin) {
            if (item.href === "/clients") return caps.includes("clients");
            if (item.href === "/projects") {
              return (
                caps.includes("projects") ||
                caps.includes("assign") ||
                caps.includes("review") ||
                caps.includes("publish")
              );
            }
            if (item.href === "/inbox") return caps.includes("messages") || caps.includes("projects");
            if (item.href === "/analytics") return caps.includes("reports");
            if (item.href === "/assistant") return caps.includes("ai");
          }
          return item.roles.includes(role);
        }
        return item.roles.includes(activeRole);
      });

  const navContent = (
    <div className="flex h-full flex-col bg-[#20243A] text-slate-200">
      <div className="flex h-16 items-center justify-between border-b border-slate-800/80 px-5">
        <Link href="/" onClick={onCloseMobile} className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 via-violet-500 to-teal-400 text-sm font-bold text-white shadow-md shadow-indigo-500/30">
            CM
          </div>
          <div className="flex flex-col">
            <span className="text-sm font-semibold tracking-tight text-white">
              ClientMind AI
            </span>
            <span className="text-[11px] font-medium text-indigo-300/90">
              Client management
            </span>
          </div>
        </Link>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close navigation menu"
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="px-4 pt-4 pb-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-xs font-semibold text-white">
              {inPlatformPortal ? "Platform CEO Authority" : workspace.name || "ClientMind AI"}
            </span>
            <span className="inline-flex h-2 w-2 shrink-0 rounded-full bg-emerald-400 shadow-[0_0_8px_#34d399]" />
          </div>
          <p className="mt-1 truncate font-mono text-[10px] text-slate-400">
            {inPlatformPortal
              ? "Global Oversight & Audit"
              : auth.isDemoMode
                ? "Demo workspace"
                : "Supabase memory"}
          </p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-2" aria-label="Primary Navigation">
        {items.map((item) => {
          const Icon = item.icon;
          const isActive =
            item.href === "/" || item.href === "/platform"
              ? pathname === item.href
              : pathname === item.href || pathname.startsWith(`${item.href}/`);

          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={isActive ? "page" : undefined}
              onClick={onCloseMobile}
              className={`group flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
                isActive
                  ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-md shadow-indigo-950/50"
                  : "text-slate-300 hover:bg-slate-900 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Icon
                  className={`h-4 w-4 shrink-0 transition-colors ${
                    isActive ? "text-white" : "text-slate-400 group-hover:text-indigo-300"
                  }`}
                />
                <span>{item.label}</span>
              </span>

              {item.badge ? (
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    isActive
                      ? "bg-white/20 text-white"
                      : item.badge === "Supabase"
                      ? "bg-teal-500/15 text-teal-300"
                      : "bg-indigo-500/20 text-indigo-300"
                  }`}
                >
                  {item.badge}
                </span>
              ) : null}

              {auth.isDemoMode && item.href === "/commitments" && awaitingApprovalCount > 0 ? (
                <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-300">
                  {awaitingApprovalCount}
                </span>
              ) : null}
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-slate-800/80 p-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-3 text-xs">
          <div className="flex items-center justify-between text-slate-300">
            <span className="font-medium">
              {auth.isDemoMode ? "Auth Screens" : "Account"}
            </span>
            {auth.isDemoMode ? (
              <LogIn className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <LogOut className="h-3.5 w-3.5 text-slate-400" />
            )}
          </div>
          <div className="mt-2 flex items-center gap-3 text-[11px]">
            {auth.isDemoMode ? (
              <>
                <Link
                  href="/login"
                  onClick={onCloseMobile}
                  className="font-semibold text-indigo-300 hover:text-indigo-200 hover:underline"
                >
                  Sign in
                </Link>
                <span className="text-slate-600">·</span>
                <Link
                  href="/register"
                  onClick={onCloseMobile}
                  className="text-slate-300 hover:text-white hover:underline"
                >
                  Register
                </Link>
              </>
            ) : (
              <>
                <Link
                  href="/accept-invite"
                  onClick={onCloseMobile}
                  className="font-semibold text-indigo-300 hover:text-indigo-200 hover:underline"
                >
                  Accept invite
                </Link>
                <span className="text-slate-600">·</span>
                <button
                  type="button"
                  onClick={() => {
                    onCloseMobile();
                    void auth.signOut();
                  }}
                  className="text-slate-300 hover:text-white hover:underline"
                >
                  Sign out
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside className="sticky top-0 h-dvh self-start overflow-y-auto hidden w-64 shrink-0 lg:block">{navContent}</aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen ? (
        <dialog ref={drawer} aria-label="Workspace navigation" onCancel={onCloseMobile}
          onClick={e => { if (e.target === e.currentTarget) onCloseMobile(); }}
          className="m-0 h-dvh max-h-none w-72 max-w-[85vw] backdrop:bg-slate-950/60">
          <aside className="relative z-10 h-full w-72 max-w-[85vw] shrink-0 shadow-2xl">
            {navContent}
          </aside>
        </dialog>
      ) : null}
    </>
  );
}
