"use client";

import React, { FormEvent, useState } from "react";
import { CheckCircle2, Globe, Lock, Send, Sparkles } from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { formatUtcDate } from "@/lib/format";

export function PortalView() {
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

  const clientPersona = team.find((m) => m.role === "client" && m.status === "active" && m.clientId === portalClient.id);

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
      {/* Portal Header */}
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
            <h1 className="mt-2 text-2xl font-bold">
              {portalClient.companyName} Workspace
            </h1>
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
        {/* Submit Requirement or Feedback */}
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

        {/* Shared Milestones & Updates */}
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
    </div>
  );
}
