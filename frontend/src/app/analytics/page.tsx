"use client";

import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download, RefreshCw } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { ApiError } from "@/lib/api/client";
import {
  exportCompanyReportApi,
  fetchClientReportApi,
  fetchCompanyReportApi,
  fetchEmployeeSelfReportApi,
} from "@/lib/api/reports";
import type {
  ClientPublishedReportResponse,
  CompanyReportResponse,
  EmployeeSelfReportResponse,
} from "@/types/api";

function fmtRate(val: number | null): string {
  return val === null ? "No closed items yet" : `${val}%`;
}

export default function AnalyticsPage() {
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const isAdminWithReports = Boolean(
    ws?.is_founder ||
      ws?.role === "owner" ||
      (ws?.access_kind === "admin" && ws?.capabilities?.includes("reports"))
  );
  const isDelegatedAdminNoReports = Boolean(
    ws &&
      ws.access_kind === "admin" &&
      !ws.is_founder &&
      ws.role !== "owner" &&
      !isAdminWithReports
  );
  const isClient = ws?.role === "client";

  const [companyRep, setCompanyRep] = useState<CompanyReportResponse | null>(null);
  const [empRep, setEmpRep] = useState<EmployeeSelfReportResponse | null>(null);
  const [clientRep, setClientRep] = useState<ClientPublishedReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!ws || auth.isDemoMode || isDelegatedAdminNoReports) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      if (isClient) {
        setClientRep(await fetchClientReportApi());
      } else if (isAdminWithReports) {
        setCompanyRep(await fetchCompanyReportApi());
      } else {
        setEmpRep(await fetchEmployeeSelfReportApi());
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load reports");
    } finally {
      setLoading(false);
    }
  }, [ws, auth.isDemoMode, isClient, isAdminWithReports, isDelegatedAdminNoReports]);

  useEffect(() => {
    void load();
  }, [load]);

  if (isDelegatedAdminNoReports) {
    return (
      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
        <p className="font-semibold">Analytics Restricted</p>
        <p className="mt-1 text-xs text-amber-800">
          Your delegated admin capabilities do not include the{" "}
          <code className="rounded bg-amber-100 px-1 py-0.5 font-mono">reports</code> capability.
        </p>
      </div>
    );
  }

  if (auth.isDemoMode) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
        Exit demo mode to inspect real event-derived analytics across tasks, reviews, and feedback.
      </div>
    );
  }

  async function handleExport(fmt: "csv" | "json") {
    try {
      const { blob, filename } = await exportCompanyReportApi(fmt);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Export failed");
    }
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <BarChart3 className="h-6 w-6 text-indigo-600" />
            Analytics &amp; Delivery Reports
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Metrics derived strictly from persisted task events, revision reviews, and client
            ratings. Undated tasks are tracked explicitly.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isAdminWithReports ? (
            <>
              <button
                type="button"
                onClick={() => void handleExport("csv")}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700"
              >
                <Download className="h-3.5 w-3.5" /> CSV
              </button>
              <button
                type="button"
                onClick={() => void handleExport("json")}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700"
              >
                <Download className="h-3.5 w-3.5" /> JSON
              </button>
            </>
          ) : null}
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
          </button>
        </div>
      </header>

      {error ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      ) : null}

      {companyRep ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard label="Completed Tasks" value={`${companyRep.tasks_completed} / ${companyRep.tasks_total}`} />
            <MetricCard label="On-Time Delivery" value={fmtRate(companyRep.on_time_rate)} />
            <MetricCard label="First-Pass Approval" value={fmtRate(companyRep.first_pass_approval_rate)} />
            <MetricCard
              label="Client Satisfaction"
              value={
                companyRep.client_satisfaction_avg === null
                  ? "No ratings yet"
                  : `${companyRep.client_satisfaction_avg} / 5 (${companyRep.client_feedback_count})`
              }
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <MetricCard label="Active / Published Projects" value={`${companyRep.projects_active} / ${companyRep.projects_published}`} />
            <MetricCard label="Overdue Open Tasks" value={String(companyRep.tasks_overdue)} />
            <MetricCard label="Undated Open Tasks" value={String(companyRep.tasks_undated_open)} />
          </div>

          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">Team Workload &amp; Quality</h2>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 uppercase">
                  <tr>
                    <th className="py-2 pr-4">Staff Member</th>
                    <th className="px-3 py-2">Open</th>
                    <th className="px-3 py-2">Overdue</th>
                    <th className="px-3 py-2">Undated</th>
                    <th className="px-3 py-2">Completed</th>
                    <th className="px-3 py-2">On-Time</th>
                    <th className="pl-3 py-2">First-Pass</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {companyRep.staff_metrics.map((s) => (
                    <tr key={s.user_id}>
                      <td className="py-2.5 pr-4 font-semibold text-slate-900">{s.full_name}</td>
                      <td className="px-3 py-2.5">{s.open_tasks}</td>
                      <td className="px-3 py-2.5 text-rose-700">{s.overdue_tasks}</td>
                      <td className="px-3 py-2.5 text-slate-500">{s.undated_open_tasks}</td>
                      <td className="px-3 py-2.5 text-emerald-700">{s.completed_tasks}</td>
                      <td className="px-3 py-2.5">{fmtRate(s.on_time_rate)}</td>
                      <td className="pl-3 py-2.5">{fmtRate(s.first_pass_approval_rate)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : null}

      {empRep ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard label="Open Assigned Tasks" value={String(empRep.open_tasks)} />
          <MetricCard label="Completed Tasks" value={String(empRep.completed_tasks)} />
          <MetricCard label="Overdue / Undated" value={`${empRep.overdue_tasks} / ${empRep.undated_open_tasks}`} />
          <MetricCard label="First-Pass Approval" value={fmtRate(empRep.first_pass_approval_rate)} />
        </div>
      ) : null}

      {clientRep ? (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <MetricCard label="Published Projects" value={String(clientRep.published_projects.length)} />
            <MetricCard
              label="Milestones Achieved"
              value={`${clientRep.published_milestones_achieved} / ${clientRep.published_milestones_total}`}
            />
            <MetricCard label="Submitted Ratings" value={String(clientRep.submitted_ratings_count)} />
          </div>
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">Published Project Progress</h2>
            <div className="mt-3 space-y-2">
              {clientRep.published_projects.map((p) => (
                <div key={p.id} className="flex items-center justify-between rounded-xl bg-slate-50 p-3 text-xs">
                  <span className="font-semibold text-slate-900">{p.title}</span>
                  <span className="font-bold text-indigo-700">{p.progress_percent}%</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      ) : null}
    </div>
  );
}

function MetricCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className="mt-1.5 text-2xl font-bold text-slate-900">{value}</p>
    </div>
  );
}
