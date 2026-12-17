"use client";

import React, { FormEvent, useState } from "react";
import {
  CheckCircle2,
  Clock,
  MailCheck,
  Plus,
  ShieldCheck,
} from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Modal } from "@/components/ui/Modal";
import { formatUtcDateTime } from "@/lib/format";
import { CommitmentRecord, CommitmentStatus, CommitmentType } from "@/types/domain";

export function CommitmentsView() {
  const {
    visibleClients,
    visibleCommitments,
    team,
    activeRole,
    createCommitment,
    updateCommitmentStatus,
    approveCommitmentOutbound,
  } = useClientMind();

  const [statusFilter, setStatusFilter] = useState<"all" | CommitmentStatus>("all");
  const [createOpen, setCreateOpen] = useState(false);
  const [approvingCommitment, setApprovingCommitment] = useState<CommitmentRecord | null>(
    null
  );

  const [clientId, setClientId] = useState(visibleClients[0]?.id ?? "");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [type, setType] = useState<CommitmentType>("follow_up");
  const [dueDate, setDueDate] = useState("");
  const [requiresApproval, setRequiresApproval] = useState(true);
  const [draftPreview, setDraftPreview] = useState("");
  const [shareWithClient, setShareWithClient] = useState(false);

  const filtered = visibleCommitments.filter(
    (c) => statusFilter === "all" || c.status === statusFilter
  );

  const counts = {
    open: visibleCommitments.filter((c) => !["completed", "cancelled"].includes(c.status))
      .length,
    awaiting: visibleCommitments.filter((c) => c.status === "awaiting_approval").length,
    approved: visibleCommitments.filter((c) => c.status === "approved").length,
    completed: visibleCommitments.filter((c) => c.status === "completed").length,
  };

  function handleCreate(e: FormEvent) {
    e.preventDefault();
    const targetClient = clientId || visibleClients[0]?.id;
    if (!targetClient || !title.trim()) return;
    createCommitment({
      clientId: targetClient,
      title,
      description,
      type,
      dueDate: dueDate ? new Date(dueDate).toISOString() : new Date().toISOString(),
      requiresApproval,
      draftPreview: requiresApproval ? draftPreview || title : undefined,
      isSharedWithClient: shareWithClient,
    });
    setTitle("");
    setDescription("");
    setDraftPreview("");
    setCreateOpen(false);
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Commitments &amp; Approval Queue
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Track promises, deadlines, and follow-ups. Outbound communications require human
            approval before dispatch.
          </p>
        </div>

        {activeRole !== "client" ? (
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm"
          >
            <Plus className="h-4 w-4" />
            New Commitment
          </button>
        ) : null}
      </header>

      {/* Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase text-slate-500">Open Tasks</p>
          <p className="mt-2 text-2xl font-bold text-slate-900">{counts.open}</p>
        </div>
        <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase text-amber-800">Awaiting Approval</p>
          <p className="mt-2 text-2xl font-bold text-amber-900">{counts.awaiting}</p>
        </div>
        <div className="rounded-2xl border border-indigo-200 bg-indigo-50/40 p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase text-indigo-800">Approved Queue</p>
          <p className="mt-2 text-2xl font-bold text-indigo-900">{counts.approved}</p>
        </div>
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-5 shadow-xs">
          <p className="text-xs font-semibold uppercase text-emerald-800">Completed</p>
          <p className="mt-2 text-2xl font-bold text-emerald-900">{counts.completed}</p>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-2">
        {(
          [
            "all",
            "awaiting_approval",
            "pending",
            "in_progress",
            "approved",
            "completed",
          ] as const
        ).map((st) => (
          <button
            key={st}
            type="button"
            aria-pressed={statusFilter === st}
            onClick={() => setStatusFilter(st)}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold capitalize transition-colors ${
              statusFilter === st
                ? "bg-slate-900 text-white"
                : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"
            }`}
          >
            {st.replace("_", " ")}
          </button>
        ))}
      </div>

      {/* Commitments List */}
      <div className="space-y-4">
        {filtered.map((item) => {
          const client = visibleClients.find((c) => c.id === item.clientId);
          const owner = team.find((m) => m.id === item.assignedToId);

          return (
            <div
              key={item.id}
              className={`rounded-2xl border bg-white p-6 shadow-xs ${
                item.status === "awaiting_approval"
                  ? "border-amber-300"
                  : "border-slate-200/80"
              }`}
            >
              <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold text-indigo-700">
                      {client?.name} ({client?.companyName})
                    </span>
                    <Badge variant="indigo">{item.type.replace("_", " ")}</Badge>
                    <Badge
                      variant={
                        item.status === "awaiting_approval"
                          ? "amber"
                          : item.status === "completed" || item.status === "approved"
                          ? "emerald"
                          : "slate"
                      }
                    >
                      {item.status.replace("_", " ")}
                    </Badge>
                    {item.requiresApproval ? (
                      <Badge variant="violet">
                        <ShieldCheck className="h-3 w-3" />
                        Human Approval Gate
                      </Badge>
                    ) : null}
                  </div>

                  <h3 className="text-base font-semibold text-slate-900">{item.title}</h3>
                  <p className="text-sm text-slate-600">{item.description}</p>
                  <p className="flex items-center gap-3 pt-1 text-xs text-slate-500">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5" />
                      Due {formatUtcDateTime(item.dueDate)}
                    </span>
                    <span>Assigned to {owner?.name ?? "Staff"}</span>
                  </p>
                </div>

                {activeRole !== "client" ? (
                  <div className="flex flex-wrap items-center gap-2">
                    {item.status === "awaiting_approval" ? (
                      <button
                        type="button"
                        onClick={() => setApprovingCommitment(item)}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Approve &amp; Ready to Send
                      </button>
                    ) : null}
                    <select
                      value={item.status}
                      onChange={(e) =>
                        updateCommitmentStatus(item.id, e.target.value as CommitmentStatus)
                      }
                      className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold"
                    >
                      <option value="pending">Pending</option>
                      <option value="in_progress">In Progress</option>
                      <option value="awaiting_approval">Awaiting Approval</option>
                      <option value="approved">Approved</option>
                      <option value="completed">Completed</option>
                      <option value="cancelled">Cancelled</option>
                    </select>
                  </div>
                ) : null}
              </div>

              {activeRole !== "client" && item.draftPreview ? (
                <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                      <MailCheck className="h-3.5 w-3.5 text-indigo-600" />
                      Outbound {item.outboundChannel ?? "email"} preview
                    </span>
                    {item.approvedByName ? (
                      <span className="text-[11px] font-medium text-emerald-700">
                        Approved locally by {item.approvedByName} (demo — not transmitted)
                      </span>
                    ) : (
                      <span className="text-[11px] font-medium text-amber-700">
                        Held until human review
                      </span>
                    )}
                  </div>
                  <pre className="mt-2 whitespace-pre-wrap font-sans text-xs text-slate-700">
                    {item.draftPreview}
                  </pre>
                </div>
              ) : null}
            </div>
          );
        })}
      </div>

      {/* Create Commitment Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Add Client Commitment"
        subtitle="Track promises, follow-ups, and external communication approvals."
      >
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs font-semibold text-slate-700">
              Client
              <select
                value={clientId || visibleClients[0]?.id || ""}
                onChange={(e) => setClientId(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {visibleClients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-xs font-semibold text-slate-700">
              Type
              <select
                value={type}
                onChange={(e) => setType(e.target.value as CommitmentType)}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="follow_up">Follow-up</option>
                <option value="promise">Promise</option>
                <option value="deadline">Deadline</option>
                <option value="approval">Approval Gate</option>
              </select>
            </label>
          </div>
          <label className="block text-xs font-semibold text-slate-700">
            Commitment Title *
            <input
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Send revised proposal within ₹25,000 budget"
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700">
            Details
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 p-3 text-sm"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700">
            Due Date
            <input
              type="datetime-local"
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <div className="flex flex-wrap gap-4 text-xs text-slate-700">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={requiresApproval}
                onChange={(e) => setRequiresApproval(e.target.checked)}
              />
              Requires human approval before sending
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={shareWithClient}
                onChange={(e) => setShareWithClient(e.target.checked)}
              />
              Share in Client Portal
            </label>
          </div>
          {requiresApproval ? (
            <label className="block text-xs font-semibold text-slate-700">
              Outbound Message Draft
              <textarea
                rows={3}
                value={draftPreview}
                onChange={(e) => setDraftPreview(e.target.value)}
                placeholder="Draft message to review before sending..."
                className="mt-1 w-full rounded-xl border border-slate-300 p-3 text-xs"
              />
            </label>
          ) : null}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Create Commitment
            </button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(approvingCommitment)}
        onClose={() => setApprovingCommitment(null)}
        onConfirm={() => {
          if (approvingCommitment) approveCommitmentOutbound(approvingCommitment.id);
        }}
        title="Approve Outbound Draft?"
        description="Confirm this outbound communication after reviewing the preview below. In this local preview, approving updates status without transmitting external messages."
        previewText={approvingCommitment?.draftPreview || approvingCommitment?.title}
        confirmLabel="Approve Draft"
        tone="primary"
      />
    </div>
  );
}
