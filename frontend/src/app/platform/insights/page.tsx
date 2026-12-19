"use client";

import React, { FormEvent, useCallback, useEffect, useState } from "react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { askPlatformCeoAiApi } from "@/lib/api/ai";
import { getPlatformInsights } from "@/lib/api/platform";
import type { PlatformInsightsResponse, ScopedAiAskResponse } from "@/types/api";

export default function PlatformInsightsPage() {
  const [insights, setInsights] = useState<PlatformInsightsResponse | null>(null);
  const [aiQuery, setAiQuery] = useState("");
  const [aiAnswer, setAiAnswer] = useState<ScopedAiAskResponse | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setInsights(await getPlatformInsights());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load platform insights.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <PlatformGuard
      title="Platform AI Insights & Operational Risks"
      subtitle="Verified risk alerts derived from tenant/task/bank states and AI integration posture."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {insights ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">Active Risk Signals</h2>
            <div className="mt-4 space-y-3">
              {insights.risks.length === 0 ? (
                <p className="rounded-xl border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                  No operational risks flagged.
                </p>
              ) : (
                insights.risks.map((r) => (
                  <div key={r.code} className="rounded-xl border border-slate-100 bg-slate-50 p-4 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-slate-900">{r.title}</span>
                      <Badge variant={r.severity === "high" ? "rose" : r.severity === "medium" ? "amber" : "indigo"}>
                        {r.severity} ({r.count})
                      </Badge>
                    </div>
                    <p className="mt-1 text-slate-600">{r.detail}</p>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">AI Provider & Memory Audit Posture</h2>
            <dl className="mt-4 space-y-2.5 text-xs">
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt>Groq Configured</dt>
                <Badge variant={insights.ai_summary.groq_configured ? "emerald" : "amber"}>
                  {String(insights.ai_summary.groq_configured)}
                </Badge>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt>Hindsight Configured</dt>
                <Badge variant={insights.ai_summary.hindsight_configured ? "emerald" : "slate"}>
                  {String(insights.ai_summary.hindsight_configured)}
                </Badge>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt>Total Memory Events</dt>
                <dd className="font-bold">{insights.ai_summary.total_memory_events}</dd>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt>Failed Memory Events</dt>
                <dd className="font-bold">{insights.ai_summary.failed_memory_events}</dd>
              </div>
            </dl>
            <p className="mt-3 text-[11px] text-slate-500">{insights.ai_summary.note}</p>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:col-span-2">
            <h2 className="text-sm font-bold text-slate-900">
              Platform CEO AI Advisor (Aggregate Posture Only)
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Synthesizes platform risk counts &amp; health without touching private tenant
              messages or client notes.
            </p>
            <form
              onSubmit={async (e: FormEvent) => {
                e.preventDefault();
                if (!aiQuery.trim()) return;
                setAiBusy(true);
                try {
                  setAiAnswer(await askPlatformCeoAiApi(aiQuery.trim()));
                } finally {
                  setAiBusy(false);
                }
              }}
              className="mt-3 flex gap-2"
            >
              <input
                value={aiQuery}
                onChange={(e) => setAiQuery(e.target.value)}
                placeholder="Ask about overdue items, memory sync health, or security posture..."
                className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-xs"
              />
              <button
                type="submit"
                disabled={aiBusy}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
              >
                {aiBusy ? "Analyzing..." : "Analyze"}
              </button>
            </form>
            {aiAnswer ? (
              <div className="mt-3 rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs text-slate-700">
                <p className="font-semibold">
                  Status: {aiAnswer.provider_status} ({aiAnswer.scope_summary})
                </p>
                <p className="mt-1 whitespace-pre-line">{aiAnswer.answer}</p>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </PlatformGuard>
  );
}
