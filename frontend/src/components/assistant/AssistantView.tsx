"use client";

import React, { FormEvent, useState } from "react";
import {
  Brain,
  CheckCircle2,
  Copy,
  GitCompare,
  Send,
  Sparkles,
  Wand2,
} from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { RichText } from "@/components/ui/RichText";
import { formatUtcDate, formatUtcTime } from "@/lib/format";
import { ContentDraftKind } from "@/services/hindsightEngine";

const SUGGESTED_QUESTIONS = [
  "What does this client currently prefer and what was their original preference?",
  "What is the client's budget?",
  "What were their previous complaints?",
  "What did we promise this client?",
  "What should I discuss in the next meeting?",
];

const DRAFT_KINDS: ContentDraftKind[] = [
  "Follow-up Message",
  "Professional Email",
  "Client Meeting Summary",
  "Proposal",
  "Requirement Summary",
  "Recommendations",
];

export function AssistantView() {
  const {
    visibleClients,
    assistantThreads,
    askAssistant,
    generateContent,
    approveAssistantDraft,
    pushToast,
  } = useClientMind();

  const [selectedClientId, setSelectedClientId] = useState(
    visibleClients[0]?.id ?? ""
  );
  const [studioMode, setStudioMode] = useState<"qa" | "content">("qa");
  const [showComparison, setShowComparison] = useState(true);
  const [query, setQuery] = useState("");
  const [draftKind, setDraftKind] = useState<ContentDraftKind>("Professional Email");
  const [draftNotes, setDraftNotes] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  async function handleCopyDraft(messageId: string, text: string) {
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard API unavailable");
      }
      await navigator.clipboard.writeText(text);
      setCopiedId(messageId);
      setTimeout(() => setCopiedId((prev) => (prev === messageId ? null : prev)), 2000);
      pushToast("Draft copied to clipboard", "emerald");
    } catch {
      pushToast("Clipboard access blocked in this browser — select and copy text manually", "amber");
    }
  }

  const activeClient =
    visibleClients.find((c) => c.id === selectedClientId) ?? visibleClients[0];

  if (!activeClient) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
        No clients available for AI Assistant queries.
      </div>
    );
  }

  const thread = assistantThreads[activeClient.id] ?? [];

  function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    askAssistant(activeClient.id, query.trim());
    setQuery("");
  }

  function handleGenerate(e: FormEvent) {
    e.preventDefault();
    generateContent(activeClient.id, draftKind, draftNotes);
    setDraftNotes("");
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              AI Client Assistant
            </h1>
            <Badge variant="indigo">Local memory simulation</Badge>
          </div>
          <p className="mt-1 text-sm text-slate-600">
            Ask historical questions with evidence citations or generate personalized client
            communications.
          </p>
        </div>

        <label className="flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3.5 py-2 text-xs font-semibold text-indigo-800">
          <input
            type="checkbox"
            checked={showComparison}
            onChange={(e) => setShowComparison(e.target.checked)}
            className="h-4 w-4 rounded border-indigo-300 text-indigo-600"
          />
          <GitCompare className="h-3.5 w-3.5" />
          Compare vs. Stateless LLM
        </label>
      </header>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left Client Selector */}
        <aside className="space-y-3 lg:col-span-4 xl:col-span-3">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Select Client Context
            </p>
            <div className="mt-3 space-y-2">
              {visibleClients.map((c) => {
                const selected = c.id === activeClient.id;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => {
                    if (c.id !== selectedClientId) {
                      setQuery("");
                      setDraftNotes("");
                      setSelectedClientId(c.id);
                    }
                  }}
                    className={`w-full rounded-xl border p-3 text-left transition-all ${
                      selected
                        ? "border-indigo-500 bg-gradient-to-r from-indigo-50 to-violet-50 shadow-xs"
                        : "border-slate-100 bg-slate-50/70 hover:bg-slate-100"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-semibold text-slate-900">{c.name}</span>
                      <span className="text-xs font-bold text-indigo-700">
                        {c.budgetDisplay}
                      </span>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">{c.companyName}</p>
                    <p className="mt-1.5 line-clamp-1 text-[11px] text-slate-600">
                      {c.currentPreferences[0] ?? "Active client"}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="rounded-2xl border border-teal-200 bg-gradient-to-br from-teal-50 to-emerald-50 p-4">
            <p className="flex items-center gap-1.5 text-xs font-bold text-teal-900">
              <Brain className="h-4 w-4 text-teal-600" />
              Active Memory Scope
            </p>
            <p className="mt-1 text-xs text-teal-800">
              Local answers use demo records for{" "}
              <code className="rounded bg-white/80 px-1 py-0.5 font-mono text-[10px]">
                client:{activeClient.id}
              </code>
            </p>
          </div>
        </aside>

        {/* Main Conversational Panel */}
        <section className="flex flex-col rounded-2xl border border-slate-200/80 bg-white shadow-xs lg:col-span-8 xl:col-span-9">
          {/* Mode Tabs */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-6 py-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                {activeClient.name} — {activeClient.companyName}
              </h2>
              <p className="text-xs text-slate-500">
                Budget: {activeClient.budgetDisplay} · {thread.length} messages in session
              </p>
            </div>

            <div role="tablist" aria-label="Assistant mode" className="flex rounded-xl bg-slate-100 p-1">
              <button
                type="button"
                role="tab"
                aria-selected={studioMode === "qa"}
                onClick={() => setStudioMode("qa")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
                  studioMode === "qa" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                Memory Q&amp;A
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={studioMode === "content"}
                onClick={() => setStudioMode("content")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
                  studioMode === "content"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600"
                }`}
              >
                <Wand2 className="h-3.5 w-3.5 text-violet-600" />
                Content Generator
              </button>
            </div>
          </div>

          {/* Chat Thread */}
          <div className="flex-1 space-y-5 overflow-y-auto p-6" style={{ maxHeight: 540 }}>
            {thread.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50/60 p-8 text-center">
                <Sparkles className="mx-auto h-7 w-7 text-indigo-500" />
                <p className="mt-2 text-sm font-semibold text-slate-800">
                  Start an evidence-backed conversation about {activeClient.name}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  Click any suggested historical question below or generate a personalized
                  proposal.
                </p>
              </div>
            ) : (
              thread.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex flex-col ${
                    msg.role === "user" ? "items-end" : "items-start"
                  }`}
                >
                  <div
                    className={`max-w-3xl rounded-2xl p-4 ${
                      msg.role === "user"
                        ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white shadow-sm"
                        : "w-full border border-slate-200 bg-slate-50/60 text-slate-800"
                    }`}
                  >
                    <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                      <span
                        className={`text-[10px] font-bold uppercase tracking-wider ${
                          msg.role === "user" ? "text-indigo-100" : "text-indigo-600"
                        }`}
                      >
                        {msg.role === "user"
                          ? "You"
                          : msg.mode === "draft"
                          ? `Personalized Draft · ${msg.draftTitle}`
                          : `ClientMind AI · Hindsight ${msg.mode.toUpperCase()}`}
                      </span>
                      <span
                        className={`text-[10px] ${
                          msg.role === "user" ? "text-indigo-200" : "text-slate-400"
                        }`}
                      >
                        {formatUtcTime(msg.timestamp)}
                      </span>
                    </div>

                    {msg.role === "user" ? (
                      <p className="whitespace-pre-wrap text-sm leading-relaxed">
                        {msg.content}
                      </p>
                    ) : (
                      <RichText text={msg.content} className="text-sm text-slate-800" />
                    )}

                    {/* Human Approval & Copy controls for drafts */}
                    {msg.mode === "draft" && msg.role === "assistant" ? (
                      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3">
                        {msg.approved ? (
                          <Badge variant="emerald">
                            <CheckCircle2 className="h-3 w-3" />
                            Human Approved for Send
                          </Badge>
                        ) : (
                          <button
                            type="button"
                            onClick={() => approveAssistantDraft(activeClient.id, msg.id)}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Approve Draft
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleCopyDraft(msg.id, msg.content)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          <Copy className="h-3.5 w-3.5" />
                          {copiedId === msg.id ? "Copied!" : "Copy"}
                        </button>
                      </div>
                    ) : null}

                    {/* Supporting demo memories */}
                    {msg.evidence.length > 0 ? (
                      <div className="mt-4 space-y-2 border-t border-slate-200/80 pt-3">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                          Supporting demo memories ({msg.evidence.length})
                        </p>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {msg.evidence.map((ev) => (
                            <div
                              key={ev.memoryId}
                              className="rounded-xl border border-slate-200 bg-white p-2.5 text-xs"
                            >
                              <div className="flex items-center justify-between gap-1">
                                <Badge variant={ev.status === "active" ? "teal" : "amber"}>
                                  {ev.category} · {ev.status}
                                </Badge>
                                <span className="text-[10px] text-slate-400">
                                  {formatUtcDate(ev.occurredAt)}
                                </span>
                              </div>
                              <p className="mt-1.5 text-slate-700">{ev.text}</p>
                              <p className="mt-1 font-mono text-[10px] text-slate-400">
                                {ev.sourceLabel}
                              </p>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}

                    {/* Generic Stateless LLM Comparison */}
                    {showComparison && msg.genericLlmComparison ? (
                      <div className="mt-3 rounded-xl border border-rose-200/80 bg-rose-50/60 p-3 text-xs text-rose-900">
                        <span className="font-semibold">Without Hindsight Memory:</span>{" "}
                        {msg.genericLlmComparison.replace(/^Generic LLM \(without Hindsight\):\s*/i, "")}
                      </div>
                    ) : null}
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Input / Content Controls */}
          <div className="border-t border-slate-100 bg-slate-50/70 p-5">
            {studioMode === "qa" ? (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-1.5">
                  {SUGGESTED_QUESTIONS.map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => askAssistant(activeClient.id, q)}
                      className="rounded-full border border-indigo-200 bg-white px-3 py-1 text-[11px] font-medium text-indigo-700 transition-colors hover:bg-indigo-50"
                    >
                      {q}
                    </button>
                  ))}
                </div>

                <form onSubmit={handleAsk} className="flex gap-2">
                  <input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder={`Ask Hindsight memory about ${activeClient.name}...`}
                    className="flex-1 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-5 py-2.5 text-xs font-semibold text-white shadow-sm hover:opacity-95"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Ask AI
                  </button>
                </form>
              </div>
            ) : (
              <form onSubmit={handleGenerate} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-3">
                  <select
                    value={draftKind}
                    onChange={(e) => setDraftKind(e.target.value as ContentDraftKind)}
                    className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs font-semibold"
                  >
                    {DRAFT_KINDS.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                  <input
                    value={draftNotes}
                    onChange={(e) => setDraftNotes(e.target.value)}
                    placeholder="Optional angle or note (e.g., focus on Friday demo)..."
                    className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-xs sm:col-span-2"
                  />
                </div>
                <div className="flex items-center justify-between gap-3">
                  <p className="text-[11px] text-slate-500">
                    Personalized using {activeClient.name}&apos;s active Hindsight preferences,
                    budget, and commitments.
                  </p>
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 px-5 py-2.5 text-xs font-semibold text-white shadow-sm"
                  >
                    <Wand2 className="h-3.5 w-3.5" />
                    Generate Personalized Draft
                  </button>
                </div>
              </form>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
