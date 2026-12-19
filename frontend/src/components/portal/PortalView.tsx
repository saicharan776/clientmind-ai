"use client";

import React, { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Globe, Lock, RefreshCw, Send, Sparkles } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { ApiError } from "@/lib/api/client";
import { fetchPortalOverview, submitPortalFeedback } from "@/lib/api/portal";
import type { ClientPortalOverviewResponse } from "@/types/api";
import { Badge } from "@/components/ui/Badge";
import { formatUtcDate } from "@/lib/format";
import { LiveAiPanel } from "@/components/assistant/LiveAiPanel";

export function PortalView() {
  const auth = useAuthSession();
  if (auth.isDemoMode) {
    return <DemoPortalView />;
  }
  return <LivePortalView />;
}

function DemoPortalView() {
  const {
    visibleClients: clients,
    visibleInteractions: interactions,
    visibleCommitments: commitments,
    visibleDocuments: documents,
    activeRole,
    activeUser,
    team,
    switchActiveUser,
    logInteraction,
  } = useClientMind();

  const portalClient =
    clients.find((c) => c.id === activeUser.clientId || c.portalUserId === activeUser.id) ??
    clients.find((c) => Boolean(c.portalUserId)) ??
    clients[0];

  const [feedbackTitle, setFeedbackTitle] = useState("");
  const [feedbackContent, setFeedbackContent] = useState("");
  const [feedbackType, setFeedbackType] = useState<"feedback" | "requirement">("feedback");

  if (!portalClient) return <p>No client is assigned to this profile.</p>;

  const sharedInteractions = interactions.filter(
    (i) => i.clientId === portalClient.id && i.isSharedWithClient
  );
  const sharedCommitments = commitments.filter(
    (c) => c.clientId === portalClient.id && c.isSharedWithClient
  );
  const sharedDocs = documents.filter(
    (d) => d.clientId === portalClient.id && d.isSharedWithClient
  );

  const clientPersona = team.find(
    (m) => m.role === "client" && m.status === "active" && m.clientId === portalClient.id
  );

  function handlePortalSubmit(e: FormEvent) {
    e.preventDefault();
    if (!feedbackContent.trim() || !portalClient) return;
    logInteraction({
      clientId: portalClient.id,
      channel: "portal",
      category: feedbackType,
      title: feedbackTitle.trim() || `Client Portal ${feedbackType}`,
      content: feedbackContent,
      isSharedWithClient: true,
    });
    setFeedbackTitle("");
    setFeedbackContent("");
  }

  return (
    <div className="animate-fade-in space-y-6">
      <section className="rounded-2xl bg-gradient-to-r from-sky-900 via-indigo-900 to-slate-900 p-6 text-white shadow-lg sm:p-8">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-sky-400/20 px-3 py-1 text-xs font-semibold text-sky-200 ring-1 ring-sky-300/30">
                <Globe className="h-3.5 w-3.5" />
                Authorized Client Portal
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1 text-[11px] text-slate-200">
                <Lock className="h-3 w-3" />
                Shared records only
              </span>
            </div>
            <h1 className="mt-2 text-2xl font-bold">{portalClient.companyName} Workspace</h1>
            <p className="mt-1 text-sm text-sky-100/85">
              Welcome, {portalClient.name}. Review approved milestones, shared documents, and
              submit new requirements directly to your account team.
            </p>
          </div>

          {activeRole !== "client" && clientPersona ? (
            <button
              type="button"
              onClick={() => switchActiveUser(clientPersona.id)}
              className="rounded-xl bg-white px-4 py-2 text-xs font-semibold text-slate-900 shadow-sm hover:bg-sky-50"
            >
              Preview as {clientPersona.name} (Client Role)
            </button>
          ) : null}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handlePortalSubmit}
          className="h-fit space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">
              Submit Requirement or Feedback
            </h2>
            <Badge variant="sky">Portal</Badge>
          </div>

          <select
            value={feedbackType}
            onChange={(e) => setFeedbackType(e.target.value as "feedback" | "requirement")}
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold"
          >
            <option value="feedback">Feedback on Deliverables</option>
            <option value="requirement">New Project Requirement</option>
          </select>

          <input
            value={feedbackTitle}
            onChange={(e) => setFeedbackTitle(e.target.value)}
            placeholder="Subject (e.g., Add export PDF option)"
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
          />

          <textarea
            rows={4}
            required
            value={feedbackContent}
            onChange={(e) => setFeedbackContent(e.target.value)}
            placeholder="Share your feedback or updated requirement..."
            className="w-full rounded-xl border border-slate-200 p-3 text-sm"
          />

          <button
            type="submit"
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-sky-600 py-2.5 text-xs font-semibold text-white hover:bg-sky-700"
          >
            <Send className="h-3.5 w-3.5" />
            Send to Account Team
          </button>
        </form>

        <div className="space-y-6 lg:col-span-2">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              Shared Milestones &amp; Commitments ({sharedCommitments.length})
            </h2>
            <div className="mt-4 space-y-3">
              {sharedCommitments.length === 0 ? (
                <p className="text-xs text-slate-500">No shared milestones yet.</p>
              ) : (
                sharedCommitments.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-slate-900">{c.title}</p>
                      <Badge variant="emerald">{c.status.replace("_", " ")}</Badge>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{c.description}</p>
                    <p className="mt-1.5 text-[11px] text-slate-400">
                      Target Date: {formatUtcDate(c.dueDate)}
                    </p>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Shared Updates &amp; Approved Documents
            </h2>
            <div className="mt-4 space-y-3">
              {sharedInteractions.map((i) => (
                <div key={i.id} className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-slate-900">{i.title}</span>
                    <Badge variant="sky">{i.channel}</Badge>
                  </div>
                  <p className="mt-1.5 text-xs text-slate-700">{i.content}</p>
                </div>
              ))}
              {sharedDocs.map((d) => (
                <div key={d.id} className="rounded-xl border border-teal-100 bg-teal-50/50 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-slate-900">{d.fileName}</span>
                    <Badge variant="teal">Shared Document</Badge>
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{d.extractedText}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <LiveAiPanel
        title="Client Portal AI Project Assistant"
        subtitle="Ask questions strictly grounded in your published milestones, approved documents, and client channel messages."
      />
    </div>
  );
}

function LivePortalView() {
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const [data, setData] = useState<ClientPortalOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [category, setCategory] = useState<"feedback" | "requirement">("feedback");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    if (!ws || ws.role !== "client") {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      setData(await fetchPortalOverview());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load client portal");
    } finally {
      setLoading(false);
    }
  }, [ws]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!ws) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-sm font-medium text-slate-700">
          Your account is not currently linked to an active company portal.
        </p>
        <Link
          href="/connections"
          className="mt-3 inline-flex rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          Request Company Connection
        </Link>
      </div>
    );
  }

  if (ws.role !== "client") {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6">
        <h1 className="text-lg font-bold text-slate-900">Client Portal View</h1>
        <p className="mt-1 text-xs text-slate-600">
          You are signed in as staff ({ws.role}) inside <strong>{ws.business_name}</strong>.
          Client Portal views are isolated exclusively for linked Client accounts. Share updates
          from a client&apos;s workspace profile when publishing to clients.
        </p>
        <Link
          href="/clients"
          className="mt-3 inline-flex rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          Go to Client Directory
        </Link>
      </div>
    );
  }

  async function handleFeedback(e: FormEvent) {
    e.preventDefault();
    if (!content.trim() || !title.trim()) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await submitPortalFeedback({ category, title: title.trim(), content: content.trim() });
      setTitle("");
      setContent("");
      setNotice("Your message has been delivered to your account team.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit feedback");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="animate-fade-in space-y-6">
      <section className="rounded-2xl bg-gradient-to-r from-sky-900 via-indigo-900 to-slate-900 p-6 text-white shadow-lg sm:p-8">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-sky-400/20 px-3 py-1 text-xs font-semibold text-sky-200 ring-1 ring-sky-300/30">
                <Globe className="h-3.5 w-3.5" />
                Authorized Client Portal
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1 text-[11px] text-slate-200">
                <Lock className="h-3 w-3" />
                Published records only
              </span>
            </div>
            <h1 className="mt-2 text-2xl font-bold">
              {data?.client.company_name || data?.business_name || ws.business_name}
            </h1>
            <p className="mt-1 text-sm text-sky-100/85">
              Welcome, {data?.client.name ?? auth.user?.full_name}. Track shared projects,
              approved documents, and milestones from {ws.business_name}.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-white/15 px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/25"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </section>

      {error ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleFeedback}
          className="h-fit space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">
              Submit Requirement or Feedback
            </h2>
            <Badge variant="sky">Portal</Badge>
          </div>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as "feedback" | "requirement")}
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold"
          >
            <option value="feedback">Feedback on Deliverables</option>
            <option value="requirement">New Project Requirement</option>
          </select>
          <input
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Subject"
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
          />
          <textarea
            rows={4}
            required
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="Share your feedback or updated requirement..."
            className="w-full rounded-xl border border-slate-200 p-3 text-sm"
          />
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-sky-600 py-2.5 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {submitting ? "Sending..." : "Send to Account Team"}
          </button>
        </form>

        <div className="space-y-6 lg:col-span-2">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              Shared Deliverables &amp; Commitments ({data?.shared_commitments.length ?? 0})
            </h2>
            <div className="mt-4 space-y-3">
              {!data || data.shared_commitments.length === 0 ? (
                <p className="text-xs text-slate-500">No shared deliverables published yet.</p>
              ) : (
                data.shared_commitments.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-slate-900">{c.title}</p>
                      <Badge variant="emerald">{c.status.replace("_", " ")}</Badge>
                    </div>
                    {c.due_date ? (
                      <p className="mt-1.5 text-[11px] text-slate-400">
                        Target Date: {formatUtcDate(c.due_date)}
                      </p>
                    ) : null}
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              Shared Updates &amp; Approved Documents
            </h2>
            <div className="mt-4 space-y-3">
              {(!data ||
                (data.shared_interactions.length === 0 && data.shared_documents.length === 0)) ? (
                <p className="text-xs text-slate-500">No shared updates or documents yet.</p>
              ) : (
                <>
                  {data.shared_interactions.map((i) => (
                    <div key={i.id} className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-semibold text-slate-900">
                          {i.title || "Update"}
                        </span>
                        <Badge variant="sky">{i.channel}</Badge>
                      </div>
                      <p className="mt-1.5 text-xs text-slate-700">{i.content}</p>
                    </div>
                  ))}
                  {data.shared_documents.map((d) => (
                    <div
                      key={d.id}
                      className="rounded-xl border border-teal-100 bg-teal-50/50 p-4"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-semibold text-slate-900">{d.file_name}</span>
                        <Badge variant="teal">Verified Document</Badge>
                      </div>
                      {d.extracted_text ? (
                        <p className="mt-1 text-xs text-slate-600">{d.extracted_text}</p>
                      ) : null}
                    </div>
                  ))}
                </>
              )}
            </div>
          </div>
        </div>
      </div>

      <LiveAiPanel
        title="Client Portal AI Project Assistant"
        subtitle="Ask questions strictly grounded in your published milestones, approved documents, and client channel messages."
      />
    </div>
  );
}
