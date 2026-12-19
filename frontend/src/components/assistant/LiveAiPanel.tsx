"use client";

import React, { FormEvent, useEffect, useState } from "react";
import { AlertTriangle, Brain, Send, Sparkles } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { ApiError } from "@/lib/api/client";
import { askScopedAiApi, getAiStatusApi } from "@/lib/api/ai";
import { listProjectsApi } from "@/lib/api/projects";
import { listClientsApi } from "@/lib/api/workspace";
import type {
  AiProviderStatusResponse,
  ClientResponse,
  ProjectResponse,
  ScopedAiAskResponse,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";

export function LiveAiPanel({
  title = "Workspace AI Assistant",
  subtitle = "Answers grounded strictly in your role-scoped workspace data & Hindsight memory.",
}: {
  title?: string;
  subtitle?: string;
}) {
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const isStaff = ws?.role === "owner" || ws?.role === "employee";

  const [statusInfo, setStatusInfo] = useState<AiProviderStatusResponse | null>(null);
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [clients, setClients] = useState<ClientResponse[]>([]);
  const [projectId, setProjectId] = useState("");
  const [clientId, setClientId] = useState("");
  const [mode, setMode] = useState<"Answer" | "Summary" | "Draft" | "RiskReview">("Answer");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<ScopedAiAskResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ws || auth.isDemoMode) return;
    void getAiStatusApi()
      .then(setStatusInfo)
      .catch(() => setStatusInfo(null));
    void listProjectsApi()
      .then((list) => {
        setProjects(list);
        if (list.length > 0 && !projectId) setProjectId(list[0].id);
      })
      .catch(() => setProjects([]));
    if (isStaff) {
      void listClientsApi()
        .then(setClients)
        .catch(() => setClients([]));
    }
  }, [ws, auth.isDemoMode, isStaff, projectId]);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await askScopedAiApi({
        query: query.trim(),
        project_id: projectId || null,
        client_id: isStaff ? clientId || null : null,
        mode,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "AI query failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900">
            <Sparkles className="h-5 w-5 text-indigo-600" />
            {title}
          </h2>
          <p className="text-xs text-slate-500">{subtitle}</p>
        </div>
        {statusInfo ? (
          <div className="flex flex-wrap gap-1.5">
            <Badge variant={statusInfo.groq_status === "unavailable" ? "amber" : "indigo"}>
              Groq: {statusInfo.groq_status}
            </Badge>
            <Badge variant={statusInfo.hindsight_status === "unavailable" ? "slate" : "teal"}>
              <Brain className="h-3 w-3" /> Memory: {statusInfo.hindsight_status}
            </Badge>
          </div>
        ) : null}
      </div>

      {error ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
          {error}
        </div>
      ) : null}

      <form onSubmit={handleAsk} className="space-y-3">
        <div className="grid gap-2 sm:grid-cols-3">
          <select
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
          >
            <option value="">Scope: Workspace / Portal</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                Project: {p.title}
              </option>
            ))}
          </select>
          {isStaff ? (
            <select
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
            >
              <option value="">Any permitted client</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  Client: {c.name}
                </option>
              ))}
            </select>
          ) : (
            <div className="flex items-center rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-500">
              Published portal scope only
            </div>
          )}
          <select
            value={mode}
            onChange={(e) =>
              setMode(e.target.value as "Answer" | "Summary" | "Draft" | "RiskReview")
            }
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
          >
            <option value="Answer">Answer</option>
            <option value="Summary">Summary</option>
            <option value="Draft">Draft Reply</option>
            <option value="RiskReview">Risk Review</option>
          </select>
        </div>

        <div className="flex gap-2">
          <input
            required
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask a grounded question about timeline, deliverables, or decisions..."
            className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm"
          />
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {busy ? "Analyzing..." : "Ask AI"}
          </button>
        </div>
      </form>

      {result ? (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
          {result.degraded ? (
            <div className="flex items-center gap-2 rounded-lg bg-amber-100 px-3 py-2 text-xs font-medium text-amber-900">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              Provider status: {result.provider_status}. Showing verified retrieved workspace facts
              without synthetic AI claims.
            </div>
          ) : null}
          <p className="whitespace-pre-line text-sm text-slate-800">{result.answer}</p>
          {result.evidence.length > 0 ? (
            <div className="border-t border-slate-200 pt-2">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Grounded Evidence ({result.evidence.length})
              </p>
              <ul className="mt-1.5 space-y-1 text-xs text-slate-600">
                {result.evidence.slice(0, 5).map((ev, idx) => (
                  <li key={`${ev.id ?? idx}`}>
                    [{idx + 1}] ({ev.source}) {ev.text}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
