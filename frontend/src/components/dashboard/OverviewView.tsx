"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Brain,
  CheckCircle2,
  Clock,
  GitCompare,
  History,
  MessageSquarePlus,
  RefreshCw,
  Sparkles,
  TrendingUp,
  UserPlus,
  Users,
  ArrowUpRight,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { fetchDashboardOverview } from "@/lib/api/workspace";
import { Badge } from "@/components/ui/Badge";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { DemoScopeGate } from "@/components/layout/DemoScopeGate";
import { PortalView } from "@/components/portal/PortalView";
import { formatUtcDate, formatUtcDateTime } from "@/lib/format";
import type { DashboardOverviewResponse } from "@/types/api";
import type { CommitmentRecord } from "@/types/domain";

const MONTH_COUNT = 6;

const CATEGORY_COLORS: Record<string, string> = {
  preference: "bg-violet-500",
  budget: "bg-emerald-500",
  requirement: "bg-indigo-500",
  complaint: "bg-rose-500",
  decision: "bg-sky-500",
  commitment: "bg-amber-500",
  feedback: "bg-teal-500",
};

export function OverviewView() {
  const auth = useAuthSession();

  if (auth.isDemoMode) {
    return <DemoOverviewView />;
  }

  if (auth.activeWorkspace?.role === "client") {
    return <PortalView />;
  }

  return <LiveOverviewView />;
}

