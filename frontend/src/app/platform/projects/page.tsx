"use client";

import React, { useCallback, useEffect, useState } from "react";
import { FolderKanban } from "lucide-react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { listPlatformProjects } from "@/lib/api/platform";
import { formatUtcDate } from "@/lib/format";
import type { PlatformProjectSummary } from "@/types/api";

export default function PlatformProjectsPage() {
  const [projects, setProjects] = useState<PlatformProjectSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProjects(await listPlatformProjects());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load platform projects.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <PlatformGuard
      title="Platform Projects"
      subtitle="Cross-company project oversight (private message content excluded)."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {projects.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <FolderKanban className="mx-auto h-10 w-10 text-slate-400" />
          <p className="mt-3 text-sm font-semibold text-slate-700">No projects recorded yet</p>
          <p className="mt-1 text-xs text-slate-500">Project records will appear here once created by workspace teams.</p>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {projects.map((p) => (
            <div key={p.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex items-start justify-between gap-2">
                <h2 className="text-sm font-bold text-slate-900">{p.title}</h2>
                <Badge variant="indigo">{p.state}</Badge>
              </div>
              <p className="mt-1 text-xs text-slate-500">{p.business_name || p.business_id}</p>
              <p className="mt-3 text-[11px] text-slate-400">
                Due: {p.due_at ? formatUtcDate(p.due_at) : "Unscheduled"}
              </p>
            </div>
          ))}
        </div>
      )}
    </PlatformGuard>
  );
}
