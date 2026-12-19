"use client";

import React, { useCallback, useEffect, useState } from "react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { listPlatformAudit } from "@/lib/api/platform";
import { formatUtcDateTime } from "@/lib/format";
import type { PlatformEventResponse } from "@/types/api";

export default function PlatformAuditPage() {
  const [events, setEvents] = useState<PlatformEventResponse[]>([]);
  const [filter, setFilter] = useState<"all" | "allowed" | "denied" | "failed">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setEvents(await listPlatformAudit(filter === "all" ? undefined : filter));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit events.");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <PlatformGuard
      title="Platform Audit History"
      subtitle="Immutable record of allowed and denied administrative and security-relevant events."
      loading={loading}
      error={error}
      onRetry={() => void load()}
      actions={
        <div className="flex gap-1.5">
          {(["all", "allowed", "denied", "failed"] as const).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold capitalize ${
                filter === f ? "bg-white text-slate-900" : "bg-white/10 text-white hover:bg-white/20"
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      }
    >
      {events.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-xs text-slate-500">
          No audit events matching this filter.
        </div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                <tr>
                  <th className="px-4 py-3">Time (UTC)</th>
                  <th className="px-4 py-3">Actor Kind</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Object</th>
                  <th className="px-4 py-3">Outcome</th>
                  <th className="px-4 py-3">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {events.map((ev) => (
                  <tr key={`${ev.id}-${ev.trace_id}`} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 text-slate-500">{formatUtcDateTime(ev.occurred_at)}</td>
                    <td className="px-4 py-3 uppercase text-slate-600">{ev.actor_kind}</td>
                    <td className="px-4 py-3 font-mono text-[11px] font-semibold text-slate-900">{ev.action}</td>
                    <td className="px-4 py-3 text-slate-600">{ev.object_kind}</td>
                    <td className="px-4 py-3">
                      <Badge variant={ev.result === "allowed" ? "emerald" : ev.result === "denied" ? "amber" : "rose"}>
                        {ev.result}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-500">{ev.reason_code || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </PlatformGuard>
  );
}
