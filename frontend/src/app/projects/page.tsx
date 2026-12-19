"use client";

import React, { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  FolderKanban,
  Globe,
  Plus,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { ApiError } from "@/lib/api/client";
import {
  createProjectApi,
  decideProjectApi,
  listProjectsApi,
} from "@/lib/api/projects";
import { listClientsApi } from "@/lib/api/workspace";
import type { ClientResponse, ProjectResponse } from "@/types/api";
import { Badge } from "@/components/ui/Badge";

export default function ProjectsPage() {
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const isAdmin = Boolean(
    ws?.is_founder ||
      ws?.role === "owner" ||
      (ws?.access_kind === "admin" && ws?.capabilities?.includes("projects"))
  );
  const restricted = ws?.access_kind === "admin" && !isAdmin;
  const canPublish = isAdmin && (ws?.role === "owner" || ws?.capabilities?.includes("publish"));
  const canCreate = isAdmin || (ws?.role === "employee" && ws.access_kind !== "admin");
  const canListClients = canCreate && (ws?.role === "owner" || ws?.is_founder ||
    ws?.access_kind !== "admin" || Boolean(ws.capabilities?.includes("clients")));

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [clients, setClients] = useState<ClientResponse[]>([]);
  const [filter, setFilter] = useState<"all" | "active" | "proposed">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  const [title, setTitle] = useState("");
  const [clientId, setClientId] = useState("");
  const [description, setDescription] = useState("");
  const [publish, setPublish] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!ws || auth.isDemoMode || restricted) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const pList = await listProjectsApi();
      setProjects(pList);
      if (canListClients) {
        try {
          const cList = await listClientsApi();
          setClients(cList);
          setClientId(current => cList.some(c => c.id === current) ? current : cList[0]?.id ?? "");
        } catch {
          setClients([]);
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  }, [ws, auth.isDemoMode, canListClients, restricted]);

  useEffect(() => {
    void load();
  }, [load]);

  if (restricted) return <p role="status">Project access requires the projects capability.</p>;

  if (auth.isDemoMode) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
        Exit demo mode to manage live FastAPI projects, milestones, and mandatory task reviews.
      </div>
    );
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!clientId || !title.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await createProjectApi({
        client_id: clientId,
        title: title.trim(),
        description: description.trim() || null,
        publish_to_client: canPublish ? publish : false,
      });
      setTitle("");
      setDescription("");
      setPublish(false);
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create project");
    } finally {
      setBusy(false);
    }
  }

  async function handleDecision(projectId: string, decision: "approve" | "reject") {
    setError(null);
    try {
      await decideProjectApi(
        projectId,
        decision,
        decision === "reject" ? "Scope declined by Company Admin" : "Approved"
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update project proposal");
    }
  }

  const filtered = projects.filter((p) => {
    if (filter === "active") return p.state === "active";
    if (filter === "proposed") return p.state === "proposed";
    return true;
  });

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Projects &amp; Delivery
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Track client deliverables, leaf-task progress, milestones, and mandatory review gates.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          {canCreate && (!canListClients || clients.length > 0) ? (
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Plus className="h-3.5 w-3.5" />
              {isAdmin ? "New Project" : "Propose Project"}
            </button>
          ) : null}
        </div>
      </header>

      {error ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      ) : null}

      {showCreate ? (
        <form
          onSubmit={handleCreate}
          className="space-y-3 rounded-2xl border border-indigo-200 bg-white p-6 shadow-xs"
        >
          <h2 className="text-base font-semibold text-slate-900">
            {isAdmin ? "Create Active Project" : "Propose Project for Admin Approval"}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">{canListClients ? "Client" : "Client ID"}</label>
              {canListClients ? <select aria-label="Client"
                value={clientId}
                onChange={(e) => setClientId(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              >
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select> : <input
                aria-label="Client ID"
                required
                pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                placeholder="Enter the client ID supplied by your owner"
                value={clientId}
                onChange={e => setClientId(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />}
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Title</label>
              <input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Q1 Brand & Web Launch"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <textarea
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Scope and objectives..."
            className="w-full rounded-xl border border-slate-200 p-3 text-sm"
          />
          {canPublish ? (
            <label className="flex items-center gap-2 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={publish}
                onChange={(e) => setPublish(e.target.checked)}
              />
              Publish immediately to Client Portal
            </label>
          ) : null}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? "Saving..." : isAdmin ? "Create Project" : "Submit Proposal"}
            </button>
          </div>
        </form>
      ) : null}

      <div className="flex gap-2">
        {(["all", "active", "proposed"] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setFilter(tab)}
            className={`rounded-xl px-3 py-1.5 text-xs font-semibold capitalize ${
              filter === tab
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-600"
            }`}
          >
            {tab}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          <FolderKanban className="mx-auto mb-2 h-8 w-8 text-slate-300" />
          No projects visible for your current view.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filtered.map((p) => (
            <div
              key={p.id}
              className="flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <Link
                    href={`/projects/${p.id}`}
                    className="text-base font-bold text-slate-900 hover:text-indigo-600"
                  >
                    {p.title}
                  </Link>
                  <Badge
                    variant={
                      p.state === "active"
                        ? "emerald"
                        : p.state === "proposed"
                        ? "amber"
                        : p.state === "rejected"
                        ? "rose"
                        : "slate"
                    }
                  >
                    {p.state}
                  </Badge>
                </div>
                <p className="mt-1 text-xs font-medium text-slate-500">
                  Client: {p.client_name ?? p.client_id}
                </p>
                {p.description ? (
                  <p className="mt-2 line-clamp-2 text-xs text-slate-600">{p.description}</p>
                ) : null}
              </div>

              <div className="mt-4 space-y-3 border-t border-slate-100 pt-3">
                <div>
                  <div className="flex justify-between text-[11px] font-medium text-slate-600">
                    <span>
                      Leaf Progress ({p.leaf_tasks_completed}/{p.leaf_tasks_total})
                    </span>
                    <span>{p.progress_percent}%</span>
                  </div>
                  <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-indigo-600 transition-all"
                      style={{ width: `${p.progress_percent}%` }}
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2">
                  {p.published_at ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-sky-700">
                      <Globe className="h-3 w-3" /> Published
                    </span>
                  ) : (
                    <span className="text-[11px] text-slate-400">Internal only</span>
                  )}

                  {p.state === "proposed" && isAdmin ? (
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => void handleDecision(p.id, "approve")}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                      >
                        <CheckCircle2 className="h-3 w-3" /> Accept
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDecision(p.id, "reject")}
                        className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                      >
                        <XCircle className="h-3 w-3" /> Reject
                      </button>
                    </div>
                  ) : (
                    <Link
                      href={`/projects/${p.id}`}
                      className="text-xs font-semibold text-indigo-600 hover:underline"
                    >
                      Open Workspace &rarr;
                    </Link>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