function LiveOverviewView() {
  const auth = useAuthSession();
  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const businessId = auth.activeWorkspace?.business_id ?? "";

  const loadOverview = useCallback(async () => {
    if (!businessId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchDashboardOverview();
      setOverview(data);
    } catch (err) {
      setOverview(null);
      setError(
        err instanceof Error ? err.message : "Failed to load dashboard overview."
      );
    } finally {
      setLoading(false);
    }
  }, [businessId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  if (loading) {
    return (
      <div className="space-y-6" role="status" aria-label="Loading workspace dashboard">
        <div className="h-44 animate-pulse rounded-2xl bg-slate-200/80" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((idx) => (
            <div key={idx} className="h-28 animate-pulse rounded-2xl bg-white shadow-xs" />
          ))}
        </div>
        <p className="text-center text-xs font-medium text-slate-500">
          Loading dashboard metrics from backend…
        </p>
      </div>
    );
  }

  if (error || !overview) {
    return (
      <div
        role="alert"
        className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-xs"
      >
        <AlertCircle className="mx-auto h-8 w-8 text-rose-600" />
        <h1 className="mt-3 text-lg font-semibold text-slate-900">
          Dashboard Unavailable
        </h1>
        <p className="mt-1 text-xs text-slate-600">
          {error ?? "Unable to retrieve workspace overview."}
        </p>
        <button
          type="button"
          onClick={() => void loadOverview()}
          className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      </div>
    );
  }

  const memoryStats = [
    { label: "Retained", value: overview.memory.retained, color: "bg-indigo-600" },
    { label: "Recalled", value: overview.memory.recalled, color: "bg-teal-500" },
    { label: "Reflected", value: overview.memory.reflected, color: "bg-violet-500" },
    { label: "Failed", value: overview.memory.failed, color: "bg-rose-500" },
  ];
  const maxMemVal = Math.max(1, ...memoryStats.map((m) => m.value));

  return (
    <div className="animate-fade-in space-y-8">
      {/* Hero Banner */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 via-indigo-950 to-violet-950 p-6 text-white shadow-lg sm:p-8">
        <div className="absolute -top-24 -right-24 h-64 w-64 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="absolute -bottom-24 left-1/3 h-56 w-56 rounded-full bg-teal-400/15 blur-3xl" />

        <div className="relative flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-indigo-200 ring-1 ring-white/15">
                <Brain className="h-3.5 w-3.5 text-teal-300" />
                {auth.activeWorkspace?.is_founder
                  ? "Founder Admin Workspace"
                  : auth.activeWorkspace?.access_kind === "admin"
                    ? "Delegated Admin Workspace"
                    : "Employee Operational View"}
              </span>
              <span className="inline-flex items-center rounded-full bg-emerald-400/15 px-2.5 py-1 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-400/25">
                Role: {overview.role.toUpperCase()}
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
              Welcome back, {(auth.user?.full_name ?? "Team").split(" ")[0]}
            </h1>
            <p className="max-w-2xl text-sm text-slate-300">
              {auth.activeWorkspace?.business_name ?? "Workspace"} has{" "}
              {overview.clients.total} visible non-archived client{" "}
              {overview.clients.total === 1 ? "record" : "records"} scoped to your{" "}
              {overview.role} permissions.
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5">
            {(auth.activeWorkspace?.role === "owner" ||
              auth.activeWorkspace?.is_founder ||
              auth.activeWorkspace?.access_kind !== "admin" ||
              Boolean(
                auth.activeWorkspace?.capabilities?.some((c) =>
                  ["projects", "assign", "review", "publish"].includes(c)
                )
              )) ? (
              <Link
                href="/projects"
                className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-slate-900 shadow-sm transition-transform hover:-translate-y-0.5"
              >
                Projects &amp; Tasks
              </Link>
            ) : null}
            {(auth.activeWorkspace?.role === "owner" ||
              auth.activeWorkspace?.is_founder ||
              auth.activeWorkspace?.access_kind !== "admin" ||
              Boolean(auth.activeWorkspace?.capabilities?.includes("clients"))) ? (
              <Link
                href="/clients?new=1"
                className="inline-flex items-center gap-2 rounded-xl bg-white/15 px-4 py-2.5 text-xs font-semibold text-white ring-1 ring-white/25 transition-colors hover:bg-white/25"
              >
                <UserPlus className="h-4 w-4 text-teal-300" />
                New Client
              </Link>
            ) : null}
            {(auth.activeWorkspace?.role === "owner" ||
              auth.activeWorkspace?.is_founder ||
              auth.activeWorkspace?.access_kind !== "admin" ||
              Boolean(auth.activeWorkspace?.capabilities?.includes("reports"))) ? (
              <Link
                href="/analytics"
                className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-xs font-semibold text-white ring-1 ring-white/20 backdrop-blur-xs transition-colors hover:bg-white/20"
              >
                <TrendingUp className="h-4 w-4 text-indigo-200" />
                Analytics
              </Link>
            ) : null}
            {auth.activeWorkspace?.role === "owner" ||
            (auth.activeWorkspace?.access_kind === "admin" &&
              auth.activeWorkspace?.capabilities?.includes("team")) ? (
              <Link
                href="/team"
                className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-xs font-semibold text-white ring-1 ring-white/20 backdrop-blur-xs transition-colors hover:bg-white/20"
              >
                <Users className="h-4 w-4 text-emerald-300" />
                Team &amp; Admins
              </Link>
            ) : null}
          </div>
        </div>
      </section>

      {/* Real Backend KPI Cards */}
      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          title="Visible Clients"
          value={String(overview.clients.total)}
          detail={`${overview.clients.active} active · ${overview.clients.inactive} inactive · ${overview.clients.archived} archived`}
          accent="from-indigo-500 to-blue-500"
          icon={<Users className="h-4 w-4 text-indigo-600" />}
        />
        <KpiCard
          title="Interactions"
          value={String(overview.recent_interactions_count)}
          detail="Active client interactions recorded"
          accent="from-teal-500 to-emerald-500"
          icon={<MessageSquarePlus className="h-4 w-4 text-teal-600" />}
        />
        <KpiCard
          title="Open Commitments"
          value={String(overview.pending_commitments_count)}
          detail={`${overview.awaiting_approval_count} awaiting owner approval`}
          accent="from-amber-500 to-orange-500"
          icon={<Clock className="h-4 w-4 text-amber-600" />}
        />
        <KpiCard
          title="Memory Events"
          value={String(overview.memory.total_events)}
          detail={`${overview.memory.retained} retained · ${overview.memory.recalled} recalled`}
          accent="from-violet-500 to-purple-600"
          icon={<Brain className="h-4 w-4 text-violet-600" />}
        />
      </section>

      {/* Backend Memory Operations & Scope Summary */}
      <section className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Memory Audit Summary
              </h2>
              <p className="text-xs text-slate-500">
                Real-time workspace memory audit metrics scoped to your company access.
              </p>
            </div>
          </div>

          <div className="mt-5 space-y-3.5">
            {memoryStats.map((stat) => {
              const widthPct = Math.round((stat.value / maxMemVal) * 100);
              return (
                <div key={stat.label} className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700">{stat.label}</span>
                    <span className="font-semibold text-slate-900">{stat.value}</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full rounded-full ${stat.color}`}
                      style={{ width: `${stat.value === 0 ? 0 : Math.max(4, widthPct)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">Workspace &amp; RBAC Scope</h2>
          <p className="mt-1 text-xs text-slate-500">
            Active access rules enforced server-side by FastAPI.
          </p>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="text-[10px] font-semibold uppercase text-slate-400">
                Access Scope
              </dt>
              <dd className="mt-1 font-semibold text-slate-900">
                {overview.role === "owner" || auth.activeWorkspace?.is_founder
                  ? "Business Owner — all workspace clients"
                  : auth.activeWorkspace?.access_kind === "admin"
                    ? `Delegated Admin (${(auth.activeWorkspace.capabilities ?? []).join(", ") || "no capabilities"})`
                    : "Employee — assigned clients only"}
              </dd>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="text-[10px] font-semibold uppercase text-slate-400">
                Memory services
              </dt>
              <dd className="mt-1 flex items-center justify-between font-mono text-slate-900">
                <span>Supabase</span>
                <Badge variant="indigo">Groq</Badge>
              </dd>
            </div>
          </dl>
        </div>
      </section>

      {/* Bottom Real Feeds */}
      <section className="grid gap-6 lg:grid-cols-3">
        {/* Upcoming Commitments */}
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">
              Upcoming Commitments
            </h2>
          </div>
          <div className="mt-4 space-y-3">
            {overview.upcoming_commitments.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                No upcoming commitments for visible clients.
              </p>
            ) : (
              overview.upcoming_commitments.slice(0, 5).map((c) => (
                <Link
                  key={c.id}
                  href={`/clients/${c.client_id}`}
                  className="block rounded-xl border border-slate-200/80 p-3.5 transition-colors hover:border-indigo-200"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-xs font-semibold text-slate-900">{c.title}</p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {c.commitment_type.replace("_", " ")} ·{" "}
                        {c.due_date ? `Due ${formatUtcDate(c.due_date)}` : "No due date"}
                      </p>
                    </div>
                    <Badge
                      variant={
                        c.status === "awaiting_approval"
                          ? "amber"
                          : c.status === "approved"
                          ? "emerald"
                          : "indigo"
                      }
                    >
                      {c.status.replace("_", " ")}
                    </Badge>
                  </div>
                </Link>
              ))
            )}
          </div>
        </div>

        {/* Recent Interactions */}
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Recent Interactions</h2>
            {(auth.activeWorkspace?.role === "owner" ||
              auth.activeWorkspace?.is_founder ||
              auth.activeWorkspace?.access_kind !== "admin" ||
              Boolean(auth.activeWorkspace?.capabilities?.includes("clients"))) ? (
              <Link
                href="/clients"
                className="text-xs font-semibold text-indigo-600 hover:text-indigo-700"
              >
                Clients →
              </Link>
            ) : null}
          </div>
          <div className="mt-4 space-y-3">
            {overview.recent_interactions.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                No interactions recorded yet.
              </p>
            ) : (
              overview.recent_interactions.slice(0, 5).map((item) => (
                <Link
                  key={item.id}
                  href={`/clients/${item.client_id}`}
                  className="block rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 transition-colors hover:bg-slate-100/70"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-slate-900">
                      {item.title || `${item.channel} interaction`}
                    </span>
                    <Badge variant="teal">{item.channel}</Badge>
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-500">
                    {item.source_type} · {formatUtcDateTime(item.occurred_at)}
                  </p>
                </Link>
              ))
            )}
          </div>
        </div>

        {/* Recent Memory Audit Events */}
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-base font-semibold text-slate-900">
              <History className="h-4 w-4 text-teal-600" />
              Recent Audit Log
            </h2>
          </div>
          <div className="mt-4 space-y-3">
            {overview.memory.recent.length === 0 ? (
              <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                No memory audit events recorded yet.
              </p>
            ) : (
              overview.memory.recent.slice(0, 5).map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge variant="indigo">{ev.operation}</Badge>
                    <Badge
                      variant={
                        ev.status === "success"
                          ? "emerald"
                          : ev.status === "denied"
                          ? "amber"
                          : "rose"
                      }
                    >
                      {ev.status}
                    </Badge>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-xs text-slate-700">
                    {ev.request_summary || ev.operation}
                  </p>
                  <p className="mt-1 text-[10px] text-slate-400">
                    {formatUtcDateTime(ev.created_at)}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

function DemoOverviewView() {
  const {
    workspace,
    activeUser,
    activeRole,
    visibleClients,
    visibleInteractions,
    visibleMemories,
    visibleCommitments,
    onboardingDismissed,
    dismissOnboarding,
    approveCommitmentOutbound,
  } = useClientMind();

  const [hoveredMonthIdx, setHoveredMonthIdx] = useState<number>(MONTH_COUNT - 1);
  const [approvingCommitment, setApprovingCommitment] = useState<CommitmentRecord | null>(
    null
  );

  if (activeRole === "client") {
    return <PortalView />;
  }

  const openCommitments = visibleCommitments
    .filter((c) => c.status !== "completed" && c.status !== "cancelled")
    .sort((a, b) => a.dueDate.localeCompare(b.dueDate));
  const awaitingApprovals = visibleCommitments.filter(
    (c) => c.status === "awaiting_approval"
  );
  const evolvedMemories = visibleMemories.filter(
    (m) => m.status === "superseded" || m.previousText
  );
  const avgHealth = visibleClients.length
    ? Math.round(
        visibleClients.reduce((sum, c) => sum + c.healthScore, 0) / visibleClients.length
      )
    : 0;

  const latest = new Date(
    Math.max(
      Date.now(),
      ...visibleInteractions.map((i) => Date.parse(i.occurredAt) || 0),
      ...visibleMemories.map((m) => Date.parse(m.retainedAt) || 0)
    )
  );
  const chartData = Array.from({ length: MONTH_COUNT }, (_, index) => {
    const date = new Date(
      Date.UTC(latest.getUTCFullYear(), latest.getUTCMonth() + index - MONTH_COUNT + 1)
    );
    const prefix = date.toISOString().slice(0, 7);
    return {
      month: date.toLocaleString("en", { month: "short", timeZone: "UTC" }),
      interactions: visibleInteractions.filter((i) => i.occurredAt.startsWith(prefix))
        .length,
      memoriesRetained: visibleMemories.filter((m) => m.retainedAt.startsWith(prefix))
        .length,
      preferenceShifts: evolvedMemories.filter(
        (m) => m.category === "preference" && m.retainedAt.startsWith(prefix)
      ).length,
    };
  });
  const maxVal = Math.max(1, ...chartData.flatMap((d) => [d.interactions, d.memoriesRetained]));
  const activePoint = chartData[hoveredMonthIdx] ?? chartData[chartData.length - 1];

  const categoryCounts = visibleMemories.reduce<Record<string, number>>((acc, m) => {
    acc[m.category] = (acc[m.category] ?? 0) + 1;
    return acc;
  }, {});
  const sortedCategories = Object.entries(categoryCounts).sort((a, b) => b[1] - a[1]);

  const complaintMemories = visibleMemories.filter((m) => m.category === "complaint");
  const preferenceShifts = visibleMemories.filter((m) => m.previousText);

  return (
    <div className="animate-fade-in space-y-8">
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 via-indigo-950 to-violet-950 p-6 text-white shadow-lg sm:p-8">
        <div className="absolute -top-24 -right-24 h-64 w-64 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="absolute -bottom-24 left-1/3 h-56 w-56 rounded-full bg-teal-400/15 blur-3xl" />

        <div className="relative flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-indigo-200 ring-1 ring-white/15">
                <Brain className="h-3.5 w-3.5 text-teal-300" />
                Hindsight Bank: {workspace.hindsightBankId.slice(0, 16)}…
              </span>
              <span className="inline-flex items-center rounded-full bg-emerald-400/15 px-2.5 py-1 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-400/25">
                Role: {activeRole.toUpperCase()}
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
              Welcome back, {activeUser.name.split(" ")[0]}
            </h1>
            <p className="max-w-2xl text-sm text-slate-300">
              {workspace.name} is actively retaining client preferences, budgets, and
              commitments across {visibleClients.length} visible client workspaces.
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5">
            <Link
              href="/clients?new=1"
              className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-slate-900 shadow-sm transition-transform hover:-translate-y-0.5"
            >
              <UserPlus className="h-4 w-4 text-indigo-600" />
              New Client
            </Link>
            <Link
              href="/interactions"
              className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-xs font-semibold text-white ring-1 ring-white/20 backdrop-blur-xs transition-colors hover:bg-white/20"
            >
              <MessageSquarePlus className="h-4 w-4 text-teal-300" />
              Log Interaction
            </Link>
            <Link
              href="/assistant"
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-teal-500 px-4 py-2.5 text-xs font-semibold text-white shadow-md transition-transform hover:-translate-y-0.5"
            >
              <Sparkles className="h-4 w-4" />
              AI Assistant
            </Link>
          </div>
        </div>
      </section>

      {!onboardingDismissed ? (
        <section
          aria-label="Getting started guide"
          className="rounded-2xl border border-indigo-200/80 bg-gradient-to-r from-indigo-50/90 via-white to-teal-50/70 p-5 shadow-xs"
        >
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-700">
                Guided Walkthrough · Local Demo
              </span>
              <h2 className="mt-0.5 text-sm font-semibold text-slate-900">
                3 steps to experience Hindsight long-term client memory
              </h2>
            </div>
            <button
              type="button"
              onClick={dismissOnboarding}
              className="self-start rounded-lg border border-slate-200 bg-white px-3 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50 sm:self-auto"
            >
              Dismiss guide
            </button>
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <Link
              href="/memory"
              className="rounded-xl border border-indigo-100 bg-white/90 p-3 text-xs transition-colors hover:border-indigo-300"
            >
              <p className="font-semibold text-indigo-700">1. Inspect Preference Evolution</p>
              <p className="mt-1 text-slate-600">
                See how Aarav&apos;s design preference shifted from minimal to professional without
                losing history.
              </p>
            </Link>
            <Link
              href="/documents"
              className="rounded-xl border border-teal-100 bg-white/90 p-3 text-xs transition-colors hover:border-teal-300"
            >
              <p className="font-semibold text-teal-700">2. Review &amp; Retain Documents</p>
              <p className="mt-1 text-slate-600">
                Upload TXT, PDF, or DOCX files and confirm extracted scope before saving to memory.
              </p>
            </Link>
            <Link
              href="/team"
              className="rounded-xl border border-violet-100 bg-white/90 p-3 text-xs transition-colors hover:border-violet-300"
            >
              <p className="font-semibold text-violet-700">3. Test Multi-Tenant RBAC</p>
              <p className="mt-1 text-slate-600">
                Assign clients to employees or switch personas in the top bar to preview Client
                Portal isolation.
              </p>
            </Link>
          </div>
        </section>
      ) : null}

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <KpiCard
          title="Total Clients"
          value={String(visibleClients.length)}
          detail={`${visibleClients.filter((c) => c.status === "active").length} active`}
          accent="from-indigo-500 to-blue-500"
          icon={<Users className="h-4 w-4 text-indigo-600" />}
        />
        <KpiCard
          title="Interactions"
          value={String(visibleInteractions.length)}
          detail="Visible interaction history"
          accent="from-teal-500 to-emerald-500"
          icon={<MessageSquarePlus className="h-4 w-4 text-teal-600" />}
        />
        <KpiCard
          title="Open Commitments"
          value={String(openCommitments.length)}
          detail={`${awaitingApprovals.length} awaiting human approval`}
          accent="from-amber-500 to-orange-500"
          icon={<Clock className="h-4 w-4 text-amber-600" />}
        />
        <KpiCard
          title="Retained Memories"
          value={String(visibleMemories.length)}
          detail={`${evolvedMemories.length} preference evolutions`}
          accent="from-violet-500 to-purple-600"
          icon={<Brain className="h-4 w-4 text-violet-600" />}
        />
        <KpiCard
          title="Client Health"
          value={`${avgHealth}%`}
          detail="Demo score: responsiveness & open tasks"
          accent="from-emerald-500 to-teal-500"
          icon={<TrendingUp className="h-4 w-4 text-emerald-600" />}
        />
      </section>

      <section className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs lg:col-span-2">
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Hindsight Memory &amp; Learning Trajectory
              </h2>
              <p className="text-xs text-slate-500">
                Accumulated structured facts and preference evolutions across interactions
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs">
              <span className="flex items-center gap-1.5 font-medium text-slate-700">
                <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" />
                Memories ({activePoint.memoriesRetained})
              </span>
              <span className="flex items-center gap-1.5 font-medium text-slate-700">
                <span className="h-2.5 w-2.5 rounded-full bg-teal-500" />
                Interactions ({activePoint.interactions})
              </span>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-6 items-end gap-3 pt-4" style={{ height: 220 }}>
            {chartData.map((d, idx) => {
              const memHeight = Math.max(0, Math.round((d.memoriesRetained / maxVal) * 150));
              const intHeight = Math.max(0, Math.round((d.interactions / maxVal) * 150));
              const isSelected = idx === hoveredMonthIdx;

              return (
                <button
                  key={d.month}
                  type="button"
                  aria-pressed={isSelected}
                  onMouseEnter={() => setHoveredMonthIdx(idx)}
                  onClick={() => setHoveredMonthIdx(idx)}
                  className={`group flex flex-col items-center gap-2 rounded-xl p-2 transition-colors ${
                    isSelected ? "bg-indigo-50/70" : "hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-end gap-1.5" style={{ height: 155 }}>
                    <div
                      className="w-4 rounded-t-md bg-gradient-to-t from-teal-500 to-emerald-400 transition-all duration-300 sm:w-5"
                      style={{ height: intHeight }}
                      title={`${d.month}: ${d.interactions} interactions`}
                    />
                    <div
                      className="w-4 rounded-t-md bg-gradient-to-t from-indigo-600 to-violet-500 transition-all duration-300 sm:w-5"
                      style={{ height: memHeight }}
                      title={`${d.month}: ${d.memoriesRetained} memories`}
                    />
                  </div>
                  <span
                    className={`text-xs font-semibold ${
                      isSelected ? "text-indigo-700" : "text-slate-500"
                    }`}
                  >
                    {d.month}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
            <span>
              <strong className="text-slate-900">{activePoint.month} Snapshot:</strong>{" "}
              {activePoint.interactions} interactions → {activePoint.memoriesRetained} retained
              facts
            </span>
            <Badge variant="violet">
              <GitCompare className="h-3 w-3" />
              {activePoint.preferenceShifts} preference shifts tracked
            </Badge>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Memory Taxonomy</h2>
              <p className="text-xs text-slate-500">Local distribution by memory type</p>
            </div>
            <Link
              href="/memory"
              className="text-xs font-semibold text-indigo-600 hover:text-indigo-700"
            >
              Explore →
            </Link>
          </div>

          <div className="mt-5 space-y-3.5">
            {sortedCategories.map(([cat, count]) => {
              const pct = visibleMemories.length
                ? Math.round((count / visibleMemories.length) * 100)
                : 0;
              return (
                <div key={cat} className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium capitalize text-slate-700">{cat}</span>
                    <span className="font-semibold text-slate-900">
                      {count} <span className="text-slate-400">({pct}%)</span>
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full rounded-full ${
                        CATEGORY_COLORS[cat] ?? "bg-slate-500"
                      }`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      <section className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">AI Memory Insights</h2>
            <Badge variant="violet">Reflect</Badge>
          </div>
          <div className="mt-4 space-y-3">
            {preferenceShifts.map((mem) => {
              const client = visibleClients.find((c) => c.id === mem.clientId);
              return (
                <Link
                  key={mem.id}
                  href={`/clients/${mem.clientId}`}
                  className="block rounded-xl border border-violet-100 bg-violet-50/50 p-3.5 transition-colors hover:bg-violet-50"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-violet-900">
                      {client?.name ?? "Client"} · Preference Evolution
                    </span>
                    <ArrowUpRight className="h-3.5 w-3.5 text-violet-600" />
                  </div>
                  <p className="mt-1 text-xs text-slate-700">{mem.text}</p>
                </Link>
              );
            })}

            {complaintMemories.map((mem) => {
              const client = visibleClients.find((c) => c.id === mem.clientId);
              return (
                <Link
                  key={mem.id}
                  href={`/clients/${mem.clientId}`}
                  className="block rounded-xl border border-rose-100 bg-rose-50/50 p-3.5 transition-colors hover:bg-rose-50"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-semibold text-rose-900">
                      <AlertCircle className="h-3.5 w-3.5 text-rose-600" />
                      {client?.name ?? "Client"} · Active Risk
                    </span>
                    <ArrowUpRight className="h-3.5 w-3.5 text-rose-600" />
                  </div>
                  <p className="mt-1 text-xs text-slate-700">{mem.text}</p>
                </Link>
              );
            })}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">
              Upcoming Commitments
            </h2>
          </div>
          <div className="mt-4 space-y-3">
            {openCommitments.slice(0, 4).map((c) => {
              const client = visibleClients.find((cl) => cl.id === c.clientId);
              return (
                <div
                  key={c.id}
                  className="rounded-xl border border-slate-200/80 p-3.5 transition-colors hover:border-indigo-200"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold text-slate-900">{c.title}</p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {client?.name} · Due {formatUtcDate(c.dueDate)}
                      </p>
                    </div>
                    <Badge
                      variant={
                        c.status === "awaiting_approval"
                          ? "amber"
                          : c.status === "approved"
                          ? "emerald"
                          : "indigo"
                      }
                    >
                      {c.status.replace("_", " ")}
                    </Badge>
                  </div>
                  {c.status === "awaiting_approval" ? (
                    <button
                      type="button"
                      onClick={() => setApprovingCommitment(c)}
                      className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3 w-3" />
                      Approve Outbound Draft
                    </button>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Recent Activity</h2>
            <Link
              href="/interactions"
              className="text-xs font-semibold text-indigo-600 hover:text-indigo-700"
            >
              Timeline →
            </Link>
          </div>
          <div className="mt-4 space-y-3">
            {[...visibleInteractions]
              .sort((a, b) => b.occurredAt.localeCompare(a.occurredAt))
              .slice(0, 4)
              .map((item) => {
                const client = visibleClients.find((c) => c.id === item.clientId);
                return (
                  <Link
                    key={item.id}
                    href={`/clients/${item.clientId}`}
                    className="block rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 transition-colors hover:bg-slate-100/70"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {client?.name ?? "Client"}
                      </span>
                      <Badge variant="teal">{item.channel}</Badge>
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs text-slate-600">{item.content}</p>
                    <p className="mt-1.5 text-[10px] text-slate-400">
                      {formatUtcDate(item.occurredAt)} · Local memory demo
                    </p>
                  </Link>
                );
              })}
          </div>
        </div>
      </section>

      <ConfirmDialog
        open={Boolean(approvingCommitment)}
        onClose={() => setApprovingCommitment(null)}
        onConfirm={() => {
          if (approvingCommitment) approveCommitmentOutbound(approvingCommitment.id);
        }}
        title="Approve Local Outbound Draft?"
        description="Review the draft preview below. Approving marks it ready in the local demo without transmitting external email or messages."
        previewText={approvingCommitment?.draftPreview || approvingCommitment?.title}
        confirmLabel="Approve Draft"
        tone="primary"
      />
    </div>
  );
}

function KpiCard({
  title,
  value,
  detail,
  accent,
  icon,
}: {
  title: string;
  value: string;
  detail: string;
  accent: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs transition-shadow hover:shadow-md">
      <div className={`absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${accent}`} />
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          {title}
        </span>
        <div className="rounded-lg bg-slate-50 p-1.5">{icon}</div>
      </div>
      <p className="mt-3 text-2xl font-bold tracking-tight text-slate-900">{value}</p>
      <p className="mt-1 text-xs text-slate-500">{detail}</p>
    </div>
  );
}
