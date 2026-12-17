"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { FormEvent, useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  Brain,
  Building2,
  CheckCircle2,
  Edit3,
  FileText,
  GitCompare,
  Mail,
  MessageSquareText,
  Phone,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Modal } from "@/components/ui/Modal";
import { RichText } from "@/components/ui/RichText";
import { ApiError } from "@/lib/api/client";
import { archiveClientApi, getClientApi, updateClientApi } from "@/lib/api/workspace";
import { formatUtcDateTime } from "@/lib/format";
import type { ClientResponse } from "@/types/api";
import type { CommitmentRecord, InteractionChannel, MemoryCategory } from "@/types/domain";

type ProfileTab =
  | "timeline"
  | "preferences"
  | "requirements"
  | "commitments"
  | "documents"
  | "assistant";

export function ClientProfileView({ clientId }: { clientId: string }) {
  const auth = useAuthSession();
  if (auth.isDemoMode) {
    return <DemoClientProfileView clientId={clientId} />;
  }
  return <LiveClientProfileView clientId={clientId} />;
}

function DemoClientProfileView({ clientId }: { clientId: string }) {
  const {
    visibleClients,
    visibleInteractions,
    visibleMemories,
    visibleCommitments,
    visibleDocuments,
    assistantThreads,
    activeRole,
    team,
    updateClient,
    archiveClient,
    restoreClient,
    logInteraction,
    askAssistant,
    toggleClientAssignment,
    updateCommitmentStatus,
    approveCommitmentOutbound,
  } = useClientMind();

  const client = visibleClients.find((c) => c.id === clientId);
  const [tab, setTab] = useState<ProfileTab>("timeline");
  const [editOpen, setEditOpen] = useState(false);
  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false);
  const [approvingCommitment, setApprovingCommitment] = useState<CommitmentRecord | null>(
    null
  );
  const [noteContent, setNoteContent] = useState("");
  const [noteChannel, setNoteChannel] = useState<InteractionChannel>("meeting");
  const [noteCategory, setNoteCategory] = useState<MemoryCategory>("preference");
  const [aiQuery, setAiQuery] = useState("");

  if (!client) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-8 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-rose-600" />
        <h1 className="mt-3 text-lg font-semibold text-rose-950">
          Client Access Restricted or Not Found
        </h1>
        <p className="mt-1 text-sm text-rose-800">
          Your current role ({activeRole}) does not have permission to view this client, or the
          record does not exist.
        </p>
        <Link
          href="/clients"
          className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Clients
        </Link>
      </div>
    );
  }

  const clientInteractions = visibleInteractions.filter((i) => i.clientId === client.id);
  const clientMemories = visibleMemories.filter((m) => m.clientId === client.id);
  const clientCommitments = visibleCommitments.filter((c) => c.clientId === client.id);
  const clientDocs = visibleDocuments.filter((d) => d.clientId === client.id);
  const messages = assistantThreads[client.id] ?? [];
  const employees = team.filter((m) => m.role === "employee");

  function handleQuickLog(e: FormEvent) {
    e.preventDefault();
    if (!noteContent.trim() || !client) return;
    logInteraction({
      clientId: client.id,
      channel: noteChannel,
      category: noteCategory,
      title: `${noteCategory} update via ${noteChannel}`,
      content: noteContent,
      isSharedWithClient: false,
    });
    setNoteContent("");
  }

  function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!aiQuery.trim() || !client) return;
    askAssistant(client.id, aiQuery.trim());
    setAiQuery("");
  }

  return (
    <div className="animate-fade-in space-y-6">
      <div className="flex items-center justify-between">
        <Link
          href="/clients"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-indigo-600"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          All Clients
        </Link>
        {activeRole === "owner" ? (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setEditOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Edit3 className="h-3.5 w-3.5" />
              Edit Profile
            </button>
            {client.status !== "archived" ? (
              <button
                type="button"
                onClick={() => setArchiveConfirmOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
              >
                <Archive className="h-3.5 w-3.5" />
                Archive
              </button>
            ) : (
              <button
                type="button"
                onClick={() => restoreClient(client.id)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Restore Active
              </button>
            )}
          </div>
        ) : null}
      </div>

      {/* Header Card */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div className="flex items-start gap-4">
            <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-lg font-bold text-white shadow-md">
              {client.name
                .split(" ")
                .map((p) => p[0])
                .join("")
                .slice(0, 2)}
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-bold text-slate-900">{client.name}</h1>
                <Badge variant={client.status === "active" ? "emerald" : "amber"}>
                  {client.status}
                </Badge>
                <Badge variant="indigo">{client.industry}</Badge>
              </div>
              <p className="mt-1 text-sm font-medium text-slate-600">{client.companyName}</p>
              <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-slate-500">
                <span className="flex items-center gap-1">
                  <Mail className="h-3.5 w-3.5" />
                  {client.email}
                </span>
                <span className="flex items-center gap-1">
                  <Phone className="h-3.5 w-3.5" />
                  {client.phone}
                </span>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3 rounded-2xl bg-slate-50 p-4 text-center sm:min-w-[320px]">
            <div>
              <p className="text-[10px] font-semibold uppercase text-slate-400">Budget</p>
              <p className="mt-1 text-base font-bold text-slate-900">{client.budgetDisplay}</p>
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase text-slate-400">Memories</p>
              <p className="mt-1 text-base font-bold text-indigo-600">
                {clientMemories.length}
              </p>
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase text-slate-400">Health</p>
              <p className="mt-1 text-base font-bold text-emerald-600">
                {client.healthScore}%
              </p>
            </div>
          </div>
        </div>

        {/* Owner Employee Assignment Strip */}
        {activeRole === "owner" ? (
          <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4 text-xs">
            <span className="font-semibold text-slate-600">Assigned Employees:</span>
            {employees.map((emp) => {
              const assigned = client.assignedEmployeeIds.includes(emp.id);
              return (
                <button
                  key={emp.id}
                  type="button"
                  onClick={() => toggleClientAssignment(client.id, emp.id)}
                  className={`rounded-full px-3 py-1 font-medium transition-colors ${
                    assigned
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {assigned ? "✓ " : "+ "}
                  {emp.name}
                </button>
              );
            })}
          </div>
        ) : null}
      </section>

      {/* Tabs */}
      <div role="tablist" aria-label="Client profile sections" className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        {(
          [
            { id: "timeline", label: "Interaction Timeline", icon: MessageSquareText },
            { id: "preferences", label: "Preferences & Evolution", icon: GitCompare },
            { id: "requirements", label: "Requirements & Decisions", icon: Brain },
            { id: "commitments", label: "Commitments", icon: CheckCircle2 },
            { id: "documents", label: "Documents", icon: FileText },
            { id: "assistant", label: "Ask AI About Client", icon: Sparkles },
          ] as const
        ).map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition-all ${
                active
                  ? "bg-slate-900 text-white shadow-xs"
                  : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {item.label}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {tab === "timeline" ? (
        <div className="grid gap-6 lg:grid-cols-3">
          <form
            onSubmit={handleQuickLog}
            className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs space-y-3 lg:col-span-1 h-fit"
          >
            <h2 className="text-sm font-semibold text-slate-900">
              Retain New Interaction
            </h2>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={noteChannel}
                onChange={(e) => setNoteChannel(e.target.value as InteractionChannel)}
                className="rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
              >
                <option value="meeting">Meeting</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="email">Email</option>
                <option value="call">Call</option>
                <option value="feedback">Feedback</option>
                <option value="requirement">Requirement</option>
              </select>
              <select
                value={noteCategory}
                onChange={(e) => setNoteCategory(e.target.value as MemoryCategory)}
                className="rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
              >
                <option value="preference">Preference</option>
                <option value="budget">Budget</option>
                <option value="requirement">Requirement</option>
                <option value="decision">Decision</option>
                <option value="complaint">Complaint</option>
                <option value="feedback">Feedback</option>
              </select>
            </div>
            <textarea
              rows={4}
              required
              value={noteContent}
              onChange={(e) => setNoteContent(e.target.value)}
              placeholder="Record what the client said (saved locally)..."
              className="w-full rounded-xl border border-slate-200 p-3 text-xs focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              className="w-full rounded-xl bg-indigo-600 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              Save &amp; Retain Memory
            </button>
          </form>

          <div className="space-y-4 lg:col-span-2">
            {clientInteractions.map((item) => (
              <div
                key={item.id}
                className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant="indigo">{item.channel}</Badge>
                    <Badge variant="violet">{item.category}</Badge>
                    <span className="text-sm font-semibold text-slate-900">
                      {item.title}
                    </span>
                  </div>
                  <Badge variant="emerald">Saved locally</Badge>
                </div>
                <p className="mt-3 text-sm leading-relaxed text-slate-700">
                  {item.content}
                </p>
                <div className="mt-3 flex flex-wrap items-center justify-between text-[11px] text-slate-400">
                  <span>
                    Logged by {item.createdByName} · {formatUtcDateTime(item.occurredAt)}
                  </span>
                  <span className="font-mono">op: {item.hindsightOperationId}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {tab === "preferences" ? (
        <div className="grid gap-6 md:grid-cols-2">
          <div className="rounded-2xl border border-emerald-200 bg-white p-6 shadow-xs">
            <Badge variant="emerald">Current Active Preferences</Badge>
            <h2 className="mt-2 text-base font-semibold text-slate-900">
              Latest Client Direction
            </h2>
            <ul className="mt-4 space-y-2.5">
              {client.currentPreferences.map((pref, i) => (
                <li
                  key={i}
                  className="rounded-xl border border-emerald-100 bg-emerald-50/50 p-3 text-sm text-slate-800"
                >
                  {pref}
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-2xl border border-amber-200 bg-white p-6 shadow-xs">
            <Badge variant="amber">Preserved Historical Context</Badge>
            <h2 className="mt-2 text-base font-semibold text-slate-900">
              Superseded Preferences (Never Overwritten)
            </h2>
            {client.historicalPreferences.length === 0 ? (
              <p className="mt-4 text-xs text-slate-500">
                No superseded preferences recorded yet.
              </p>
            ) : (
              <ul className="mt-4 space-y-2.5">
                {client.historicalPreferences.map((pref, i) => (
                  <li
                    key={i}
                    className="rounded-xl border border-amber-100 bg-amber-50/50 p-3 text-sm text-slate-700"
                  >
                    {pref}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : null}

      {tab === "requirements" ? (
        <div className="grid gap-6 md:grid-cols-2">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">Key Requirements</h2>
            <ul className="mt-4 space-y-2.5">
              {client.keyRequirements.map((req, i) => (
                <li
                  key={i}
                  className="flex items-start gap-2 rounded-xl bg-slate-50 p-3 text-sm text-slate-800"
                >
                  <span className="mt-0.5 h-2 w-2 shrink-0 rounded-full bg-indigo-500" />
                  {req}
                </li>
              ))}
            </ul>
          </div>
          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">Historical Decisions</h2>
            <ul className="mt-4 space-y-2.5">
              {client.recentDecisions.map((dec, i) => (
                <li
                  key={i}
                  className="flex items-start gap-2 rounded-xl bg-slate-50 p-3 text-sm text-slate-800"
                >
                  <span className="mt-0.5 h-2 w-2 shrink-0 rounded-full bg-teal-500" />
                  {dec}
                </li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}

      {tab === "commitments" ? (
        <div className="space-y-3">
          {clientCommitments.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
              No commitments recorded for this client yet.
            </p>
          ) : (
            clientCommitments.map((c) => (
              <div
                key={c.id}
                className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs sm:flex-row sm:items-center"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <Badge variant="indigo">{c.type}</Badge>
                    <Badge
                      variant={
                        c.status === "completed" || c.status === "approved"
                          ? "emerald"
                          : c.status === "awaiting_approval"
                          ? "amber"
                          : "slate"
                      }
                    >
                      {c.status.replace("_", " ")}
                    </Badge>
                  </div>
                  <p className="mt-2 text-sm font-semibold text-slate-900">{c.title}</p>
                  <p className="mt-0.5 text-xs text-slate-500">{c.description}</p>
                </div>
                <div className="flex items-center gap-2">
                  {c.status === "awaiting_approval" ? (
                    <button
                      type="button"
                      onClick={() => setApprovingCommitment(c)}
                      className="rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white"
                    >
                      Approve
                    </button>
                  ) : null}
                  <select
                    value={c.status}
                    onChange={(e) =>
                      updateCommitmentStatus(c.id, e.target.value as typeof c.status)
                    }
                    className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium"
                  >
                    <option value="pending">Pending</option>
                    <option value="in_progress">In Progress</option>
                    <option value="awaiting_approval">Awaiting Approval</option>
                    <option value="approved">Approved</option>
                    <option value="completed">Completed</option>
                  </select>
                </div>
              </div>
            ))
          )}
        </div>
      ) : null}

      {tab === "documents" ? (
        <div className="space-y-3">
          {clientDocs.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
              No documents uploaded for {client.name}.{" "}
              <Link href="/documents" className="font-semibold text-indigo-600 underline">
                Upload in Documents
              </Link>
            </div>
          ) : (
            clientDocs.map((doc) => (
              <div
                key={doc.id}
                className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{doc.fileName}</p>
                    <p className="text-xs text-slate-500">
                      {doc.fileType.toUpperCase()} · {doc.fileSizeLabel} · Uploaded by{" "}
                      {doc.uploadedByName}
                    </p>
                  </div>
                  <Badge variant={doc.extractionStatus === "verified" ? "emerald" : "amber"}>
                    {doc.extractionStatus}
                  </Badge>
                </div>
                <pre className="mt-3 whitespace-pre-wrap rounded-xl bg-slate-50 p-3 text-xs text-slate-700">
                  {doc.extractedText}
                </pre>
              </div>
            ))
          )}
        </div>
      ) : null}

      {tab === "assistant" ? (
        <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Ask AI About {client.name}
              </h2>
              <p className="text-xs text-slate-500">
                Uses local demo memories and profile details for {client.companyName}.
              </p>
            </div>
            <Link
              href={`/assistant?client=${client.id}`}
              className="text-xs font-semibold text-indigo-600 hover:underline"
            >
              Open Full Assistant →
            </Link>
          </div>

          <div className="max-h-96 space-y-3 overflow-y-auto rounded-xl bg-slate-50 p-4">
            {messages.length === 0 ? (
              <p className="text-xs text-slate-500">
                Ask about budget, preferences, complaints, or next meeting prep.
              </p>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-xl p-3.5 text-sm ${
                    m.role === "user"
                      ? "ml-auto max-w-lg bg-indigo-600 text-white"
                      : "border border-slate-200 bg-white text-slate-800"
                  }`}
                >
                  {m.role === "user" ? (
                    <p className="whitespace-pre-wrap">{m.content}</p>
                  ) : (
                    <RichText text={m.content} />
                  )}
                  {m.evidence.length > 0 ? (
                    <div className="mt-2.5 border-t border-slate-100 pt-2 text-[11px] text-slate-500">
                      Sources: {m.evidence.map((e) => e.sourceLabel).join(" · ")}
                    </div>
                  ) : null}
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleAsk} className="flex gap-2">
            <input
              value={aiQuery}
              onChange={(e) => setAiQuery(e.target.value)}
              placeholder={`Ask about ${client.name}'s budget, preferences, or commitments...`}
              className="flex-1 rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Send className="h-3.5 w-3.5" />
              Ask
            </button>
          </form>
        </div>
      ) : null}

      {/* Edit Modal */}
      <Modal
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title={`Edit ${client.name}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const fd = new FormData(e.currentTarget);
            updateClient(client.id, {
              name: String(fd.get("name") || client.name),
              companyName: String(fd.get("companyName") || client.companyName),
              budgetDisplay: String(fd.get("budgetDisplay") || client.budgetDisplay),
              status: String(fd.get("status") || client.status) as typeof client.status,
              internalNotes: String(fd.get("internalNotes") || client.internalNotes),
            });
            setEditOpen(false);
          }}
          className="space-y-4"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs font-semibold text-slate-700">
              Name
              <input
                name="name"
                defaultValue={client.name}
                required
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <label className="text-xs font-semibold text-slate-700">
              Company
              <input
                name="companyName"
                defaultValue={client.companyName}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <label className="text-xs font-semibold text-slate-700">
              Budget
              <input
                name="budgetDisplay"
                defaultValue={client.budgetDisplay}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <label className="text-xs font-semibold text-slate-700">
              Status
              <select
                name="status"
                defaultValue={client.status}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
                <option value="archived">Archived</option>
              </select>
            </label>
          </div>
          <label className="block text-xs font-semibold text-slate-700">
            Internal Notes
            <textarea
              name="internalNotes"
              rows={3}
              defaultValue={client.internalNotes}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditOpen(false)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Save Changes
            </button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={archiveConfirmOpen}
        onClose={() => setArchiveConfirmOpen(false)}
        onConfirm={() => archiveClient(client.id)}
        title={`Archive ${client.name}?`}
        description="Archived clients remain recoverable under your retention policy and are hidden from active filters."
        confirmLabel="Archive Client"
        tone="warning"
      />

      <ConfirmDialog
        open={Boolean(approvingCommitment)}
        onClose={() => setApprovingCommitment(null)}
        onConfirm={() => {
          if (approvingCommitment) approveCommitmentOutbound(approvingCommitment.id);
        }}
        title="Approve Local Outbound Draft?"
        description="Review the draft below. Approving updates status locally without sending external mail."
        previewText={approvingCommitment?.draftPreview || approvingCommitment?.title}
        confirmLabel="Approve Draft"
        tone="primary"
      />
    </div>
  );
}

function LiveClientProfileView({ clientId }: { clientId: string }) {
  const router = useRouter();
  const auth = useAuthSession();
  const { pushToast } = useClientMind();

  const [client, setClient] = useState<ClientResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);

  const [editOpen, setEditOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false);
  const [archiving, setArchiving] = useState(false);

  const role = auth.activeWorkspace?.role;
  const businessId = auth.activeWorkspace?.business_id;
  const canEdit = role === "owner" || role === "employee";
  const canArchive = role === "owner";

  const loadClient = useCallback(async () => {
    if (!businessId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    setErrorStatus(null);
    try {
      const record = await getClientApi(clientId);
      setClient(record);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorStatus(err.status);
        setErrorMessage(err.message);
      } else {
        setErrorMessage(err instanceof Error ? err.message : "Failed to load client profile.");
      }
      setClient(null);
    } finally {
      setLoading(false);
    }
  }, [businessId, clientId]);

  useEffect(() => {
    if (auth.status === "authenticated" && businessId) {
      void loadClient();
    } else if (auth.status !== "loading") {
      setLoading(false);
    }
  }, [auth.status, businessId, loadClient]);

  async function handleSaveEdit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!client || saving) return;

    const form = new FormData(e.currentTarget);
    const statusRaw = String(form.get("status") || "active");
    const safeStatus: "active" | "inactive" = statusRaw === "inactive" ? "inactive" : "active";

    setSaving(true);
    setSaveError(null);
    try {
      const updated = await updateClientApi(client.id, {
        name: String(form.get("name") || ""),
        companyName: String(form.get("companyName") || ""),
        email: String(form.get("email") || ""),
        phone: String(form.get("phone") || ""),
        industry: String(form.get("industry") || ""),
        status: safeStatus,
        notes: String(form.get("notes") || ""),
      });
      setClient(updated);
      setEditOpen(false);
      pushToast("Client updated", "emerald");
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Failed to update client.";
      setSaveError(message);
    } finally {
      setSaving(false);
    }
  }

  async function handleConfirmArchive() {
    if (!client || archiving) return;
    setArchiving(true);
    try {
      await archiveClientApi(client.id);
      setArchiveConfirmOpen(false);
      pushToast("Client archived", "amber");
      router.push("/clients");
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Failed to archive client.";
      setArchiveConfirmOpen(false);
      pushToast(message, "rose");
    } finally {
      setArchiving(false);
    }
  }

  if (loading || auth.status === "loading") {
    return (
      <div
        role="status"
        aria-live="polite"
        className="space-y-4 rounded-2xl border border-slate-200 bg-white p-8 shadow-sm"
      >
        <div className="h-4 w-32 animate-pulse rounded bg-slate-200" />
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />
        <div className="h-24 w-full animate-pulse rounded-xl bg-slate-100" />
        <p className="text-xs font-medium text-slate-500">Loading client profile...</p>
      </div>
    );
  }

  if (errorMessage) {
    const isAccessOrNotFound = errorStatus === 403 || errorStatus === 404;
    return (
      <div
        role="alert"
        className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-sm"
      >
        <ShieldAlert className="mx-auto h-10 w-10 text-rose-500" />
        <h2 className="mt-3 text-lg font-bold text-slate-900">
          {errorStatus === 403
            ? "Access Restricted"
            : errorStatus === 404
              ? "Client Not Found"
              : "Unable to Load Client Profile"}
        </h2>
        <p className="mx-auto mt-1 max-w-md text-sm text-slate-600">{errorMessage}</p>
        <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
          <Link
            href="/clients"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Clients
          </Link>
          {!isAccessOrNotFound ? (
            <button
              type="button"
              onClick={() => void loadClient()}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
          ) : null}
        </div>
      </div>
    );
  }

  if (!client) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center">
        <ShieldAlert className="mx-auto h-10 w-10 text-slate-400" />
        <h2 className="mt-3 text-lg font-bold text-slate-900">No Workspace Selected</h2>
        <p className="mt-1 text-sm text-slate-500">
          Select an active business workspace to view this client profile.
        </p>
        <Link
          href="/clients"
          className="mt-4 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Clients
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <Link
              href="/clients"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-indigo-700"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back to Clients
            </Link>
            <div className="mt-2 flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold text-slate-900">{client.name}</h1>
              <Badge variant={client.status === "active" ? "emerald" : "amber"}>
                {client.status}
              </Badge>
              {client.industry ? <Badge variant="indigo">{client.industry}</Badge> : null}
            </div>
            <p className="mt-1 text-sm text-slate-500">
              {client.company_name || "No company specified"}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-slate-600">
              {client.email ? (
                <span className="inline-flex items-center gap-1.5">
                  <Mail className="h-3.5 w-3.5 text-slate-400" /> {client.email}
                </span>
              ) : null}
              {client.phone ? (
                <span className="inline-flex items-center gap-1.5">
                  <Phone className="h-3.5 w-3.5 text-slate-400" /> {client.phone}
                </span>
              ) : null}
              {client.company_name ? (
                <span className="inline-flex items-center gap-1.5">
                  <Building2 className="h-3.5 w-3.5 text-slate-400" /> {client.company_name}
                </span>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadClient()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            {canEdit && client.status !== "archived" ? (
              <button
                type="button"
                onClick={() => {
                  setSaveError(null);
                  setEditOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Edit3 className="h-3.5 w-3.5" /> Edit Client
              </button>
            ) : null}
            {canArchive && client.status !== "archived" ? (
              <button
                type="button"
                disabled={archiving}
                onClick={() => setArchiveConfirmOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-800 hover:bg-amber-100 disabled:opacity-60"
              >
                <Archive className="h-3.5 w-3.5" /> Archive Client
              </button>
            ) : null}
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">Profile Details</h2>
          <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Email</dt>
              <dd className="mt-1 font-medium text-slate-900">{client.email || "Not set"}</dd>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Phone</dt>
              <dd className="mt-1 font-medium text-slate-900">{client.phone || "Not set"}</dd>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Company</dt>
              <dd className="mt-1 font-medium text-slate-900">
                {client.company_name || "Not set"}
              </dd>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Industry</dt>
              <dd className="mt-1 font-medium text-slate-900">{client.industry || "Not set"}</dd>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Portal Access</dt>
              <dd className="mt-1 font-medium text-slate-900">
                {client.portal_user_id ? "Linked portal user" : "Not linked"}
              </dd>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Updated</dt>
              <dd className="mt-1 font-medium text-slate-900">
                {formatUtcDateTime(client.updated_at)}
              </dd>
            </div>
          </dl>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-slate-900">Internal Notes</h2>
            {role === "client" ? <Badge variant="slate">Staff Only</Badge> : null}
          </div>
          {role === "client" ? (
            <p className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
              Internal team notes are hidden for client portal accounts.
            </p>
          ) : (
            <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700 whitespace-pre-wrap">
              {client.notes?.trim() ? client.notes : "No internal notes recorded for this client yet."}
            </div>
          )}
          <p className="mt-3 text-[11px] text-slate-400">
            Created {formatUtcDateTime(client.created_at)}
          </p>
        </div>
      </div>

      {canEdit ? (
        <Modal
          open={editOpen}
          onClose={() => {
            if (!saving) setEditOpen(false);
          }}
          title="Edit Client"
          subtitle="Only backend-supported client profile fields are sent to FastAPI."
        >
          <form
            key={`${client.id}-${client.updated_at}-${String(editOpen)}`}
            onSubmit={handleSaveEdit}
            className="space-y-4"
          >
            {saveError ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <span>{saveError}</span>
              </div>
            ) : null}

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs font-semibold text-slate-700">
                Name
                <input
                  name="name"
                  defaultValue={client.name}
                  required
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="text-xs font-semibold text-slate-700">
                Company
                <input
                  name="companyName"
                  defaultValue={client.company_name ?? ""}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="text-xs font-semibold text-slate-700">
                Email
                <input
                  name="email"
                  type="email"
                  defaultValue={client.email ?? ""}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="text-xs font-semibold text-slate-700">
                Phone
                <input
                  name="phone"
                  defaultValue={client.phone ?? ""}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="text-xs font-semibold text-slate-700">
                Industry
                <input
                  name="industry"
                  defaultValue={client.industry ?? ""}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <label className="text-xs font-semibold text-slate-700">
                Status
                <select
                  name="status"
                  defaultValue={client.status === "inactive" ? "inactive" : "active"}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </label>
            </div>

            <label className="block text-xs font-semibold text-slate-700">
              Internal Notes
              <textarea
                name="notes"
                rows={3}
                defaultValue={client.notes ?? ""}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </label>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => setEditOpen(false)}
                className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 disabled:opacity-60"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-60"
              >
                {saving ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </form>
        </Modal>
      ) : null}

      {canArchive ? (
        <ConfirmDialog
          open={archiveConfirmOpen}
          onClose={() => {
            if (!archiving) setArchiveConfirmOpen(false);
          }}
          onConfirm={() => void handleConfirmArchive()}
          title={`Archive ${client.name}?`}
          description="Archiving hides this client from active workspace views while preserving historical audit records."
          confirmLabel={archiving ? "Archiving..." : "Archive Client"}
          tone="warning"
        />
      ) : null}
    </div>
  );
}
