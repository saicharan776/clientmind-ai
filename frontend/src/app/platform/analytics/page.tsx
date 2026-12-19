"use client";

import React, { useCallback, useEffect, useState } from "react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { getPlatformAnalytics } from "@/lib/api/platform";
import type { PlatformAnalyticsResponse } from "@/types/api";

function DistributionCard({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data);
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
      <h2 className="text-sm font-bold text-slate-900">{title}</h2>
      {entries.length === 0 ? (
        <p className="mt-3 rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
          No recorded rows yet.
        </p>
      ) : (
        <dl className="mt-3 space-y-2 text-xs">
          {entries.map(([k, v]) => (
            <div key={k} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
              <dt className="capitalize text-slate-600">{k.replace(/_/g, " ")}</dt>
              <dd className="font-bold text-slate-900">{v}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

export default function PlatformAnalyticsPage() {
  const [analytics, setAnalytics] = useState<PlatformAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setAnalytics(await getPlatformAnalytics());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load platform analytics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <PlatformGuard
      title="Platform Analytics"
      subtitle="Aggregated distributions computed strictly from persisted database records."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {analytics ? (
        <div className="space-y-6">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            <DistributionCard title="Companies by State" data={analytics.companies_by_state} />
            <DistributionCard title="Members by Base Role" data={analytics.members_by_role} />
            <DistributionCard title="Applications by State" data={analytics.applications_by_state} />
            <DistributionCard title="Projects by State" data={analytics.projects_by_state} />
            <DistributionCard title="Tasks by State" data={analytics.tasks_by_state} />
            <DistributionCard title="Audit Events by Outcome" data={analytics.audit_events_by_result} />
          </div>
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">Metric Definitions</h2>
            <dl className="mt-3 space-y-2 text-xs">
              {Object.entries(analytics.definitions).map(([k, desc]) => (
                <div key={k} className="rounded-xl bg-slate-50 px-3 py-2">
                  <dt className="font-semibold text-slate-800">{k}</dt>
                  <dd className="text-slate-600">{desc}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      ) : null}
    </PlatformGuard>
  );
}
