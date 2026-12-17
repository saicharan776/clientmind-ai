"use client";

import React, { FormEvent, useState } from "react";
import { Shield, UserPlus, Users } from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";

export function TeamView() {
  const {
    team,
    visibleClients: clients,
    activeRole,
    inviteMember,
    toggleMemberStatus,
    toggleClientAssignment,
  } = useClientMind();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"employee" | "client">("employee");
  const [title, setTitle] = useState("");
  const [clientId, setClientId] = useState(clients[0]?.id ?? "");
  const [lastToken, setLastToken] = useState<string | null>(null);

  const employees = team.filter((m) => m.role === "employee");

  function handleInvite(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    const token = inviteMember({
      name,
      email,
      role,
      title,
      clientId: role === "client" ? clientId : undefined,
    });
    setLastToken(token);
    setName("");
    setEmail("");
    setTitle("");
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Team &amp; Role-Based Access Control
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Owners access all clients; Employees access only assigned clients; Clients access
            only shared portal records.
          </p>
        </div>
        <Badge variant="indigo">
          <Shield className="h-3 w-3" />
          Current Role: {activeRole.toUpperCase()}
        </Badge>
      </header>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Invite Card */}
        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <UserPlus className="h-4 w-4 text-indigo-600" />
            Invite Member
          </h2>
          {activeRole !== "owner" ? (
            <p className="mt-3 rounded-xl bg-amber-50 p-3 text-xs text-amber-800">
              Only Business Owners can invite team members or modify client assignments. Switch
              persona to <strong>Alex Rivera (OWNER)</strong> in the top bar to test edits.
            </p>
          ) : (
            <form onSubmit={handleInvite} className="mt-4 space-y-3">
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Full name"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="teammate@agency.com"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Role title (e.g., Client Strategist)"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
              <select
                value={role}
                onChange={(e) => setRole(e.target.value as "employee" | "client")}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              >
                <option value="employee">Employee (assigned clients only)</option>
                <option value="client">Client (portal access only)</option>
              </select>
              {role === "client" ? (
                <select
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                >
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      Link to {c.name} ({c.companyName})
                    </option>
                  ))}
                </select>
              ) : null}
              <button
                type="submit"
                className="w-full rounded-xl bg-indigo-600 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Send Invitation
              </button>
              {lastToken ? (
                <div className="rounded-xl bg-slate-50 p-3 text-[11px] text-slate-600">
                  Demo invite token generated:{" "}
                  <code className="font-mono font-semibold text-slate-900">{lastToken}</code>
                </div>
              ) : null}
            </form>
          )}
        </section>

        {/* Employee Assignment Matrix */}
        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs lg:col-span-2">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
                <Users className="h-4 w-4 text-teal-600" />
                Employee ↔ Client Assignment Matrix
              </h2>
              <p className="text-xs text-slate-500">
                Toggle which clients each employee can view in Clients, Assistant, and Memory.
              </p>
            </div>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500 uppercase">
                <tr>
                  <th className="py-2.5 pr-4">Client</th>
                  {employees.map((emp) => (
                    <th key={emp.id} className="px-3 py-2.5 text-center">
                      {emp.name.split(" ")[0]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {clients.map((c) => (
                  <tr key={c.id}>
                    <td className="py-3 pr-4">
                      <span className="font-semibold text-slate-900">{c.name}</span>
                      <span className="ml-2 text-slate-400">{c.companyName}</span>
                    </td>
                    {employees.map((emp) => {
                      const assigned = c.assignedEmployeeIds.includes(emp.id);
                      return (
                        <td key={emp.id} className="px-3 py-3 text-center">
                          <input
                            type="checkbox"
                            disabled={activeRole !== "owner"}
                            checked={assigned}
                            onChange={() => toggleClientAssignment(c.id, emp.id)}
                            aria-label={`Assign ${emp.name} to ${c.name}`}
                            className="h-4 w-4 cursor-pointer rounded border-slate-300 text-indigo-600 disabled:cursor-not-allowed"
                          />
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Team Directory */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">Workspace Members</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {team.map((m) => (
            <div
              key={m.id}
              className="rounded-2xl border border-slate-200/80 bg-slate-50/50 p-4"
            >
              <div className="flex items-center gap-3">
                <div
                  className={`flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br ${m.avatarColor} text-xs font-bold text-white`}
                >
                  {m.name
                    .split(" ")
                    .map((p) => p[0])
                    .join("")
                    .slice(0, 2)}
                </div>
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-slate-900">{m.name}</p>
                  <p className="truncate text-xs text-slate-500">{m.title}</p>
                </div>
              </div>
              <p className="mt-3 truncate text-xs text-slate-600">{m.email}</p>
              <div className="mt-3 flex items-center justify-between">
                <Badge
                  variant={
                    m.role === "owner" ? "indigo" : m.role === "employee" ? "teal" : "amber"
                  }
                >
                  {m.role}
                </Badge>
                {activeRole === "owner" && m.role !== "owner" ? (
                  <button
                    type="button"
                    onClick={() => toggleMemberStatus(m.id)}
                    className="text-[11px] font-semibold text-slate-600 hover:text-rose-600 hover:underline"
                  >
                    {m.status === "active" ? "Suspend" : "Restore"}
                  </button>
                ) : (
                  <span className="text-[11px] font-medium text-emerald-700 capitalize">
                    {m.status}
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
