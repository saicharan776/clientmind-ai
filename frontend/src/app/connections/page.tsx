"use client";

import React, { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Building2, RefreshCw, Send, XCircle } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { ApiError } from "@/lib/api/client";
import {
  listMyConnectionRequests,
  submitConnectionRequest,
  withdrawConnectionRequest,
} from "@/lib/api/team";
import type { ConnectionRequestResponse, EmployeeSpecialty } from "@/types/api";
import { Badge } from "@/components/ui/Badge";

export default function ConnectionsPage() {
  const auth = useAuthSession();
  const [slug, setSlug] = useState("");
  const [kind, setKind] = useState<"employee" | "client">("employee");
  const [specialty, setSpecialty] = useState<EmployeeSpecialty>("general");
  const [message, setMessage] = useState("");
  const [items, setItems] = useState<ConnectionRequestResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (auth.status !== "authenticated" || auth.isDemoMode) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      setItems(await listMyConnectionRequests());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load connection requests");
    } finally {
      setLoading(false);
    }
  }, [auth.status, auth.isDemoMode]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!slug.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await submitConnectionRequest({
        company_slug: slug.trim(),
        kind,
        specialty: kind === "employee" ? specialty : null,
        message: message.trim() || null,
      });
      setNotice("Connection request submitted. A Company Admin will review your request.");
      setSlug("");
      setMessage("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit connection request");
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6 py-4">
      <header className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Connect to a Company
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Join an active company on ClientMind AI as an Employee or Client Portal member using
            its company slug.
          </p>
        </div>
        <Link
          href="/"
          className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          Back to Workspace
        </Link>
      </header>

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

      <div className="grid gap-6 md:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <Building2 className="h-4 w-4 text-indigo-600" />
            New Connection Request
          </h2>
          <form onSubmit={handleSubmit} className="mt-4 space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">
                Company Slug
              </label>
              <input
                required
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="e.g. acme-studio-a1b2c3"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">
                Request Role
              </label>
              <select
                value={kind}
                onChange={(e) => setKind(e.target.value as "employee" | "client")}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              >
                <option value="employee">Employee (join staff team)</option>
                <option value="client">Client (portal access to shared projects)</option>
              </select>
            </div>

            {kind === "employee" ? (
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">
                  Requested Specialty
                </label>
                <select
                  value={specialty}
                  onChange={(e) => setSpecialty(e.target.value as EmployeeSpecialty)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                >
                  <option value="general">General</option>
                  <option value="project_manager">Project Manager</option>
                  <option value="developer">Developer</option>
                  <option value="designer">Designer</option>
                  <option value="support">Support</option>
                </select>
              </div>
            ) : null}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">
                Note to Company Admin (optional)
              </label>
              <textarea
                rows={3}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                placeholder="Introduce yourself or mention the client engagement..."
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>

            <button
              type="submit"
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Send className="h-3.5 w-3.5" />
              Submit Request
            </button>
          </form>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Your Submitted Requests</h2>
            <button
              type="button"
              onClick={() => void load()}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-600"
            >
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
          {items.length === 0 ? (
            <p className="mt-4 text-xs text-slate-500">
              No connection requests submitted yet.
            </p>
          ) : (
            <div className="mt-4 space-y-3">
              {items.map((item) => (
                <div
                  key={item.id}
                  className="rounded-xl border border-slate-200 p-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">
                      {item.business_name ?? item.business_id}
                    </span>
                    <Badge
                      variant={
                        item.state === "approved"
                          ? "emerald"
                          : item.state === "rejected"
                          ? "rose"
                          : "indigo"
                      }
                    >
                      {item.state}
                    </Badge>
                  </div>
                  <p className="mt-1 text-slate-500">
                    Role: {item.kind}
                    {item.requested_job ? ` (${item.requested_job})` : ""}
                  </p>
                  {item.reason ? (
                    <p className="mt-1 text-slate-600">Note: {item.reason}</p>
                  ) : null}
                  {item.state === "pending" ? (
                    <button
                      type="button"
                      onClick={async () => {
                        await withdrawConnectionRequest(item.id);
                        await load();
                      }}
                      className="mt-2 inline-flex items-center gap-1 font-semibold text-rose-600 hover:underline"
                    >
                      <XCircle className="h-3 w-3" /> Withdraw
                    </button>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
