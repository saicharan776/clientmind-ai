"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { apiFetch } from "@/lib/api/client";
import type {
  BusinessMemberResponse as Member,
  BusinessResponse,
  ClientResponse,
  InvitationResponse as Invite,
} from "@/types/api";

const current = "/businesses/current";
function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget));
}

export function WorkspaceAdmin({ team }: { team: boolean }) {
  const auth = useAuthSession();
  const owner = auth.activeWorkspace?.role === "owner";
  const [business, setBusiness] = useState<BusinessResponse>();
  const [members, setMembers] = useState<Member[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [clients, setClients] = useState<ClientResponse[]>([]);
  const [role, setRole] = useState("employee");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function load() {
    if (team && owner) {
      const [people, links, rows] = await Promise.all([
        apiFetch<Member[]>(current + "/members"),
        apiFetch<Invite[]>(current + "/invitations"),
        apiFetch<ClientResponse[]>("/clients"),
      ]);
      setMembers(people);
      setInvites(links);
      setClients(rows);
    } else if (!team) setBusiness(await apiFetch<BusinessResponse>(current));
  }
  useEffect(() => {
    load()
      .catch((e) => setError(e.message))
      .finally(() => setBusy(false));
  }, [team, owner]);

  async function change(path: string, body?: unknown, method = "POST") {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    setToken("");
    try {
      const result = await apiFetch<Invite | BusinessResponse | undefined>(
        path,
        { method, body: body ? JSON.stringify(body) : undefined },
      );
      if (result && "invite_token" in result && result.invite_token)
        setToken(result.invite_token);
      if (path === "/businesses" && result) {
        await auth.selectWorkspace(result.id);
        return;
      }
      if (path === current || path.endsWith("retry-bank"))
        await auth.refreshAuthSession();
      setNotice("Changes saved.");
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (team && !owner)
    return <p role="alert">Only the workspace owner can manage the team.</p>;
  const clientSelect = (
    <label>
      Client
      <select required name="client_id" defaultValue="">
        <option value="" disabled>
          Select a client
        </option>
        {clients.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <fieldset disabled={busy}>
      {busy && <p role="status">Updating workspace…</p>}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {token && (
        <article>
          <h2>Invitation created</h2>
          <p>
            Copy this one-time token now. Share it privately with the invited
            person along with the{" "}
            <Link href="/accept-invite">invitation page</Link>. No email was
            sent.
          </p>
          <input
            aria-label="Invitation token"
            readOnly
            value={token}
            onFocus={(e) => e.target.select()}
          />
          <button onClick={() => setToken("")}>Hide token</button>
        </article>
      )}
      {team ? (
        <>
          <article>
            <h2>Members</h2>
            {members.map((m) => (
              <div
                className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 py-3"
                key={m.user_id}
              >
                <div>
                  {m.full_name} · {m.email}
                  <small>
                    {m.role} · {m.status}
                  </small>
                </div>
                {m.role !== "owner" && (
                  <button
                    onClick={() => {
                      if (window.confirm("Change access for " + m.email + "?"))
                        void change(
                          current +
                            "/members/" +
                            m.user_id +
                            "?state=" +
                            (m.status === "active" ? "suspended" : "active"),
                          undefined,
                          "PATCH",
                        );
                    }}
                  >
                    {m.status === "active" ? "Suspend" : "Restore"}
                  </button>
                )}
              </div>
            ))}
          </article>
          <form
            onSubmit={(e) => void change(current + "/invitations", fields(e))}
          >
            <h2>Invite a teammate or portal user</h2>
            <label>
              Email
              <input type="email" name="email" required />
            </label>
            <label>
              Access
              <select
                name="role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                <option value="employee">Employee</option>
                <option value="client">Client portal</option>
              </select>
            </label>
            {role === "client" && clientSelect}
            <button>Create invitation</button>
          </form>
          <article>
            <h2>Invitations</h2>
            {!invites.length && <p>No invitations yet.</p>}
            {invites.map((i) => (
              <div key={i.id} className="py-2">
                {i.email} · {i.role} · {i.status}{" "}
                {i.status === "pending" && (
                  <button
                    onClick={() =>
                      change(current + "/invitations/" + i.id + "/revoke")
                    }
                  >
                    Revoke
                  </button>
                )}
              </div>
            ))}
          </article>
          <form
            onSubmit={(e) => {
              const data = fields(e);
              const remove =
                (e.nativeEvent as SubmitEvent).submitter?.getAttribute(
                  "name",
                ) === "remove";
              if (remove) {
                if (
                  window.confirm(
                    "Remove this employee’s access to the selected client?",
                  )
                )
                  void change(
                    current +
                      "/assignments/" +
                      data.client_id +
                      "/" +
                      data.user_id,
                    undefined,
                    "DELETE",
                  );
              } else void change(current + "/assignments", data);
            }}
          >
            <h2>Client assignments</h2>
            <label>
              Employee
              <select required name="user_id" defaultValue="">
                <option value="" disabled>
                  Select an employee
                </option>
                {members
                  .filter((m) => m.role === "employee" && m.status === "active")
                  .map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.full_name} · {m.email}
                    </option>
                  ))}
              </select>
            </label>
            {clientSelect}
            <div className="flex gap-2">
              <button>Assign</button>
              <button name="remove">Remove assignment</button>
            </div>
          </form>
        </>
      ) : (
        <>
          <article>
            <h2>Account</h2>
            {auth.user?.email} · {auth.activeWorkspace?.role}
            <p>
              <Link href="/forgot-password">Password recovery</Link> ·{" "}
              <Link href="/accept-invite">Accept invitation</Link>
            </p>
          </article>
          {business && (
            <article>
              <h2>{business.name}</h2>
              <p>
                {business.industry || "Industry unspecified"} · Retention{" "}
                {business.retention_days} days
              </p>
              <p>Hindsight bank · {business.bank_status}</p>
              {owner && business.bank_status !== "ready" && (
                <button onClick={() => change(current + "/retry-bank")}>
                  Connect memory bank
                </button>
              )}
            </article>
          )}
          {business && owner && (
            <form
              key={business.id}
              onSubmit={(e) => void change(current, fields(e), "PATCH")}
            >
              <h2>Workspace details</h2>
              <label>
                Business name
                <input
                  required
                  name="name"
                  defaultValue={business.name}
                  minLength={2}
                  maxLength={120}
                />
              </label>
              <label>
                Industry
                <input
                  name="industry"
                  defaultValue={business.industry || ""}
                  maxLength={100}
                />
              </label>
              <button>Save details</button>
            </form>
          )}
          <form onSubmit={(e) => void change("/businesses", fields(e))}>
            <h2>Create another workspace</h2>
            <label>
              Business name
              <input name="name" required minLength={2} maxLength={120} />
            </label>
            <label>
              Industry
              <input name="industry" maxLength={100} />
            </label>
            <button>Create workspace</button>
          </form>
        </>
      )}
    </fieldset>
  );
}
