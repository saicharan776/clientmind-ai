"use client";

import React, { FormEvent, useState } from "react";
import {
  Activity,
  ArrowRight,
  Brain,
  CheckCircle2,
  Edit3,
  GitBranch,
  History,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { runLocalHindsightQuery } from "@/services/hindsightEngine";
import { Badge } from "@/components/ui/Badge";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Modal } from "@/components/ui/Modal";
import { RichText } from "@/components/ui/RichText";
import { formatUtcDate, formatUtcDateTime } from "@/lib/format";
import { MemoryUnit } from "@/types/domain";

export function MemoryView() {
  const {
    workspace,
    visibleClients,
    visibleMemories,
    visibleInteractions,
    visibleCommitments,
    visibleAuditLogs,
    activeRole,
    correctMemory,
    deleteMemory,
  } = useClientMind();

  const [clientFilter, setClientFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "superseded" | "corrected">(
    "all"
  );
  const [search, setSearch] = useState("");
  const [reflectClientId, setReflectClientId] = useState(visibleClients[0]?.id ?? "");
  const [reflectQuery, setReflectQuery] = useState(
    "How have this client's preferences evolved across interactions?"
  );
  const [reflectPreview, setReflectPreview] = useState<{
    mode: "recall" | "reflect";
    answer: string;
    evidenceCount: number;
  } | null>(null);

  const [editingMemory, setEditingMemory] = useState<MemoryUnit | null>(null);
  const [deletingMemory, setDeletingMemory] = useState<MemoryUnit | null>(null);
  const [correctedText, setCorrectedText] = useState("");
  const [correctionReason, setCorrectionReason] = useState("");

  const activeReflectClient =
    visibleClients.find((c) => c.id === reflectClientId) ?? visibleClients[0];

  const evolvedUnits = visibleMemories.filter((m) => Boolean(m.previousText));

  const filteredMemories = visibleMemories.filter((m) => {
    const matchClient = clientFilter === "all" || m.clientId === clientFilter;
    const matchStatus = statusFilter === "all" || m.status === statusFilter;
    const matchText =
      !search ||
      `${m.text} ${m.category} ${m.tags.join(" ")}`
        .toLowerCase()
        .includes(search.toLowerCase());
    return matchClient && matchStatus && matchText;
  });

  function handleRunReflect(e: FormEvent) {
    e.preventDefault();
    if (!activeReflectClient || !reflectQuery.trim()) return;
    const res = runLocalHindsightQuery(
      reflectQuery,
      activeReflectClient,
      visibleMemories,
      visibleInteractions,
      visibleCommitments
    );
    setReflectPreview({
      mode: res.mode,
      answer: res.answer,
      evidenceCount: res.evidence.length,
    });
  }

  function openCorrection(mem: MemoryUnit) {
    setEditingMemory(mem);
    setCorrectedText(mem.text);
    setCorrectionReason("");
  }

  function handleSaveCorrection(e: FormEvent) {
    e.preventDefault();
    if (!editingMemory || !correctedText.trim()) return;
    setReflectPreview(null);
    correctMemory(editingMemory.id, correctedText, correctionReason);
    setEditingMemory(null);
  }

  return (
    <div className="animate-fade-in space-y-8">
      {/* Signature Hero */}
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-indigo-950 via-violet-950 to-slate-900 p-6 text-white shadow-lg sm:p-8">
        <div className="absolute -top-16 -right-16 h-64 w-64 rounded-full bg-teal-400/20 blur-3xl" />
        <div className="relative flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-teal-400/15 px-3 py-1 text-xs font-semibold text-teal-300 ring-1 ring-teal-400/30">
                <Brain className="h-3.5 w-3.5" />
                Hindsight memory simulation
              </span>
              <span className="rounded-full bg-white/10 px-3 py-1 font-mono text-[11px] text-indigo-200">
                {workspace.hindsightBankId}
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
              Memory Intelligence &amp; Evolution
            </h1>
            <p className="max-w-2xl text-sm text-indigo-100/85">
              Inspect every retained fact, track how client preferences evolve chronologically
              without overwriting history, and verify Hindsight audit provenance.
            </p>
          </div>

          <div className="grid grid-cols-3 gap-3 rounded-2xl bg-white/10 p-4 text-center backdrop-blur-xs ring-1 ring-white/15">
            <div>
              <p className="text-[10px] font-semibold uppercase text-indigo-200">Retained</p>
              <p className="mt-1 text-xl font-bold">{visibleMemories.length}</p>
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase text-indigo-200">Evolutions</p>
              <p className="mt-1 text-xl font-bold text-teal-300">{evolvedUnits.length}</p>
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase text-indigo-200">Audit Rate</p>
              <p className="mt-1 text-xl font-bold text-emerald-300">100%</p>
            </div>
          </div>
        </div>
      </section>

      {/* Preference Evolution Showcase */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900">
              <GitBranch className="h-5 w-5 text-violet-600" />
              Preference Evolution Timeline (Historical vs. Current)
            </h2>
            <p className="text-xs text-slate-500">
              Hindsight preserves earlier beliefs while promoting updated preferences—never
              silently overwriting context.
            </p>
          </div>
          <Badge variant="violet">{evolvedUnits.length} tracked shifts</Badge>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          {evolvedUnits.map((mem) => {
            const client = visibleClients.find((c) => c.id === mem.clientId);
            return (
              <div
                key={mem.id}
                className="rounded-2xl border border-violet-200/80 bg-white p-5 shadow-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="text-sm font-bold text-slate-900">
                      {client?.name ?? "Client"}
                    </span>
                    <span className="ml-2 text-xs text-slate-500">{client?.companyName}</span>
                  </div>
                  <Badge variant="violet">Confidence {Math.round(mem.confidence * 100)}%</Badge>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
                  <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                    <p className="text-[10px] font-bold uppercase text-amber-800">
                      Original Belief (Preserved)
                    </p>
                    <p className="mt-1 text-xs text-slate-700">{mem.previousText}</p>
                  </div>

                  <ArrowRight className="mx-auto h-4 w-4 text-violet-500" />

                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
                    <p className="text-[10px] font-bold uppercase text-emerald-800">
                      Current Active Belief
                    </p>
                    <p className="mt-1 text-xs font-medium text-slate-900">{mem.text}</p>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between text-[11px] text-slate-500">
                  <span>
                    Updated {formatUtcDate(mem.occurredAt)} · Source: {mem.sourceType} interaction
                  </span>
                  <span className="font-mono text-slate-400">
                    Ref: {mem.interactionId ?? mem.id}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Live Reflect Sandbox */}
      <section className="rounded-2xl border border-indigo-200/80 bg-white p-6 shadow-xs">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Hindsight Reflect Synthesis Explorer
            </h2>
            <p className="text-xs text-slate-500">
              Test multi-interaction synthesis over retained memories for any authorized client.
            </p>
          </div>
          <Badge variant="indigo">Local simulation</Badge>
        </div>

        <form onSubmit={handleRunReflect} className="mt-4 grid gap-3 sm:grid-cols-4">
          <select
            value={activeReflectClient?.id ?? ""}
            onChange={(e) => { setReflectPreview(null); setReflectClientId(e.target.value); }}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold"
          >
            {visibleClients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <input
            value={reflectQuery}
            onChange={(e) => { setReflectPreview(null); setReflectQuery(e.target.value); }}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs sm:col-span-2"
            placeholder="Ask a cross-interaction reflection question..."
          />
          <button
            type="submit"
            className="rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2 text-xs font-semibold text-white hover:opacity-95"
          >
            Run Reflect
          </button>
        </form>

        {reflectPreview ? (
          <div className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50/50 p-4 text-sm text-slate-800">
            <div className="mb-1.5 flex items-center justify-between">
              <Badge variant="violet">{reflectPreview.mode.toUpperCase()} Output</Badge>
              <span className="text-xs text-slate-500">
                Grounded in {reflectPreview.evidenceCount} memories
              </span>
            </div>
            <RichText text={reflectPreview.answer} className="text-xs text-slate-800" />
          </div>
        ) : null}
      </section>

      {/* Retained Facts Explorer */}
      <section className="space-y-4">
        <div className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search className="absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search retained facts, tags, or sources..."
              className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pr-3 pl-9 text-xs"
            />
          </div>

          <div className="flex flex-wrap gap-2">
            <select
              value={clientFilter}
              onChange={(e) => setClientFilter(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium"
            >
              <option value="all">All Clients</option>
              {visibleClients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium"
            >
              <option value="all">All States</option>
              <option value="active">Active</option>
              <option value="superseded">Superseded</option>
              <option value="corrected">Corrected</option>
            </select>
          </div>
        </div>

        <div className="space-y-3">
          {filteredMemories.map((mem) => {
            const client = visibleClients.find((c) => c.id === mem.clientId);
            return (
              <div
                key={mem.id}
                className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-slate-900">
                      {client?.name ?? "Client"}
                    </span>
                    <Badge variant="indigo">{mem.category}</Badge>
                    <Badge variant="teal">{mem.factType}</Badge>
                    <Badge
                      variant={
                        mem.status === "active"
                          ? "emerald"
                          : mem.status === "superseded"
                          ? "amber"
                          : "slate"
                      }
                    >
                      {mem.status}
                    </Badge>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => openCorrection(mem)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Edit3 className="h-3 w-3" />
                      Correct
                    </button>
                    {activeRole === "owner" ? (
                      <button
                        type="button"
                        onClick={() => setDeletingMemory(mem)}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        <Trash2 className="h-3 w-3" />
                        Delete memory
                      </button>
                    ) : null}
                  </div>
                </div>

                <p className="mt-2.5 text-sm text-slate-800">{mem.text}</p>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1.5">
                    {mem.tags.map((t) => (
                      <span
                        key={t}
                        className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[10px] text-slate-600"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                  <span className="text-[11px] text-slate-400">
                    Occurred {formatUtcDate(mem.occurredAt)} · Confidence{" "}
                    {Math.round(mem.confidence * 100)}%
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Memory Audit History */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <History className="h-4 w-4 text-teal-600" />
            Hindsight Retrieval &amp; Audit History
          </h2>
          <Badge variant="emerald">
            <Activity className="h-3 w-3" />
            {visibleAuditLogs.length} Operations
          </Badge>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500 uppercase">
              <tr>
                <th className="py-2.5 pr-4">Operation</th>
                <th className="py-2.5 pr-4">Summary</th>
                <th className="py-2.5 pr-4">Actor</th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5 pr-4">Latency</th>
                <th className="py-2.5">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visibleAuditLogs.map((log) => (
                <tr key={log.id}>
                  <td className="py-2.5 pr-4">
                    <Badge variant="indigo">{log.operation}</Badge>
                  </td>
                  <td className="py-2.5 pr-4 text-slate-700">{log.summary}</td>
                  <td className="py-2.5 pr-4 text-slate-600">
                    {log.actorName} ({log.actorRole})
                  </td>
                  <td className="py-2.5 pr-4">
                    <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
                      <CheckCircle2 className="h-3 w-3" />
                      {log.status}
                    </span>
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-500">{log.latencyMs}ms</td>
                  <td className="py-2.5 text-slate-400">
                    {formatUtcDateTime(log.createdAt)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Memory Correction Modal */}
      <Modal
        open={Boolean(editingMemory)}
        onClose={() => setEditingMemory(null)}
        title="Correct Memory Fact"
        subtitle="Preserves the original memory record while creating a verified correction."
      >
        <form onSubmit={handleSaveCorrection} className="space-y-4">
          <label className="block text-xs font-semibold text-slate-700">
            Corrected Statement
            <textarea
              rows={4}
              required
              value={correctedText}
              onChange={(e) => setCorrectedText(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 p-3 text-sm"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700">
            Correction Reason
            <input
              value={correctionReason}
              onChange={(e) => setCorrectionReason(e.target.value)}
              placeholder="e.g., Clarified during Dec follow-up call"
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditingMemory(null)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Save Verified Correction
            </button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(deletingMemory)}
        onClose={() => setDeletingMemory(null)}
        onConfirm={() => {
          if (deletingMemory) {
            deleteMemory(deletingMemory.id);
            setReflectPreview(null);
          }
        }}
        title="Delete Retained Memory?"
        description="This removes the selected memory unit from the local demo store and records an audit entry."
        previewText={deletingMemory?.text}
        confirmLabel="Delete Memory"
        tone="danger"
      />
    </div>
  );
}
