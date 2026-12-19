"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Building2, PauseCircle, PlayCircle } from "lucide-react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { useClientMind } from "@/hooks/useClientMindStore";
import { listPlatformCompanies, updatePlatformCompanyState } from "@/lib/api/platform";
import { formatUtcDateTime } from "@/lib/format";
import type { PlatformCompanySummary } from "@/types/api";

export default function PlatformCompaniesPage() {
  const { pushToast } = useClientMind();
  const [companies, setCompanies] = useState<PlatformCompanySummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [target, setTarget] = useState<PlatformCompanySummary | null>(null);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setCompanies(await listPlatformCompanies());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load companies.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function submitDecision(e: React.FormEvent) {
    e.preventDefault();
    if (!target || reason.trim().length < 3) return;
    setSubmitting(true);
    try {
      const nextState = target.lifecycle_state === "suspended" ? "active" : "suspended";
      const updated = await updatePlatformCompanyState(target.id, nextState, reason.trim());
      setCompanies((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      pushToast(`Company "${updated.name}" marked ${updated.lifecycle_state}`, "indigo");
      setTarget(null);
      setReason("");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Unable to update company state.", "rose");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PlatformGuard
      title="Platform Companies"
      subtitle="Oversee registered businesses, lifecycle status, member/client counts, and administrative holds."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {companies.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Building2 className="mx-auto h-10 w-10 text-slate-400" />
          <p className="mt-3 text-sm font-semibold text-slate-700">No companies registered yet</p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                <tr>
                  <th className="px-4 py-3">Company</th>
                  <th className="px-4 py-3">Origin</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Members / Clients</th>
                  <th className="px-4 py-3">Bank</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {companies.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <p className="font-semibold text-slate-900">{c.name}</p>
                      <p className="text-[11px] text-slate-500">{c.industry || c.slug}</p>
                    </td>
                    <td className="px-4 py-3 capitalize text-slate-600">{c.origin}</td>
                    <td className="px-4 py-3">
                      <Badge variant={c.lifecycle_state === "active" ? "emerald" : c.lifecycle_state === "suspended" ? "rose" : "amber"}>
                        {c.lifecycle_state}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {c.member_count} members · {c.client_count} clients
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={c.bank_status === "ready" ? "emerald" : "amber"}>{c.bank_status}</Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-500">{formatUtcDateTime(c.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          setTarget(c);
                          setReason("");
                        }}
                        className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        {c.lifecycle_state === "suspended" ? (
                          <>
                            <PlayCircle className="h-3.5 w-3.5 text-emerald-600" /> Restore
                          </>
                        ) : (
                          <>
                            <PauseCircle className="h-3.5 w-3.5 text-rose-600" /> Suspend
                          </>
                        )}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <Modal
        open={Boolean(target)}
        onClose={() => {
          if (!submitting) setTarget(null);
        }}
        title={target?.lifecycle_state === "suspended" ? `Restore ${target?.name}?` : `Suspend ${target?.name}?`}
        subtitle="Provide an audit-logged administrative reason (minimum 3 characters)."
      >
        <form onSubmit={(e) => void submitDecision(e)} className="space-y-4">
          <label className="block text-xs font-semibold text-slate-700">
            Reason
            <textarea
              required
              minLength={3}
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Document administrative hold or clearance reason..."
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => setTarget(null)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-60"
            >
              {submitting ? "Updating..." : "Confirm"}
            </button>
          </div>
        </form>
      </Modal>
    </PlatformGuard>
  );
}
