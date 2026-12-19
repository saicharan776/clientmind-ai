"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ClipboardList, KeyRound, RefreshCw, XCircle } from "lucide-react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { useClientMind } from "@/hooks/useClientMindStore";
import {
  decidePlatformApplication,
  listPlatformApplications,
  resendCompanyActivation,
  revokeCompanyActivation,
} from "@/lib/api/platform";
import { formatUtcDateTime } from "@/lib/format";
import type { ApplicationState, CompanyApplicationResponse } from "@/types/api";

export default function PlatformApplicationsPage() {
  const { pushToast } = useClientMind();
  const [apps, setApps] = useState<CompanyApplicationResponse[]>([]);
  const [filter, setFilter] = useState<ApplicationState | "all">("pending");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [rejectTarget, setRejectTarget] = useState<CompanyApplicationResponse | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [issuedTokenNotice, setIssuedTokenNotice] = useState<{
    company: string;
    token: string;
  } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setApps(await listPlatformApplications(filter === "all" ? undefined : filter));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load applications.");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleApprove(app: CompanyApplicationResponse) {
    setBusyId(app.id);
    try {
      const updated = await decidePlatformApplication(app.id, "approve", "Approved by Platform CEO");
      if (updated.activation_token) {
        setIssuedTokenNotice({ company: updated.requested_name, token: updated.activation_token });
      }
      pushToast(`Approved "${updated.requested_name}" (activation pending)`, "emerald");
      await load();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Approval failed", "rose");
    } finally {
      setBusyId(null);
    }
  }

  async function handleRejectSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!rejectTarget || rejectReason.trim().length < 3) return;
    setBusyId(rejectTarget.id);
    try {
      const updated = await decidePlatformApplication(rejectTarget.id, "reject", rejectReason.trim());
      pushToast(`Rejected "${updated.requested_name}"`, "amber");
      setRejectTarget(null);
      setRejectReason("");
      await load();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Rejection failed", "rose");
    } finally {
      setBusyId(null);
    }
  }

  async function handleResend(businessId: string, name: string) {
    setBusyId(businessId);
    try {
      const res = await resendCompanyActivation(businessId);
      if (res.activation_token) {
        setIssuedTokenNotice({ company: name, token: res.activation_token });
      }
      pushToast(res.message, "indigo");
      await load();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Resend failed", "rose");
    } finally {
      setBusyId(null);
    }
  }

  async function handleRevoke(businessId: string) {
    setBusyId(businessId);
    try {
      const res = await revokeCompanyActivation(businessId);
      setIssuedTokenNotice(null);
      pushToast(res.message, "amber");
      await load();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Revocation failed", "rose");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <PlatformGuard
      title="Company Registration Applications"
      subtitle="Review company onboarding requests, enforce independent CEO approval, and manage founder activation links."
      loading={loading}
      error={error}
      onRetry={() => void load()}
      actions={
        <div className="flex flex-wrap gap-1.5">
          {(["pending", "approved", "rejected", "withdrawn", "all"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setFilter(tab)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold capitalize ${
                filter === tab ? "bg-white text-slate-900" : "bg-white/10 text-white hover:bg-white/20"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
      }
    >
      {issuedTokenNotice ? (
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50 p-4 text-xs text-indigo-950">
          <p className="flex items-center gap-1.5 font-bold">
            <KeyRound className="h-4 w-4 text-indigo-600" />
            One-Time Activation Token Generated for {issuedTokenNotice.company}
          </p>
          <p className="mt-1 text-indigo-800">
            Send this token privately to the verified applicant. They must sign in and enter it on the Company Applications page.
          </p>
          <code className="mt-2 block break-all rounded-lg bg-white px-3 py-2 font-mono text-[11px]">
            {issuedTokenNotice.token}
          </code>
          <button type="button" className="mt-3 font-semibold underline"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(issuedTokenNotice.token);
                pushToast("Activation token copied.", "emerald");
              } catch {
                pushToast("Select the activation token and copy it manually.", "amber");
              }
            }}>Copy activation token</button>
          <button type="button" className="ml-4 font-semibold underline"
            onClick={() => setIssuedTokenNotice(null)}>Dismiss token</button>
        </div>
      ) : null}

      {apps.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <ClipboardList className="mx-auto h-10 w-10 text-slate-400" />
          <h2 className="mt-3 text-sm font-bold text-slate-900">
            No {filter === "all" ? "" : `${filter} `}company applications
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Submitted applications will appear here for approval or rejection.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {apps.map((app) => (
            <div key={app.id} className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex flex-wrap items-start justify-between gap-4">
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
                        {app.company_lifecycle_state}
                      </Badge>
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-slate-600">
                    Applicant: <strong>{app.applicant_name || app.applicant}</strong> ({app.applicant_email || "verified email"}) · Industry: {app.industry || "—"}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    Submitted {formatUtcDateTime(app.submitted_at)}
                    {app.contact_email ? ` · Contact: ${app.contact_email}` : ""}
                    {app.contact_phone ? ` · ${app.contact_phone}` : ""}
                  </p>
                  {app.description ? (
                    <p className="mt-2 max-w-2xl text-xs text-slate-700">{app.description}</p>
                  ) : null}
                  {app.reason ? (
                    <p className="mt-2 text-xs text-slate-600">
                      <strong>Decision note:</strong> {app.reason}
                    </p>
                  ) : null}
                </div>

                <div className="flex flex-wrap gap-2">
                  {app.state === "pending" ? (
                    <>
                      <button
                        type="button"
                        disabled={busyId === app.id}
                        onClick={() => void handleApprove(app)}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                      </button>
                      <button
                        type="button"
                        disabled={busyId === app.id}
                        onClick={() => {
                          setRejectTarget(app);
                          setRejectReason("");
                        }}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Reject
                      </button>
                    </>
                  ) : null}

                  {app.state === "approved" &&
                  app.business_id &&
                  app.company_lifecycle_state === "activation_pending" ? (
                    <>
                      <button
                        type="button"
                        disabled={busyId === app.business_id}
                        onClick={() => void handleResend(app.business_id!, app.requested_name)}
                        className="inline-flex items-center gap-1 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700"
                      >
                        <RefreshCw className="h-3.5 w-3.5" /> Resend Activation
                      </button>
                      <button
                        type="button"
                        disabled={busyId === app.business_id}
                        onClick={() => void handleRevoke(app.business_id!)}
                        className="inline-flex items-center gap-1 rounded-xl border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-700"
                      >
                        Revoke Link
                      </button>
                    </>
                  ) : null}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <Modal
        open={Boolean(rejectTarget)}
        onClose={() => setRejectTarget(null)}
        title={`Reject ${rejectTarget?.requested_name ?? "Application"}?`}
        subtitle="A mandatory rejection reason is shown to the applicant so they may revise and resubmit."
      >
        <form onSubmit={(e) => void handleRejectSubmit(e)} className="space-y-4">
          <label className="block text-xs font-semibold text-slate-700">
            Rejection Reason
            <textarea
              required
              minLength={3}
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setRejectTarget(null)} className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700">
              Cancel
            </button>
            <button type="submit" disabled={Boolean(busyId)} className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white">
              Reject Application
            </button>
          </div>
        </form>
      </Modal>
    </PlatformGuard>
  );
}
