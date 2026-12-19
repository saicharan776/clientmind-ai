"use client";

import React, { useCallback, useEffect, useState } from "react";
import { PauseCircle, PlayCircle, Users } from "lucide-react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import { useClientMind } from "@/hooks/useClientMindStore";
import { listPlatformUsers, updatePlatformUserState } from "@/lib/api/platform";
import type { PlatformUserSummary } from "@/types/api";

export default function PlatformUsersPage() {
  const { pushToast } = useClientMind();
  const [users, setUsers] = useState<PlatformUserSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [target, setTarget] = useState<PlatformUserSummary | null>(null);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setUsers(await listPlatformUsers());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load platform users.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function submitUserState(e: React.FormEvent) {
    e.preventDefault();
    if (!target || reason.trim().length < 3) return;
    setSubmitting(true);
    try {
      const next = target.account_state === "suspended" ? "active" : "suspended";
      const updated = await updatePlatformUserState(target.id, next, reason.trim());
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      pushToast(`Account ${updated.email} updated to ${updated.account_state}`, "indigo");
      setTarget(null);
      setReason("");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Unable to update account state.", "rose");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PlatformGuard
      title="Platform Users"
      subtitle="Manage global account suspension and review workspace membership counts."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {users.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Users className="mx-auto h-10 w-10 text-slate-400" />
          <p className="mt-3 text-sm font-semibold text-slate-700">No users registered yet</p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                <tr>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Authority</th>
                  <th className="px-4 py-3">Global State</th>
                  <th className="px-4 py-3">Memberships</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {users.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <p className="font-semibold text-slate-900">{u.full_name}</p>
                      <p className="text-[11px] text-slate-500">{u.email}</p>
                    </td>
                    <td className="px-4 py-3">
                      {u.is_platform_ceo ? <Badge variant="indigo">Platform CEO</Badge> : <span className="text-slate-500">Tenant User</span>}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={u.account_state === "active" ? "emerald" : "rose"}>{u.account_state}</Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-700">{u.membership_count}</td>
                    <td className="px-4 py-3 text-right">
                      {u.is_platform_ceo ? (
                        <span className="text-[11px] text-slate-400">Protected singleton</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setTarget(u);
                            setReason("");
                          }}
                          className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                        >
                          {u.account_state === "suspended" ? (
                            <>
                              <PlayCircle className="h-3.5 w-3.5 text-emerald-600" /> Restore
                            </>
                          ) : (
                            <>
                              <PauseCircle className="h-3.5 w-3.5 text-rose-600" /> Suspend
                            </>
                          )}
                        </button>
                      )}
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
        title={target?.account_state === "suspended" ? `Restore ${target?.email}?` : `Suspend ${target?.email}?`}
        subtitle="Global account state revokes active session cutoffs immediately upon confirmation."
      >
        <form onSubmit={(e) => void submitUserState(e)} className="space-y-4">
          <label className="block text-xs font-semibold text-slate-700">
            Reason
            <textarea
              required
              minLength={3}
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setTarget(null)} className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700">
              Cancel
            </button>
            <button type="submit" disabled={submitting} className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white">
              {submitting ? "Updating..." : "Confirm"}
            </button>
          </div>
        </form>
      </Modal>
    </PlatformGuard>
  );
}
