"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { FormEvent, useCallback, useEffect, useState } from "react";
import { Building2, CheckCircle2, KeyRound, RefreshCw, Send, XCircle } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import {
  listMyApplications,
  submitCompanyApplication,
  withdrawMyApplication,
} from "@/lib/api/applications";
import { formatUtcDateTime } from "@/lib/format";
import type { CompanyApplicationResponse } from "@/types/api";

export default function ApplicationsStatusPage() {
  const router = useRouter();
  const auth = useAuthSession();
  const { pushToast } = useClientMind();

  const [apps, setApps] = useState<CompanyApplicationResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [resubmitOpen, setResubmitOpen] = useState(false);
  const [companyName, setCompanyName] = useState("");
  const [industry, setIndustry] = useState("");
  const [description, setDescription] = useState("");

  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setApps(await listMyApplications());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load application status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (auth.status === "authenticated" && !auth.isDemoMode) {
      void load();
    } else if (auth.status !== "loading") {
      setLoading(false);
    }
  }, [auth.isDemoMode, auth.status, load]);

  const hasPending = apps.some((a) => a.state === "pending");

  async function handleSubmitNew(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const created = await submitCompanyApplication({
        company_name: companyName.trim(),
        industry: industry.trim() || null,
        description: description.trim() || null,
      });
      setApps((prev) => [created, ...prev]);
      setResubmitOpen(false);
      setCompanyName("");
      setIndustry("");
      setDescription("");
      pushToast("Application submitted for CEO review", "emerald");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Submission failed", "rose");
    } finally {
      setBusy(false);
    }
  }

  async function handleWithdraw(id: string) {
    setBusy(true);
    try {
      const updated = await withdrawMyApplication(id);
      setApps((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      pushToast("Application withdrawn", "amber");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Withdrawal failed", "rose");
    } finally {
      setBusy(false);
    }
  }

  async function handleActivate(e: FormEvent) {
    e.preventDefault();
    const token = String(new FormData(e.currentTarget as HTMLFormElement).get("activation") ?? "").trim();
    if (!token || busy) return;
    setBusy(true);
    try {
      const membership = await auth.acceptActivation(token);
      setApps((rows) => rows.map((row) => row.business_id === membership.business_id
        ? { ...row, company_lifecycle_state: "active" } : row));
      pushToast("Workspace activated!", "emerald");
      router.replace("/");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Activation failed", "rose");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Company Applications &amp; Activation</h1>
          <p className="mt-1 text-xs text-slate-500">
            Track Platform CEO approval, review rejection feedback, resubmit, or activate an approved workspace.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
          {!hasPending ? (
            <button
              type="button"
              onClick={() => setResubmitOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Send className="h-3.5 w-3.5" /> New Application
            </button>
          ) : null}
        </div>
      </div>

      {loading ? (
        <p role="status" className="rounded-2xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
          Loading application history...
        </p>
      ) : error ? (
        <p role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-xs text-rose-800">
          {error}
        </p>
      ) : apps.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Building2 className="mx-auto h-10 w-10 text-slate-400" />
          <p className="mt-3 text-sm font-semibold text-slate-800">No company applications yet</p>
          <p className="mt-1 text-xs text-slate-500">Submit an application to request a workspace.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {apps.map((app) => (
            <div key={app.id} className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-bold text-slate-900">{app.requested_name}</h2>
                    <Badge
                      variant={
                        app.state === "approved"
                          ? "emerald"
                          : app.state === "rejected"
                            ? "rose"
                            : app.state === "withdrawn"
                              ? "slate"
                              : "amber"
                      }
                    >
                      {app.state}
                    </Badge>
                    {app.company_lifecycle_state ? (
                      <Badge variant={app.company_lifecycle_state === "active" ? "indigo" : "amber"}>
                        {app.company_lifecycle_state.replace("_", " ")}
                      </Badge>
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {app.industry || "No industry"} · Submitted {formatUtcDateTime(app.submitted_at)}
                  </p>
                </div>

                {app.state === "pending" ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleWithdraw(app.id)}
                    className="inline-flex items-center gap-1 rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                  >
                    <XCircle className="h-3.5 w-3.5" /> Withdraw
                  </button>
                ) : null}
              </div>

              {app.reason ? (
                <div className="mt-3 rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs text-slate-700">
                  <strong>Review Note:</strong> {app.reason}
                </div>
              ) : null}

              {app.state === "approved" && app.company_lifecycle_state === "activation_pending" &&
                !auth.memberships.some((m) => m.business_id === app.business_id) ? (
                <form
                  onSubmit={(e) => void handleActivate(e)}
                  className="mt-4 rounded-xl border border-indigo-200 bg-indigo-50/70 p-4 space-y-3"
                >
                  <p className="flex items-center gap-1.5 text-xs font-bold text-indigo-900">
                    <KeyRound className="h-4 w-4" />
                    Workspace Approved — Enter Founder Activation Token
                  </p>
                  <p className="text-[11px] text-indigo-800">
                    Enter the one-time token from the platform administrator below (expires{" "}
                    {app.activation_expires_at ? formatUtcDateTime(app.activation_expires_at) : "within 7 days"}).
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <input
                      required
                      name="activation"
                      autoComplete="off"
                      placeholder="act...."
                      className="min-w-[240px] flex-1 rounded-xl border border-indigo-200 bg-white px-3 py-2 text-xs font-mono"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Activate Workspace
                    </button>
                  </div>
                </form>
              ) : null}
            </div>
          ))}
        </div>
      )}

      {auth.activeWorkspace ? (
        <div className="text-center">
          <Link href="/" className="text-xs font-semibold text-indigo-600 hover:underline">
            Return to Active Workspace →
          </Link>
        </div>
      ) : null}

      <Modal
        open={resubmitOpen}
        onClose={() => {
          if (!busy) setResubmitOpen(false);
        }}
        title="Submit Company Application"
        subtitle="Submit or resubmit a workspace request for Platform CEO review."
      >
        <form onSubmit={(e) => void handleSubmitNew(e)} className="space-y-4">
          <label className="block text-xs font-semibold text-slate-700">
            Company Name
            <input
              required
              minLength={2}
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700">
            Industry
            <input
              value={industry}
              onChange={(e) => setIndustry(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700">
            Description
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setResubmitOpen(false)} className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700">
              Cancel
            </button>
            <button type="submit" disabled={busy} className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white">
              {busy ? "Submitting..." : "Submit Application"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
