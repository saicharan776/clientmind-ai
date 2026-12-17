"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Brain, Building2, LogOut, Menu, Shield, Sparkles } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";

export function TopBar({ onOpenMobileNav }: { onOpenMobileNav: () => void }) {
  const router = useRouter();
  const auth = useAuthSession();
  const { team, activeUser, switchActiveUser, visibleClients, visibleMemories } =
    useClientMind();

  async function handleSignOut() {
    await auth.signOut();
    router.push("/login");
  }

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-2 border-b border-slate-200/80 bg-white/85 px-4 backdrop-blur-md sm:px-6">
      <div className="flex items-center gap-3">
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
            <Badge
              variant={
                auth.activeWorkspace?.bank_status === "ready"
                  ? "emerald"
                  : auth.activeWorkspace?.bank_status === "failed"
                  ? "rose"
                  : "amber"
              }
            >
              <Brain className="h-3 w-3" />
              Bank: {auth.activeWorkspace?.bank_status ?? "pending"}
            </Badge>
            <Badge variant="indigo">
              {(auth.activeWorkspace?.role ?? "member").toUpperCase()} ·{" "}
              {auth.user?.email ?? ""}
            </Badge>
          </div>
        )}
      </div>

      <div className="flex items-center gap-3">
        {activeUser.role !== "client" ? (
          <Link
            href="/assistant"
            className="hidden items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition-transform hover:-translate-y-0.5 sm:inline-flex"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Ask AI
          </Link>
        ) : null}

        {auth.isDemoMode ? (
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/90 px-2.5 py-1.5">
              <Shield className="h-3.5 w-3.5 text-indigo-600" />
              <label htmlFor="persona-switcher" className="sr-only">
                Switch active user role
              </label>
              <select
                id="persona-switcher"
                value={activeUser.id}
                onChange={(e) => switchActiveUser(e.target.value)}
                className="min-h-8 max-w-[46vw] bg-transparent text-xs font-semibold text-slate-800 focus:outline-none sm:max-w-[24vw]"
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
                className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Exit Demo
              </button>
            ) : null}
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/90 px-2.5 py-1.5">
              <Building2 className="h-3.5 w-3.5 text-indigo-600" />
              <label htmlFor="workspace-switcher" className="sr-only">
                Switch active business workspace
              </label>
              <select
                id="workspace-switcher"
                value={auth.activeWorkspace?.business_id ?? ""}
                onChange={(e) => void auth.selectWorkspace(e.target.value)}
                className="min-h-8 max-w-[40vw] bg-transparent text-xs font-semibold text-slate-800 focus:outline-none sm:max-w-[22vw]"
              >
                {auth.memberships.map((m) => (
                  <option key={m.business_id} value={m.business_id}>
                    {m.business_name} ({m.role.toUpperCase()})
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={() => void handleSignOut()}
              aria-label="Sign out"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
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
