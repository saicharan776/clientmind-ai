"use client";

import { PlatformChallenge } from "@/components/platform/PlatformChallenge";
import React, { FormEvent, useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ClipboardCopy,
  Mail,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Shield,
  ShieldAlert,
  UserCheck,
  UserPlus,
  Users,
  XCircle,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { ApiError } from "@/lib/api/client";
import { listClientsApi } from "@/lib/api/workspace";
import {
  assignEmployeeClient,
  createTeamInvitation,
  decideBusinessRequest,
  getEmployeeProfile,
  listBusinessRequests,
  listEmployeeProfiles,
  listTeamInvitations,
  listTeamMembers,
  revokeAdminAccess,
  revokeTeamInvitation,
  setAdminGrants,
  setMemberHold,
  unassignEmployeeClient,
  updateMemberSpecialty,
} from "@/lib/api/team";
import {
  ALL_ADMIN_CAPABILITIES,
  type AdminCapability,
  type BusinessMemberResponse,
  type ClientResponse,
  type ConnectionRequestResponse,
  type EmployeeProfileResponse,
  type EmployeeSpecialty,
  type InvitationResponse,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";

const SPECIALTIES: Array<{ value: EmployeeSpecialty; label: string }> = [
  { value: "general", label: "General" },
  { value: "project_manager", label: "Project Manager" },
  { value: "developer", label: "Developer" },
  { value: "designer", label: "Designer" },
  { value: "support", label: "Support" },
];

export function TeamView() {
  const auth = useAuthSession();

  if (auth.isDemoMode) {
    return <DemoTeamView />;
  }

  return <LiveTeamView />;
}

function DemoTeamView() {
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

        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs lg:col-span-2">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <Users className="h-4 w-4 text-teal-600" />
            Employee &harr; Client Assignment Matrix
          </h2>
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

      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">Workspace Members</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {team.map((m) => (
            <div key={m.id} className="rounded-2xl border border-slate-200/80 bg-slate-50/50 p-4">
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
                <Badge variant={m.role === "owner" ? "indigo" : m.role === "employee" ? "teal" : "amber"}>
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

function LiveTeamView() {
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const businessId = ws?.business_id ?? "";
  const isFounder = Boolean(ws?.is_founder || ws?.role === "owner");
  const canDelegate = isFounder && auth.mfaVerified;
  const callerCaps = ws?.capabilities ?? [];
  const hasTeamAccess =
    isFounder || (ws?.access_kind === "admin" && callerCaps.includes("team"));
  const hasAssignAccess =
    isFounder || (ws?.access_kind === "admin" && callerCaps.includes("assign"));
  const hasClientsAccess =
    isFounder || (ws?.access_kind === "admin" && callerCaps.includes("clients"));

  const [members, setMembers] = useState<BusinessMemberResponse[]>([]);
  const [invitations, setInvitations] = useState<InvitationResponse[]>([]);
  const [requests, setRequests] = useState<ConnectionRequestResponse[]>([]);
  const [profiles, setProfiles] = useState<EmployeeProfileResponse[]>([]);
  const [clients, setClients] = useState<ClientResponse[]>([]);
  const [selectedProfile, setSelectedProfile] = useState<EmployeeProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Invite form state
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteMode, setInviteMode] = useState<"employee" | "admin" | "client">("employee");
  const [inviteSpecialty, setInviteSpecialty] = useState<EmployeeSpecialty>("general");
  const [inviteCaps, setInviteCaps] = useState<AdminCapability[]>(["clients", "projects"]);
  const [inviteClientId, setInviteClientId] = useState("");
  const [sendEmailFlag, setSendEmailFlag] = useState(false);
  const [issuedToken, setIssuedToken] = useState<string | null>(null);
  const [submittingInvite, setSubmittingInvite] = useState(false);

  // Admin grant editor modal
  const [grantTarget, setGrantTarget] = useState<BusinessMemberResponse | null>(null);
  const [grantCaps, setGrantCaps] = useState<AdminCapability[]>([]);

  // Quick assign form
  const [assignClientId, setAssignClientId] = useState("");
  const [assignUserId, setAssignUserId] = useState("");

  // Decision controls for connection requests
  const [reqClientMap, setReqClientMap] = useState<Record<string, string>>({});
  const [reqSpecMap, setReqSpecMap] = useState<Record<string, EmployeeSpecialty>>({});
  const [reqReasonMap, setReqReasonMap] = useState<Record<string, string>>({});

  const loadData = useCallback(async () => {
    if (!businessId || !hasTeamAccess) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [mList, invList, reqList, profList] = await Promise.all([
        listTeamMembers(businessId),
        listTeamInvitations(businessId),
        listBusinessRequests(businessId),
        listEmployeeProfiles(businessId),
      ]);
      setMembers(mList);
      setInvitations(invList);
      setRequests(reqList);
      setProfiles(profList);
      if (hasClientsAccess) {
        const cList = await listClientsApi();
        setClients(cList);
        if (cList.length > 0 && !inviteClientId) {
          setInviteClientId(cList[0].id);
          setAssignClientId(cList[0].id);
        }
      }
      if (profList.length > 0 && !assignUserId) {
        setAssignUserId(profList[0].user_id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load team workspace data");
    } finally {
      setLoading(false);
    }
  }, [businessId, hasTeamAccess, hasClientsAccess, inviteClientId, assignUserId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (!ws) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
        Select an active company workspace to manage its team.
      </div>
    );
  }

  if (!hasTeamAccess) {
    return (
      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
        <div className="flex items-center gap-2 font-semibold">
          <ShieldAlert className="h-4 w-4" />
          Team Administration Restricted
        </div>
        <p className="mt-1 text-xs text-amber-800">
          Your current role or delegated admin capability set does not include the{" "}
          <code className="rounded bg-amber-100 px-1 py-0.5 font-mono">team</code> capability.
        </p>
      </div>
    );
  }

  const grantableCaps = isFounder ? ALL_ADMIN_CAPABILITIES : callerCaps;

  async function handleInviteSubmit(e: FormEvent) {
    e.preventDefault();
    if (!businessId || !inviteEmail.trim()) return;
    setSubmittingInvite(true);
    setError(null);
    setNotice(null);
    setIssuedToken(null);
    try {
      const res = await createTeamInvitation(
        businessId,
        {
          email: inviteEmail.trim(),
          role: inviteMode === "client" ? "client" : "employee",
          client_id: inviteMode === "client" ? inviteClientId || null : null,
          grant_admin: inviteMode === "admin",
          capabilities: inviteMode === "admin" ? inviteCaps : [],
          specialty: inviteMode === "employee" ? inviteSpecialty : null,
        },
        sendEmailFlag
      );
      setNotice(
        sendEmailFlag
          ? `Invitation email queued for ${res.email}.`
          : `Invitation link token generated for ${res.email}.`
      );
      setIssuedToken(res.invite_token ?? null);
      setInviteEmail("");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to create invitation");
    } finally {
      setSubmittingInvite(false);
    }
  }

  async function handleSaveGrants() {
    if (!businessId || !grantTarget || grantCaps.length === 0) return;
    setError(null);
    setNotice(null);
    try {
      await setAdminGrants(businessId, grantTarget.user_id, grantCaps);
      setNotice(`Updated delegated admin capabilities for ${grantTarget.full_name}.`);
      setGrantTarget(null);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save admin grants");
    }
  }

  async function handleRevokeAdmin(member: BusinessMemberResponse) {
    if (!businessId) return;
    setError(null);
    setNotice(null);
    try {
      await revokeAdminAccess(businessId, member.user_id);
      setNotice(`Revoked admin access from ${member.full_name}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to revoke admin access");
    }
  }

  async function handleSpecialtyChange(member: BusinessMemberResponse, job: EmployeeSpecialty) {
    if (!businessId) return;
    setError(null);
    setNotice(null);
    try {
      await updateMemberSpecialty(businessId, member.user_id, job);
      setNotice(`Updated specialty for ${member.full_name} to ${job.replace("_", " ")}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update specialty");
    }
  }

  async function handleToggleHold(member: BusinessMemberResponse) {
    if (!businessId) return;
    const nextHeld = !member.held;
    const reason = nextHeld ? "Operational hold applied by Company Admin" : "Operational hold cleared";
    setError(null);
    setNotice(null);
    try {
      await setMemberHold(businessId, member.user_id, nextHeld, reason);
      setNotice(`${nextHeld ? "Placed hold on" : "Released hold for"} ${member.full_name}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update hold state");
    }
  }

  async function handleInspectProfile(userId: string) {
    if (!businessId) return;
    try {
      const detail = await getEmployeeProfile(businessId, userId);
      setSelectedProfile(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load employee profile");
    }
  }

  async function handleRequestDecision(
    req: ConnectionRequestResponse,
    decision: "approve" | "reject"
  ) {
    if (!businessId) return;
    setError(null);
    setNotice(null);
    try {
      await decideBusinessRequest(businessId, req.id, {
        decision,
        client_id: req.kind === "client" ? reqClientMap[req.id] || clients[0]?.id || null : null,
        specialty: req.kind === "employee" ? reqSpecMap[req.id] || req.requested_job || "general" : null,
        reason:
          reqReasonMap[req.id] ||
          (decision === "approve" ? "Approved by Company Admin" : "Request declined"),
      });
      setNotice(`Connection request ${decision === "approve" ? "approved" : "rejected"}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to decide connection request");
    }
  }

  async function handleAssign(e: FormEvent) {
    e.preventDefault();
    if (!businessId || !assignClientId || !assignUserId) return;
    setError(null);
    try {
      await assignEmployeeClient(businessId, { client_id: assignClientId, user_id: assignUserId });
      setNotice("Client assigned to staff member.");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to assign client");
    }
  }

  async function handleUnassign(clientId: string, userId: string) {
    if (!businessId) return;
    setError(null);
    try {
      await unassignEmployeeClient(businessId, clientId, userId);
      const detail = await getEmployeeProfile(businessId, userId);
      setSelectedProfile(detail);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to remove client assignment");
    }
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Team, Admins &amp; Access Control
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage delegated Company Admins, employee specialties, holds, invitations, and join
            requests for <strong>{ws.business_name}</strong> ({ws.business_slug}).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="indigo">
            <Shield className="h-3 w-3" />
            {isFounder ? "Founder Admin" : "Delegated Admin"}
          </Badge>
          <button
            type="button"
            onClick={() => void loadData()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </header>
      {isFounder && !auth.mfaVerified && <PlatformChallenge founder />}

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
        {/* Invite Member / Delegated Admin */}
        <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
            <UserPlus className="h-4 w-4 text-indigo-600" />
            Invite Member or Admin
          </h2>
          <form onSubmit={handleInviteSubmit} className="mt-4 space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Email</label>
              <input
                type="email"
                required
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="colleague@company.com"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">Access Mode</label>
              <select
                value={inviteMode}
                onChange={(e) =>
                  setInviteMode(e.target.value as "employee" | "admin" | "client")
                }
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              >
                <option value="employee">Standard Employee (assigned work)</option>
                {canDelegate && <option value="admin">Delegated Company Admin</option>}
                {hasClientsAccess && <option value="client">Client Portal User</option>}
              </select>
            </div>

            {inviteMode === "employee" ? (
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">
                  Job Specialty
                </label>
                <select
                  value={inviteSpecialty}
                  onChange={(e) => setInviteSpecialty(e.target.value as EmployeeSpecialty)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                >
                  {SPECIALTIES.map((sp) => (
                    <option key={sp.value} value={sp.value}>
                      {sp.label}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}

            {inviteMode === "admin" ? (
              <div>
                <p className="mb-1.5 text-xs font-medium text-slate-600">
                  Delegated Capabilities
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {grantableCaps.map((cap) => {
                    const checked = inviteCaps.includes(cap);
                    return (
                      <button
                        key={cap}
                        type="button"
                        onClick={() =>
                          setInviteCaps((prev) =>
                            checked ? prev.filter((c) => c !== cap) : [...prev, cap]
                          )
                        }
                        className={`rounded-lg border px-2 py-1 text-[11px] font-medium ${
                          checked
                            ? "border-indigo-500 bg-indigo-50 text-indigo-700"
                            : "border-slate-200 bg-white text-slate-600"
                        }`}
                      >
                        {cap}
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {inviteMode === "client" ? (
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">
                  Link Client Record
                </label>
                <select
                  value={inviteClientId}
                  onChange={(e) => setInviteClientId(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                >
                  {clients.length === 0 ? (
                    <option value="">No active clients available</option>
                  ) : (
                    clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} ({c.company_name ?? "No org"})
                      </option>
                    ))
                  )}
                </select>
              </div>
            ) : null}

            <label className="flex items-center gap-2 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={sendEmailFlag}
                onChange={(e) => setSendEmailFlag(e.target.checked)}
                className="rounded border-slate-300"
              />
              Send invitation email via Brevo
            </label>

            <button
              type="submit"
              disabled={submittingInvite || (inviteMode === "admin" && inviteCaps.length === 0)}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Mail className="h-3.5 w-3.5" />
              {submittingInvite ? "Creating..." : "Create Invitation"}
            </button>

            {issuedToken ? (
              <div className="rounded-xl border border-indigo-100 bg-indigo-50 p-3 text-[11px] text-indigo-900">
                <p className="font-semibold">One-time invite join URL token:</p>
                <div className="mt-1 flex items-center justify-between gap-2">
                  <code className="truncate font-mono">{issuedToken}</code>
                  <button
                    type="button"
                    onClick={() => navigator.clipboard?.writeText(`/join#${issuedToken}`)}
                    className="inline-flex shrink-0 items-center gap-1 rounded bg-white px-2 py-1 text-[10px] font-semibold text-indigo-700 shadow-xs"
                  >
                    <ClipboardCopy className="h-3 w-3" />
                    Copy Link
                  </button>
                </div>
              </div>
            ) : null}
          </form>
        </section>

        {/* Connection Requests & Client Assignment */}
        <section className="space-y-6 lg:col-span-2">
          <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <UserCheck className="h-4 w-4 text-teal-600" />
              Join &amp; Connection Requests ({requests.filter((r) => r.state === "pending").length} pending)
            </h2>
            {requests.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No users have requested to connect to <code>{ws.business_slug}</code> yet.
              </p>
            ) : (
              <div className="mt-4 space-y-3">
                {requests.map((req) => (
                  <div
                    key={req.id}
                    className="flex flex-col gap-3 rounded-xl border border-slate-200 p-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">
                          {req.applicant_name || req.applicant_email || req.applicant}
                        </span>
                        <Badge variant={req.kind === "client" ? "amber" : "teal"}>
                          {req.kind}
                        </Badge>
                        <Badge
                          variant={
                            req.state === "approved"
                              ? "emerald"
                              : req.state === "rejected"
                              ? "rose"
                              : "slate"
                          }
                        >
                          {req.state}
                        </Badge>
                      </div>
                      <p className="text-xs text-slate-500">
                        {req.applicant_email}{" "}
                        {req.requested_job ? `· Requested: ${req.requested_job}` : ""}
                      </p>
                      {req.message ? (
                        <p className="mt-1 text-xs text-slate-600">{req.message}</p>
                      ) : null}
                    </div>
                    {req.state === "pending" ? (
                      <div className="flex flex-wrap items-center gap-2">
                        {req.kind === "client" && clients.length > 0 ? (
                          <select
                            value={reqClientMap[req.id] || clients[0]?.id || ""}
                            onChange={(e) =>
                              setReqClientMap((p) => ({ ...p, [req.id]: e.target.value }))
                            }
                            className="rounded-lg border border-slate-200 px-2 py-1 text-xs"
                          >
                            {clients.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.name}
                              </option>
                            ))}
                          </select>
                        ) : null}
                        {req.kind === "employee" ? (
                          <select
                            value={reqSpecMap[req.id] || req.requested_job || "general"}
                            onChange={(e) =>
                              setReqSpecMap((p) => ({
                                ...p,
                                [req.id]: e.target.value as EmployeeSpecialty,
                              }))
                            }
                            className="rounded-lg border border-slate-200 px-2 py-1 text-xs"
                          >
                            {SPECIALTIES.map((sp) => (
                              <option key={sp.value} value={sp.value}>
                                {sp.label}
                              </option>
                            ))}
                          </select>
                        ) : null}
                        <input
                          type="text"
                          placeholder="Reason / note"
                          value={reqReasonMap[req.id] || ""}
                          onChange={(e) =>
                            setReqReasonMap((p) => ({ ...p, [req.id]: e.target.value }))
                          }
                          className="w-36 rounded-lg border border-slate-200 px-2 py-1 text-xs"
                        />
                        <button
                          type="button"
                          onClick={() => void handleRequestDecision(req, "approve")}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleRequestDecision(req, "reject")}
                          className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {hasAssignAccess && clients.length > 0 && profiles.length > 0 ? (
            <div className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
              <h2 className="text-base font-semibold text-slate-900">
                Assign Client to Employee
              </h2>
              <form onSubmit={handleAssign} className="mt-3 flex flex-wrap items-center gap-3">
                <select
                  value={assignClientId}
                  onChange={(e) => setAssignClientId(e.target.value)}
                  className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
                >
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <select
                  value={assignUserId}
                  onChange={(e) => setAssignUserId(e.target.value)}
                  className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
                >
                  {profiles.map((p) => (
                    <option key={p.user_id} value={p.user_id}>
                      {p.full_name} ({p.access_kind === "admin" ? "Admin" : p.job ?? "general"})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Assign Client
                </button>
              </form>
            </div>
          ) : null}
        </section>
      </div>

      {/* Members Directory & Governance */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Company Members ({members.length})
        </h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500 uppercase">
              <tr>
                <th className="py-2.5 pr-4">Member</th>
                <th className="px-3 py-2.5">Authority / Specialty</th>
                <th className="px-3 py-2.5">Capabilities</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="pl-3 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {members.map((m) => (
                <tr key={m.id}>
                  <td className="py-3 pr-4">
                    <div className="font-semibold text-slate-900">{m.full_name}</div>
                    <div className="text-slate-500">{m.email}</div>
                  </td>
                  <td className="px-3 py-3">
                    {m.is_founder ? (
                      <Badge variant="indigo">Founder Admin</Badge>
                    ) : m.access_kind === "admin" ? (
                      <Badge variant="teal">Delegated Admin</Badge>
                    ) : m.role === "client" ? (
                      <Badge variant="amber">Portal Client</Badge>
                    ) : (
                      <select
                        value={m.job ?? "general"}
                        onChange={(e) =>
                          void handleSpecialtyChange(m, e.target.value as EmployeeSpecialty)
                        }
                        aria-label={`Specialty for ${m.full_name}`}
                        className="rounded-lg border border-slate-200 px-2 py-1 text-xs"
                      >
                        {SPECIALTIES.map((sp) => (
                          <option key={sp.value} value={sp.value}>
                            {sp.label}
                          </option>
                        ))}
                      </select>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    {m.is_founder ? (
                      <span className="text-slate-600">All 11 company capabilities</span>
                    ) : m.access_kind === "admin" ? (
                      <div className="flex flex-wrap gap-1">
                        {(m.capabilities ?? []).map((cap) => (
                          <span
                            key={cap}
                            className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700"
                          >
                            {cap}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    {m.held ? (
                      <Badge variant="rose">On Hold</Badge>
                    ) : (
                      <Badge variant={m.status === "active" ? "emerald" : "slate"}>
                        {m.status}
                      </Badge>
                    )}
                  </td>
                  <td className="space-x-2 pl-3 py-3 text-right">
                    {m.role !== "client" ? (
                      <button
                        type="button"
                        onClick={() => void handleInspectProfile(m.user_id)}
                        className="font-semibold text-indigo-600 hover:underline"
                      >
                        Profile
                      </button>
                    ) : null}
                    {canDelegate && !m.is_founder && m.role !== "client" && m.user_id !== auth.user?.id ? (
                      <button
                        type="button"
                        onClick={() => {
                          setGrantTarget(m);
                          setGrantCaps(
                            m.capabilities && m.capabilities.length > 0
                              ? m.capabilities
                              : ["clients"]
                          );
                        }}
                        className="font-semibold text-teal-700 hover:underline"
                      >
                        {m.access_kind === "admin" ? "Edit Grants" : "Make Admin"}
                      </button>
                    ) : null}
                    {canDelegate && !m.is_founder && m.access_kind === "admin" && m.user_id !== auth.user?.id ? (
                      <button
                        type="button"
                        onClick={() => void handleRevokeAdmin(m)}
                        className="font-semibold text-amber-700 hover:underline"
                      >
                        Revoke Admin
                      </button>
                    ) : null}
                    {(!m.is_founder && (m.access_kind !== "admin" || isFounder)) && m.user_id !== auth.user?.id ? (
                      <button
                        type="button"
                        onClick={() => void handleToggleHold(m)}
                        className="inline-flex items-center gap-1 font-semibold text-slate-600 hover:text-rose-700"
                      >
                        {m.held ? (
                          <>
                            <PlayCircle className="h-3.5 w-3.5" /> Release
                          </>
                        ) : (
                          <>
                            <PauseCircle className="h-3.5 w-3.5" /> Hold
                          </>
                        )}
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Invitations Table */}
      <section className="rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Workspace Invitations ({invitations.length})
        </h2>
        {invitations.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">No invitations created yet.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500 uppercase">
                <tr>
                  <th className="py-2 pr-4">Email</th>
                  <th className="px-3 py-2">Target Role</th>
                  <th className="px-3 py-2">Details</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="pl-3 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {invitations.map((inv) => (
                  <tr key={inv.id}>
                    <td className="py-2.5 pr-4 font-medium text-slate-900">{inv.email}</td>
                    <td className="px-3 py-2.5 capitalize">
                      {inv.invited_access_kind === "admin" ? "delegated admin" : inv.role}
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">
                      {inv.invited_access_kind === "admin"
                        ? (inv.invited_capabilities ?? []).join(", ")
                        : inv.invited_job || (inv.client_id ? "Client portal" : "general")}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge variant={inv.status === "pending" ? "indigo" : "slate"}>
                        {inv.status}
                      </Badge>
                    </td>
                    <td className="pl-3 py-2.5 text-right">
                      {inv.status === "pending" ? (
                        <button
                          type="button"
                          onClick={async () => {
                            await revokeTeamInvitation(businessId, inv.id);
                            await loadData();
                          }}
                          className="font-semibold text-rose-600 hover:underline"
                        >
                          Revoke
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Admin Grant Modal */}
      {grantTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl">
            <h3 className="text-base font-semibold text-slate-900">
              Delegated Admin Grants: {grantTarget.full_name}
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              Select capabilities within your authority. Unchecked capabilities remain strictly
              denied (zero fallback to employee access).
            </p>
            <div className="mt-4 grid grid-cols-2 gap-2">
              {grantableCaps.map((cap) => {
                const active = grantCaps.includes(cap);
                return (
                  <label
                    key={cap}
                    className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2 text-xs ${
                      active
                        ? "border-indigo-500 bg-indigo-50 font-semibold text-indigo-800"
                        : "border-slate-200 text-slate-700"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={active}
                      onChange={() =>
                        setGrantCaps((prev) =>
                          active ? prev.filter((c) => c !== cap) : [...prev, cap]
                        )
                      }
                    />
                    {cap}
                  </label>
                );
              })}
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setGrantTarget(null)}
                className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={grantCaps.length === 0}
                onClick={() => void handleSaveGrants()}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                Save Grants
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {/* Employee Operational Profile Drawer */}
      {selectedProfile ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/40">
          <div className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900">{selectedProfile.full_name}</h3>
                <p className="text-xs text-slate-500">{selectedProfile.email}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedProfile(null)}
                className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600"
              >
                Close
              </button>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-lg font-bold text-slate-900">{selectedProfile.assigned_projects_count}</p>
                <p className="text-[11px] text-slate-500">Projects</p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-lg font-bold text-indigo-700">{selectedProfile.open_workload}</p>
                <p className="text-[11px] text-slate-500">Open Work</p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-lg font-bold text-emerald-700">{selectedProfile.completed_tasks}</p>
                <p className="text-[11px] text-slate-500">Completed</p>
              </div>
            </div>

            <div className="mt-5">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Assigned Clients ({selectedProfile.assigned_clients.length})
              </h4>
              {selectedProfile.assigned_clients.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">No clients assigned yet.</p>
              ) : (
                <ul className="mt-2 space-y-2">
                  {selectedProfile.assigned_clients.map((c) => (
                    <li
                      key={c.id}
                      className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 text-xs"
                    >
                      <span className="font-medium text-slate-900">{c.name}</span>
                      {hasAssignAccess ? (
                        <button
                          type="button"
                          onClick={() => void handleUnassign(c.id, selectedProfile.user_id)}
                          className="text-rose-600 hover:underline"
                        >
                          Unassign
                        </button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="mt-5">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Recent Recorded Activity
              </h4>
              {selectedProfile.recent_activity.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">No recent recorded events.</p>
              ) : (
                <ul className="mt-2 space-y-1.5">
                  {selectedProfile.recent_activity.map((ev) => (
                    <li
                      key={ev.id}
                      className="rounded-lg bg-slate-50 px-3 py-2 text-[11px] text-slate-700"
                    >
                      <span className="font-semibold">{ev.action}</span> · {ev.object_kind}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
