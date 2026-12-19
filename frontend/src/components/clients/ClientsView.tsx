"use client";

import Link from "next/link";
import React, { FormEvent, useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  Building2,
  LayoutGrid,
  List,
  Mail,
  Phone,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import {
  createClientApi,
  filterLiveClients,
  listClientsApi,
} from "@/lib/api/workspace";
import { formatUtcDate } from "@/lib/format";
import { Badge } from "@/components/ui/Badge";
import { Modal } from "@/components/ui/Modal";
import type { ClientResponse } from "@/types/api";
import type { ClientStatus } from "@/types/domain";

export function ClientsView() {
  const auth = useAuthSession();

  if (auth.isDemoMode) {
    return <DemoClientsView />;
  }

  return <LiveClientsView />;
}

function LiveClientsView() {
  const auth = useAuthSession();
  const { pushToast } = useClientMind();

  const [clients, setClients] = useState<ClientResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [createOpen, setCreateOpen] = useState(false);

  const [name, setName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [industry, setIndustry] = useState("");
  const [notes, setNotes] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const role = auth.activeWorkspace?.role ?? "employee";
  const businessId = auth.activeWorkspace?.business_id ?? "";
  const isDelegatedAdminNoClients = Boolean(
    auth.activeWorkspace &&
      auth.activeWorkspace.access_kind === "admin" &&
      !auth.activeWorkspace.is_founder &&
      role !== "owner" &&
      !auth.activeWorkspace.capabilities?.includes("clients")
  );

  useEffect(() => {
    if (
      role !== "client" &&
      !isDelegatedAdminNoClients &&
      typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("new") === "1"
    ) {
      const url = new URL(window.location.href);
      url.searchParams.delete("new");
      window.history.replaceState(null, "", url.pathname + url.search + url.hash);
      setCreateOpen(true);
    }
  }, [role, isDelegatedAdminNoClients]);

  const loadClients = useCallback(async () => {
    if (!businessId || isDelegatedAdminNoClients) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const rows = await listClientsApi();
      setClients(rows);
    } catch (err) {
      setClients([]);
      setError(err instanceof Error ? err.message : "Failed to load clients.");
    } finally {
      setLoading(false);
    }
  }, [businessId, isDelegatedAdminNoClients]);

  useEffect(() => {
    void loadClients();
  }, [loadClients]);

  if (isDelegatedAdminNoClients) {
    return (
      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
        <p className="font-semibold">Client Directory Restricted</p>
        <p className="mt-1 text-xs text-amber-800">
          Your delegated admin capabilities do not include the{" "}
          <code className="rounded bg-amber-100 px-1 py-0.5 font-mono">clients</code> capability.
        </p>
      </div>
    );
  }

  const filtered = filterLiveClients(clients, search, statusFilter);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    setCreateError(null);
    try {
      const created = await createClientApi({
        name,
        companyName,
        email,
        phone,
        industry,
        notes,
      });
      setClients((prev) => [created, ...prev]);
      pushToast(`Created client ${created.name}`, "emerald");
      setName("");
      setCompanyName("");
      setEmail("");
      setPhone("");
      setIndustry("");
      setNotes("");
      setCreateOpen(false);
    } catch (err) {
      setCreateError(
        err instanceof Error ? err.message : "Unable to create client."
      );
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Clients</h1>
          <p className="mt-1 text-sm text-slate-600">
            {role === "employee"
              ? "Showing only clients explicitly assigned to your account."
              : "Manage active and inactive client workspaces scoped to your business."}
          </p>
        </div>

        {role !== "client" ? (
          <button
            type="button"
            onClick={() => {
              setCreateError(null);
              setCreateOpen(true);
            }}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-transform hover:-translate-y-0.5"
          >
            <Plus className="h-4 w-4" />
            Add Client
          </button>
        ) : null}
      </header>

      {/* Filter Toolbar (active/inactive only — archived clients are excluded by /api/v1/clients) */}
      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search clients by name, company, email, or industry..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50/70 py-2 pr-3 pl-9 text-sm text-slate-800 focus:border-indigo-500 focus:bg-white focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(["all", "active", "inactive"] as const).map((status) => (
            <button
              key={status}
              type="button"
              aria-pressed={statusFilter === status}
              onClick={() => setStatusFilter(status)}
              className={`rounded-xl px-3 py-1.5 text-xs font-semibold capitalize transition-colors ${
                statusFilter === status
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {status}
            </button>
          ))}

          <div className="ml-1 flex rounded-xl border border-slate-200 p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("grid")}
              aria-label="Grid view"
              aria-pressed={viewMode === "grid"}
              className={`rounded-lg p-1.5 ${
                viewMode === "grid" ? "bg-indigo-600 text-white" : "text-slate-500"
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("table")}
              aria-label="Table view"
              aria-pressed={viewMode === "table"}
              className={`rounded-lg p-1.5 ${
                viewMode === "table" ? "bg-indigo-600 text-white" : "text-slate-500"
              }`}
            >
              <List className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {loading ? (
        <div role="status" className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((idx) => (
            <div key={idx} className="h-48 animate-pulse rounded-2xl bg-white shadow-xs" />
          ))}
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-xs"
        >
          <AlertCircle className="mx-auto h-7 w-7 text-rose-600" />
          <p className="mt-2 text-sm font-semibold text-slate-900">Unable to load clients</p>
          <p className="mt-1 text-xs text-slate-600">{error}</p>
          <button
            type="button"
            onClick={() => void loadClients()}
            className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <p className="text-sm font-semibold text-slate-800">
            {clients.length === 0 ? "No clients in your workspace yet" : "No clients match this filter"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {clients.length === 0
              ? "Select Add Client to create your first client profile."
              : "Try clearing your search or status filter."}
          </p>
        </div>
      ) : viewMode === "grid" ? (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((client) => (
            <div
              key={client.id}
              className="group flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs transition-all hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md"
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-bold text-white shadow-xs">
                      {client.name
                        .split(" ")
                        .map((p) => p[0])
                        .join("")
                        .slice(0, 2)
                        .toUpperCase()}
                    </div>
                    <div className="min-w-0">
                      <Link
                        href={`/clients/${client.id}`}
                        className="block truncate text-base font-semibold text-slate-900 group-hover:text-indigo-600"
                      >
                        {client.name}
                      </Link>
                      <p className="flex items-center gap-1 truncate text-xs text-slate-500">
                        <Building2 className="h-3 w-3 shrink-0" />
                        {client.company_name || "Independent"} ·{" "}
                        {client.industry || "General"}
                      </p>
                    </div>
                  </div>
                  <Badge variant={client.status === "active" ? "emerald" : "amber"}>
                    {client.status}
                  </Badge>
                </div>

                <div className="mt-4 space-y-1.5 rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
                  <p className="flex items-center gap-1.5 truncate">
                    <Mail className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    {client.email || "No email provided"}
                  </p>
                  <p className="flex items-center gap-1.5 truncate">
                    <Phone className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    {client.phone || "No phone provided"}
                  </p>
                </div>

                {client.notes ? (
                  <p className="mt-3 line-clamp-2 text-xs text-slate-600">
                    {client.notes}
                  </p>
                ) : null}
              </div>

              <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3.5 text-xs">
                <span className="text-[11px] text-slate-500">
                  {client.portal_user_id ? "Portal linked" : "No portal link"} · Created{" "}
                  {formatUtcDate(client.created_at)}
                </span>
                <Link
                  href={`/clients/${client.id}`}
                  className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  Profile
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-slate-200/80 bg-white shadow-xs">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-5 py-3.5">Client</th>
                <th className="px-5 py-3.5">Industry</th>
                <th className="px-5 py-3.5">Contact</th>
                <th className="px-5 py-3.5">Status</th>
                <th className="px-5 py-3.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/70">
                  <td className="px-5 py-4">
                    <Link
                      href={`/clients/${c.id}`}
                      className="font-semibold text-slate-900 hover:text-indigo-600"
                    >
                      {c.name}
                    </Link>
                    <p className="text-xs text-slate-500">
                      {c.company_name || "Independent"}
                    </p>
                  </td>
                  <td className="px-5 py-4 text-xs text-slate-700">
                    {c.industry || "—"}
                  </td>
                  <td className="px-5 py-4 text-xs text-slate-600">
                    {c.email || c.phone || "—"}
                  </td>
                  <td className="px-5 py-4">
                    <Badge variant={c.status === "active" ? "emerald" : "amber"}>
                      {c.status}
                    </Badge>
                  </td>
                  <td className="px-5 py-4 text-right">
                    <Link
                      href={`/clients/${c.id}`}
                      className="text-xs font-semibold text-indigo-600 hover:underline"
                    >
                      Open Profile
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Create Client Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Add New Client"
        subtitle="Create a client workspace inside your active business."
      >
        <form onSubmit={(e) => void handleCreate(e)} className="space-y-4">
          {createError ? (
            <p
              role="alert"
              className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
            >
              {createError}
            </p>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="client-name" className="block text-xs font-semibold text-slate-700">
                Client Name *
              </label>
              <input
                required
                maxLength={150}
                id="client-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Rohan Verma"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="client-companyName" className="block text-xs font-semibold text-slate-700">
                Company Name
              </label>
              <input
                maxLength={150}
                id="client-companyName"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                placeholder="Verma Labs"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="client-email" className="block text-xs font-semibold text-slate-700">Email</label>
              <input
                type="email"
                id="client-email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="rohan@vermalabs.io"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="client-phone" className="block text-xs font-semibold text-slate-700">Phone</label>
              <input
                maxLength={40}
                id="client-phone"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+91 98111 22334"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="client-industry" className="block text-xs font-semibold text-slate-700">Industry</label>
              <input
                maxLength={100}
                id="client-industry"
                value={industry}
                onChange={(e) => setIndustry(e.target.value)}
                placeholder="SaaS / FinTech"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>
          <div>
            <label htmlFor="client-notes" className="block text-xs font-semibold text-slate-700">
              Internal Team Notes
            </label>
            <textarea
              rows={3}
              maxLength={4000}
              id="client-notes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Context visible only to authorized staff..."
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create Client"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function DemoClientsView() {
  const {
    visibleClients,
    activeRole,
    team,
    visibleInteractions,
    visibleCommitments,
    createClient,
    restoreClient,
  } = useClientMind();

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | ClientStatus>("all");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => {
    if (
      activeRole !== "client" &&
      typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("new") === "1"
    ) {
      setCreateOpen(true);
    }
  }, [activeRole]);

  const [name, setName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [industry, setIndustry] = useState("");
  const [budgetDisplay, setBudgetDisplay] = useState("");
  const [internalNotes, setInternalNotes] = useState("");

  const filtered = visibleClients.filter((c) => {
    const matchesStatus = statusFilter === "all" || c.status === statusFilter;
    const hay = `${c.name} ${c.companyName} ${c.email} ${c.industry} ${c.tags.join(" ")}`.toLowerCase();
    return matchesStatus && hay.includes(search.toLowerCase());
  });

  function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    createClient({
      name,
      companyName,
      email,
      phone,
      industry,
      budgetDisplay,
      internalNotes,
    });
    setName("");
    setCompanyName("");
    setEmail("");
    setPhone("");
    setIndustry("");
    setBudgetDisplay("");
    setInternalNotes("");
    setCreateOpen(false);
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Clients</h1>
          <p className="mt-1 text-sm text-slate-600">
            {activeRole === "employee"
              ? "Showing only clients explicitly assigned to your account."
              : "Manage client profiles, historical preferences, budgets, and team assignments."}
          </p>
        </div>

        {activeRole !== "client" ? (
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-transform hover:-translate-y-0.5"
          >
            <Plus className="h-4 w-4" />
            Add Client
          </button>
        ) : null}
      </header>

      <div className="flex flex-col gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search clients by name, company, industry, or tag..."
            className="w-full rounded-xl border border-slate-200 bg-slate-50/70 py-2 pr-3 pl-9 text-sm text-slate-800 focus:border-indigo-500 focus:bg-white focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(["all", "active", "inactive", "archived"] as const).map((status) => (
            <button
              key={status}
              type="button"
              aria-pressed={statusFilter === status}
              onClick={() => setStatusFilter(status)}
              className={`rounded-xl px-3 py-1.5 text-xs font-semibold capitalize transition-colors ${
                statusFilter === status
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {status}
            </button>
          ))}

          <div className="ml-1 flex rounded-xl border border-slate-200 p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("grid")}
              aria-label="Grid view"
              className={`rounded-lg p-1.5 ${
                viewMode === "grid" ? "bg-indigo-600 text-white" : "text-slate-500"
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("table")}
              aria-label="Table view"
              className={`rounded-lg p-1.5 ${
                viewMode === "table" ? "bg-indigo-600 text-white" : "text-slate-500"
              }`}
            >
              <List className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <p className="text-sm font-semibold text-slate-800">No clients match this filter</p>
          <p className="mt-1 text-xs text-slate-500">
            Try clearing your search query or create a new client workspace.
          </p>
        </div>
      ) : viewMode === "grid" ? (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((client) => {
            const intCount = visibleInteractions.filter((i) => i.clientId === client.id).length;
            const openTasks = visibleCommitments.filter(
              (c) => c.clientId === client.id && c.status !== "completed"
            ).length;
            const assignees = team.filter((m) => client.assignedEmployeeIds.includes(m.id));

            return (
              <div
                key={client.id}
                className="group flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs transition-all hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-md"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-bold text-white shadow-xs">
                        {client.name
                          .split(" ")
                          .map((p) => p[0])
                          .join("")
                          .slice(0, 2)}
                      </div>
                      <div>
                        <Link
                          href={`/clients/${client.id}`}
                          className="text-base font-semibold text-slate-900 group-hover:text-indigo-600"
                        >
                          {client.name}
                        </Link>
                        <p className="flex items-center gap-1 text-xs text-slate-500">
                          <Building2 className="h-3 w-3" />
                          {client.companyName} · {client.industry}
                        </p>
                      </div>
                    </div>
                    <Badge
                      variant={
                        client.status === "active"
                          ? "emerald"
                          : client.status === "inactive"
                          ? "amber"
                          : "slate"
                      }
                    >
                      {client.status}
                    </Badge>
                  </div>

                  <div className="mt-4 grid grid-cols-2 gap-2.5 rounded-xl bg-slate-50 p-3">
                    <div>
                      <p className="text-[10px] font-semibold uppercase text-slate-400">
                        Known Budget
                      </p>
                      <p className="mt-0.5 text-sm font-bold text-slate-900">
                        {client.budgetDisplay}
                      </p>
                    </div>
                    <div>
                      <p className="text-[10px] font-semibold uppercase text-slate-400">
                        Health Score
                      </p>
                      <p className="mt-0.5 text-sm font-bold text-emerald-600">
                        {client.healthScore}%
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
                    <p className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-indigo-700">
                      <Sparkles className="h-3 w-3" />
                      Active Preference
                    </p>
                    <p className="mt-1 line-clamp-2 text-xs text-slate-700">
                      {client.currentPreferences[0] ?? "No preference recorded yet."}
                    </p>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {client.tags.map((tag) => (
                      <Badge key={tag} variant="slate">
                        #{tag}
                      </Badge>
                    ))}
                  </div>
                </div>

                <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-3.5 text-xs">
                  <div className="flex items-center gap-2 text-slate-500">
                    <UserCheck className="h-3.5 w-3.5 text-teal-600" />
                    <span className="truncate max-w-[130px]">
                      {assignees.map((a) => a.name.split(" ")[0]).join(", ") || "Unassigned"}
                    </span>
                    <span>· {intCount} logs · {openTasks} tasks</span>
                  </div>

                  <div className="flex items-center gap-2">
                    {client.status === "archived" && activeRole === "owner" ? (
                      <button
                        type="button"
                        onClick={() => restoreClient(client.id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-100"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Restore
                      </button>
                    ) : null}
                    <Link
                      href={`/clients/${client.id}`}
                      className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:text-indigo-700"
                    >
                      Profile
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-slate-200/80 bg-white shadow-xs">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-5 py-3.5">Client</th>
                <th className="px-5 py-3.5">Budget</th>
                <th className="px-5 py-3.5">Current Preference</th>
                <th className="px-5 py-3.5">Health</th>
                <th className="px-5 py-3.5">Status</th>
                <th className="px-5 py-3.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/70">
                  <td className="px-5 py-4">
                    <Link
                      href={`/clients/${c.id}`}
                      className="font-semibold text-slate-900 hover:text-indigo-600"
                    >
                      {c.name}
                    </Link>
                    <p className="text-xs text-slate-500">{c.companyName}</p>
                  </td>
                  <td className="px-5 py-4 font-semibold text-slate-800">
                    {c.budgetDisplay}
                  </td>
                  <td className="max-w-xs px-5 py-4 text-xs text-slate-600">
                    {c.currentPreferences[0] ?? "—"}
                  </td>
                  <td className="px-5 py-4 font-semibold text-emerald-600">
                    {c.healthScore}%
                  </td>
                  <td className="px-5 py-4">
                    <Badge variant={c.status === "active" ? "emerald" : "amber"}>
                      {c.status}
                    </Badge>
                  </td>
                  <td className="px-5 py-4 text-right">
                    <Link
                      href={`/clients/${c.id}`}
                      className="text-xs font-semibold text-indigo-600 hover:underline"
                    >
                      Open Profile
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Add New Client"
        subtitle="Create a client workspace and isolate its Hindsight memory tags."
      >
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Client Name *
              </label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Rohan Verma"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Company Name
              </label>
              <input
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                placeholder="Verma Labs"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="rohan@vermalabs.io"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Phone</label>
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+91 98111 22334"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Industry</label>
              <input
                value={industry}
                onChange={(e) => setIndustry(e.target.value)}
                placeholder="SaaS / FinTech"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Estimated Budget
              </label>
              <input
                value={budgetDisplay}
                onChange={(e) => setBudgetDisplay(e.target.value)}
                placeholder="₹50,000"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Internal Team Notes
            </label>
            <textarea
              rows={3}
              value={internalNotes}
              onChange={(e) => setInternalNotes(e.target.value)}
              placeholder="Context visible only to authorized staff..."
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              Create Client
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
