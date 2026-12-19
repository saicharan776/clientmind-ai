"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Bell, Brain, Building2, LogOut, Menu, Shield, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { fetchNotificationsApi } from "@/lib/api/communication";
import { Badge } from "@/components/ui/Badge";

export function TopBar({ onOpenMobileNav }: { onOpenMobileNav: () => void }) {
  const router = useRouter();
  const auth = useAuthSession();
  const { team, activeUser, switchActiveUser, visibleClients, visibleMemories } =
    useClientMind();
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    if (auth.isDemoMode || auth.status !== "authenticated" || !auth.activeWorkspace) {
      setUnreadCount(0);
      return;
    }
    let active = true;
    void fetchNotificationsApi()
      .then((res) => {
        if (active) setUnreadCount(res.unread_count);
      })
      .catch(() => {
        /* keep bell clean */
      });
    return () => {
      active = false;
    };
  }, [auth.isDemoMode, auth.status, auth.activeWorkspace]);

  async function handleSignOut() {
    await auth.signOut();
    router.push("/login");
  }

  const showAskAi = auth.isDemoMode
    ? activeUser.role !== "client"
    : !auth.isPlatformCeo &&
      Boolean(auth.activeWorkspace) &&
      auth.activeWorkspace?.role !== "client" &&
      (auth.activeWorkspace?.role === "owner" ||
        auth.activeWorkspace?.is_founder ||
        auth.activeWorkspace?.access_kind !== "admin" ||
        Boolean(auth.activeWorkspace?.capabilities?.includes("ai")));

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-2 border-b border-slate-200/80 bg-white/85 px-3 backdrop-blur-md sm:px-6">
      <div className="flex min-w-0 items-center gap-1.5 sm:gap-3">
        <button
          type="button"
          onClick={onOpenMobileNav}
          aria-label="Open navigation menu"
          className="rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>

        {auth.isDemoMode ? (
          <>
            <span className="text-xs font-semibold text-indigo-700 sm:hidden">Demo</span>
            <div className="hidden items-center gap-2 sm:flex">
              <Badge variant="teal">
                <Brain className="h-3 w-3" />
                Local memory demo
              </Badge>
              <Badge variant="indigo">
                {visibleClients.length} Clients · {visibleMemories.length} Memories
              </Badge>
            </div>
          </>
        ) : (
          <div className="hidden items-center gap-2 sm:flex">
            <Badge variant="emerald">
              <Brain className="h-3 w-3" />
              Supabase memory
            </Badge>
            <Badge variant="indigo">
              {auth.isPlatformCeo
                ? `PLATFORM CEO · ${auth.user?.email ?? ""}`
                : `${(auth.activeWorkspace?.role ?? "member").toUpperCase()} · ${auth.user?.email ?? ""}`}
            </Badge>
          </div>
        )}
      </div>

      <div className="flex min-w-0 items-center gap-1.5 sm:gap-3">
        {!auth.isDemoMode && auth.activeWorkspace ? (
          <Link
            href="/inbox"
            aria-label="Open notifications and project inbox"
            className="relative inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Bell className="h-3.5 w-3.5 text-indigo-600" />
            {unreadCount > 0 ? (
              <span className="rounded-full bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                {unreadCount}
              </span>
            ) : null}
          </Link>
        ) : null}
        {!auth.isDemoMode && auth.isPlatformCeo ? (
          <Link
            href="/platform"
            className="hidden items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 sm:inline-flex"
          >
            <Shield className="h-3.5 w-3.5" />
            CEO Portal
          </Link>
        ) : showAskAi ? (
          <Link
            href="/assistant"
            className="hidden items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition-transform hover:-translate-y-0.5 sm:inline-flex"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask AI
          </Link>
        ) : null}

        {auth.isDemoMode ? (
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
            <div className="flex min-w-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50/90 px-2 py-1 sm:gap-2 sm:px-2.5 sm:py-1.5">
              <Shield className="hidden h-3.5 w-3.5 shrink-0 text-indigo-600 sm:block" />
              <label htmlFor="persona-switcher" className="sr-only">
                Switch active user role
              </label>
              <select
                id="persona-switcher"
                value={activeUser.id}
                onChange={(e) => switchActiveUser(e.target.value)}
                className="min-h-8 w-full max-w-[116px] truncate bg-transparent text-xs font-semibold text-slate-800 focus:outline-none sm:max-w-[220px]"
              >
                {team
                  .filter((m) => m.status === "active")
                  .map((member) => (
                    <option key={member.id} value={member.id}>
                      {member.name} ({member.role.toUpperCase()})
                    </option>
                  ))}
              </select>
            </div>
            {auth.canToggleDemo ? (
              <button
                type="button"
                onClick={() => {
                  auth.exitDemoMode();
                  router.push("/login");
                }}
                className="shrink-0 rounded-xl border border-slate-200 px-2 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100 sm:px-2.5"
              >
                Exit Demo
              </button>
            ) : null}
          </div>
        ) : (
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
            {auth.memberships.length > 0 ? (
              <div className="flex min-w-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50/90 px-2 py-1 sm:gap-2 sm:px-2.5 sm:py-1.5">
                <Building2 className="hidden h-3.5 w-3.5 shrink-0 text-indigo-600 sm:block" />
                <label htmlFor="workspace-switcher" className="sr-only">
                  Switch active business workspace
                </label>
                <select
                  id="workspace-switcher"
                  value={auth.activeWorkspace?.business_id ?? ""}
                  onChange={(e) => void auth.selectWorkspace(e.target.value)}
                  className="min-h-8 w-full max-w-[116px] truncate bg-transparent text-xs font-semibold text-slate-800 focus:outline-none sm:max-w-[220px]"
                >
                  {auth.memberships.map((m) => (
                    <option key={m.business_id} value={m.business_id}>
                      {m.business_name} ({m.role.toUpperCase()})
                    </option>
                  ))}
                </select>
              </div>
            ) : null}
            <button
              type="button"
              onClick={() => void handleSignOut()}
              aria-label="Sign out"
              className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 sm:px-3"
            >
              <LogOut className="h-3.5 w-3.5 text-slate-500" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
