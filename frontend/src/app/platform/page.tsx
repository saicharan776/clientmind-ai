"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Brain,
  Building2,
  CheckCircle2,
  Clock,
  FolderKanban,
  Server,
  Shield,
  Users,
} from "lucide-react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { formatUtcDateTime } from "@/lib/format";
import { getPlatformOverview } from "@/lib/api/platform";
import type { PlatformOverviewResponse } from "@/types/api";

export default function PlatformOverviewPage() {
  const [overview, setOverview] = useState<PlatformOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setOverview(await getPlatformOverview());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load platform overview.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = overview
    ? [
        { label: "Total Companies", value: overview.total_companies, icon: Building2 },
        { label: "Active Companies", value: overview.active_companies, icon: CheckCircle2 },
        { label: "Suspended Companies", value: overview.suspended_companies, icon: AlertTriangle },
        { label: "Pending Applications", value: overview.pending_applications, icon: Clock },
        { label: "Company Admins", value: overview.company_admins, icon: Shield },
        { label: "Employees", value: overview.employees, icon: Users },
        { label: "Clients", value: overview.clients, icon: Users },
        { label: "Active Projects", value: overview.active_projects, icon: FolderKanban },
        { label: "Pending Work", value: overview.pending_work, icon: Clock },
        { label: "Completed Work", value: overview.completed_work, icon: CheckCircle2 },
        { label: "Overdue Work", value: overview.overdue_work, icon: AlertTriangle },
        { label: "Memory Events", value: overview.ai_insights.total_memory_events, icon: Brain },
      ]
    : [];

  return (
    <PlatformGuard
      title="Platform CEO Dashboard"
      subtitle="Database-backed platform governance, company lifecycles, operational risks, and audit trail."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {overview ? (
        <div className="space-y-6">
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {metrics.map((m) => {
              const Icon = m.icon;
              return (
                <div
                  key={m.label}
                  className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
                >
                  <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
                    <span>{m.label}</span>
                    <Icon className="h-4 w-4 text-indigo-600" />
                  </div>
                  <p className="mt-2 text-2xl font-bold text-slate-900">{m.value}</p>
                </div>
              );
            })}
          </section>

          <section className="grid gap-6 lg:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <AlertTriangle className="h-4 w-4 text-amber-600" />
                  Operational Risks
                </h2>
                <Link href="/platform/insights" className="text-xs font-semibold text-indigo-600 hover:underline">
                  Details
                </Link>
              </div>
              <div className="mt-4 space-y-3">
                {overview.operational_risks.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                    No active operational risk flags recorded.
                  </p>
                ) : (
                  overview.operational_risks.map((r) => (
                    <div key={r.code} className="rounded-xl border border-slate-100 bg-slate-50 p-3.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">{r.title}</span>
                        <Badge variant={r.severity === "high" ? "rose" : r.severity === "medium" ? "amber" : "indigo"}>
                          {r.severity}
                        </Badge>
                      </div>
                      <p className="mt-1 text-slate-600">{r.detail}</p>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <Brain className="h-4 w-4 text-violet-600" />
                  AI & Provider Posture
                </h2>
              </div>
              <dl className="mt-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Groq Config</dt>
                  <Badge variant={overview.ai_insights.groq_configured ? "emerald" : "amber"}>
                    {overview.ai_insights.groq_configured ? "Configured" : "Unconfigured"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Hindsight Cloud</dt>
                  <Badge variant={overview.ai_insights.hindsight_configured ? "emerald" : "slate"}>
                    {overview.ai_insights.hindsight_configured ? "Configured" : "Disabled"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Banks Pending/Failed</dt>
                  <span className="font-bold text-slate-900">{overview.ai_insights.banks_pending_or_failed}</span>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Failed Memory Events</dt>
                  <span className="font-bold text-slate-900">{overview.ai_insights.failed_memory_events}</span>
                </div>
              </dl>
              <p className="mt-3 text-[11px] text-slate-500">{overview.ai_insights.note}</p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <Server className="h-4 w-4 text-teal-600" />
                  System Health
                </h2>
                <Link href="/platform/settings" className="text-xs font-semibold text-indigo-600 hover:underline">
                  Security
                </Link>
              </div>
              <dl className="mt-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Environment</dt>
                  <Badge variant="indigo">{overview.system_health.environment}</Badge>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Supabase Auth/DB</dt>
                  <Badge variant={overview.system_health.supabase_configured ? "emerald" : "rose"}>
                    {overview.system_health.supabase_configured ? "Configured" : "Missing"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">Brevo Mailer</dt>
                  <Badge variant={overview.system_health.brevo_configured ? "emerald" : "slate"}>
                    {overview.system_health.brevo_configured ? "Configured" : "Unconfigured"}
                  </Badge>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-medium text-slate-600">CEO MFA Enforcement</dt>
                  <Badge variant={overview.system_health.ceo_mfa_enforced ? "emerald" : "amber"}>
                    {overview.system_health.ceo_mfa_enforced ? "Enforced" : "Optional"}
                  </Badge>
                </div>
              </dl>
            </div>
          </section>

          <section className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <Activity className="h-4 w-4 text-indigo-600" />
                  Recent Platform Activity
                </h2>
                <Link href="/platform/audit" className="text-xs font-semibold text-indigo-600 hover:underline">
                  Full Audit Log
                </Link>
              </div>
              <div className="mt-4 space-y-2.5">
                {overview.recent_activity.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                    No platform events recorded yet.
                  </p>
                ) : (
                  overview.recent_activity.map((ev) => (
                    <div key={`${ev.id}-${ev.trace_id}`} className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2.5 text-xs">
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-slate-900">{ev.action}</p>
                        <p className="text-[11px] text-slate-500">
                          {ev.actor_kind} · {ev.object_kind} · {formatUtcDateTime(ev.occurred_at)}
                        </p>
                      </div>
                      <Badge variant={ev.result === "allowed" ? "emerald" : ev.result === "denied" ? "amber" : "rose"}>
                        {ev.result}
                      </Badge>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <h2 className="text-sm font-bold text-slate-900">Administrative Audit History</h2>
              <div className="mt-4 space-y-2.5">
                {overview.audit_history.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                    Audit history will populate as administrative actions run.
                  </p>
                ) : (
                  overview.audit_history.slice(0, 10).map((ev) => (
                    <div key={`hist-${ev.id}-${ev.trace_id}`} className="flex items-center justify-between rounded-xl border border-slate-100 px-3.5 py-2.5 text-xs">
                      <div className="min-w-0">
                        <p className="truncate font-mono text-[11px] font-semibold text-slate-800">{ev.action}</p>
                        <p className="truncate text-[11px] text-slate-500">
                          {ev.reason_code || "No reason code"} · {formatUtcDateTime(ev.occurred_at)}
                        </p>
                      </div>
                      <Badge variant={ev.result === "allowed" ? "indigo" : "rose"}>{ev.result}</Badge>
                    </div>
                  ))
                )}
              </div>
            </div>
          </section>
        </div>
      ) : null}
    </PlatformGuard>
  );
}
