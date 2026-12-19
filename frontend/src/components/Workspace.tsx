"use client";

import Link from "next/link";
import { useEffect, useState, FormEvent } from "react";
import { apiFetch as api, apiDownloadBlob } from "@/lib/api/client";
import { useAuthSession } from "@/hooks/useAuthSession";
import { WorkspaceAdmin } from "./WorkspaceAdmin";
import type { ClientResponse } from "@/types/api";

type Shared = { id: string; is_shared_with_client?: boolean };
type Note = Shared & {
  channel: string;
  content: string;
  occurred_at: string;
  hindsight_status?: string;
};
type Task = Shared & {
  title: string;
  due_date: string;
  status: string;
  requires_approval?: boolean;
  description?: string;
};
type Evidence = {
  text: string;
  id: string;
  interaction_id?: string;
  document_id?: string;
  occurred_at?: string;
  due_date?: string;
};
type Reply = {
  query: string;
  answer: string;
  evidence: Evidence[];
  source?: string;
};
type Activity = {
  interactions: Note[];
  commitments: Task[];
  documents: (Shared & {
    file_name: string;
    extraction_status?: string;
    extracted_text: string;
  })[];
  ai_sessions?: { id: string; title: string; messages: Reply[] }[];
};
type Audit = {
  id: string;
  operation: string;
  status: string;
  created_at: string;
};
const date = (value?: string) =>
  value ? new Date(value).toLocaleString() : "";
const request = (body: unknown, method = "POST") => ({
  method,
  body: body instanceof FormData ? body : JSON.stringify(body),
});
function EvidenceList({ items }: { items: Evidence[] }) {
  return (
    <ol>
      {items.map((r, i) => (
        <li key={i} className="mt-3 border-l-2 border-teal-500 pl-3">
          [{i + 1}] {r.text}
          <small>
            {date(r.occurred_at || r.due_date)} ·{" "}
            {r.interaction_id || r.document_id || r.id}
          </small>
        </li>
      ))}
    </ol>
  );
}

export default function Workspace({ section }: { section: string }) {
  const { activeWorkspace } = useAuthSession();
  const [clients, setClients] = useState<ClientResponse[]>();
  const [id, select] = useState("");
  const [error, fail] = useState("");
  const admin =
    section === "Team Management" || section === "Workspace Settings";
  const staff = activeWorkspace?.role !== "client";
  const preview = section === "Client Portal" && staff;
  useEffect(() => {
    if (admin) return;
    let live = true;
    api<ClientResponse[]>("/clients")
      .then((rows) => {
        if (!live) return;
        setClients(rows);
        const chosen = new URLSearchParams(location.search).get("client");
        select(rows.find((c) => c.id === chosen)?.id || rows[0]?.id || "");
      })
      .catch((e) => fail(e.message));
    return () => {
      live = false;
    };
  }, [admin]);
  const panel =
    section === "Memory Intelligence"
      ? "Memory"
      : section === "AI Assistant"
        ? "Assistant"
        : section;
  return (
    <div className="live-workspace">
      <small>
        {activeWorkspace?.business_name} · {activeWorkspace?.role}
      </small>
      <h1>{section}</h1>
      {admin ? (
        <WorkspaceAdmin team={section === "Team Management"} />
      ) : (
        <>
          {error ? (
            <p role="alert">{error}</p>
          ) : !clients ? (
            <p role="status">Loading clients…</p>
          ) : !clients.length ? (
            <article>
              <h2>
                {staff
                  ? "Select a client to get started"
                  : "No client profile linked"}
              </h2>
              {activeWorkspace?.role === "owner" ? (
                <Link href="/clients?new=1">Add your first client</Link>
              ) : (
                <p>Ask the workspace owner to grant access.</p>
              )}
            </article>
          ) : (
            <>
              <label>
                Client
                <select value={id} onChange={(e) => select(e.target.value)}>
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </label>
              {preview && (
                <p role="status">
                  Portal preview · Only explicitly shared records appear here.
                </p>
              )}
              {staff && !preview && (
                <nav className="flex flex-wrap gap-4">
                  {[
                    "Interactions",
                    "Documents",
                    "Commitments",
                    "Memory",
                    "Assistant",
                  ].map((x) => (
                    <Link
                      key={x}
                      href={"/" + x.toLowerCase() + "?client=" + id}
                    >
                      {x}
                    </Link>
                  ))}
                </nav>
              )}
              {id && (
                <ClientPanel
                  key={id + panel}
                  id={id}
                  section={panel}
                  staff={staff && !preview}
                  preview={preview}
                />
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}

function ClientPanel({
  id,
  section,
  staff,
  preview,
}: {
  id: string;
  section: string;
  staff: boolean;
  preview: boolean;
}) {
  const { activeWorkspace } = useAuthSession();
  const canPublish = activeWorkspace?.role === "owner" ||
    (activeWorkspace?.access_kind === "admin" && activeWorkspace.capabilities?.includes("publish"));
  const portal = section === "Client Portal";
  const base = "/clients/" + id;
  const [page, turn] = useState(0);
  const [activity, set] = useState<Activity>();
  const [busy, lock] = useState(false);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const [audit, log] = useState<Audit[]>([]);
  const [facts, show] = useState<Evidence[]>([]);
  const [answer, reflect] = useState("");
  const [search, filter] = useState("");
  const [draft, suggest] = useState("");
  const memory = section === "Memory";
  const [mode, setMode] = useState("recall");
  const [listing, setListing] = useState<{ offset: number; total: number }>();
  async function listMemories(offset = 0) {
    lock(true);
    fail("");
    notify("");
    try {
      const data = await api<{ items: Evidence[]; total: number }>(
        base + "/memories?limit=20&offset=" + offset,
      );
      show(data.items);
      reflect("");
      setListing({ offset, total: data.total });
      log(await api<Audit[]>("/memory/audit?client_id=" + id + "&limit=10"));
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  async function load(next = page) {
    const data = await api<Activity>(base + "/activity?page=" + next);
    set(data);
    turn(next);
    if (staff && memory) {
      log(await api<Audit[]>("/memory/audit?client_id=" + id + "&limit=10"));
    }
  }
  useEffect(() => {
    load().catch((e) => fail(e.message));
  }, [id, section]);
  async function save(
    path: string,
    body: unknown,
    method = "POST",
    form?: HTMLFormElement,
  ) {
    lock(true);
    fail("");
    notify("");
    try {
      const result = await api<{
        messages?: Reply[];
        hindsight_status?: string;
        answer?: string;
        results?: Evidence[];
        supporting_memories?: Evidence[];
      }>(path, request(body, method));
      if (memory && result.messages?.length) {
        const reply = result.messages[0];
        reflect(reply.answer);
        show(reply.evidence || []);
        notify(
          reply.source === "supabase"
            ? "Groq used Supabase memory. Saved to your assistant history."
            : "Groq used workspace records. Saved to your assistant history.",
        );
      } else if (path.startsWith("/memory/")) {
        reflect(result.answer || "");
        const matches = result.results || result.supporting_memories || [];
        show(matches);
        notify(
          matches.length
            ? "Retrieved " + matches.length + " source records."
            : "No saved evidence found.",
        );
        log(await api<Audit[]>("/memory/audit?client_id=" + id + "&limit=10"));
      } else {
        form?.reset();
        suggest("");
        notify(
          result.hindsight_status === "failed"
            ? "Saved in Supabase. Memory metadata could not be updated."
            : "Saved",
        );
        await load(0);
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      fd = new FormData(form);
    if (section === "Documents")
      return save(base + "/documents", fd, "POST", form);
    const body: Record<string, unknown> = Object.fromEntries(fd);
    for (const k of ["occurred_at", "due_date"])
      if (k in body)
        body[k] = body[k] ? new Date(String(body[k])).toISOString() : null;
    if (memory) {
      const mode = body.mode;
      delete body.mode;
      setListing(undefined);
      if (!body.category) delete body.category;
      reflect("");
      show([]);
      if (mode === "Ask Groq about saved records") {
        return save(base + "/ask", { query: body.query, mode: "Answer" });
      }
      return save("/memory/" + mode, { ...body, client_id: id });
    }
    return save(
      base + "/" + (section === "Assistant" ? "ask" : section.toLowerCase()),
      body,
      "POST",
      form,
    );
  }
  const notes = (activity?.interactions || []).filter(
    (n) => !preview || n.is_shared_with_client,
  );
  const tasks = (activity?.commitments || []).filter(
    (t) => !preview || t.is_shared_with_client,
  );
  const docs = (activity?.documents || []).filter(
    (d) =>
      !preview ||
      (d.is_shared_with_client && d.extraction_status === "verified"),
  );
  const suggestions = notes
    .flatMap((n) => n.content.split(/\n|\. /))
    .filter(
      (t) =>
        /\b(will|must|follow up|send|confirm|call|share|deadline)\b/i.test(t) &&
        !tasks.some((x) => x.title === t),
    )
    .slice(0, 4);
  return (
    <>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!activity && !error && <p>Loading activity…</p>}
      {activity && (
        <fieldset disabled={busy} className="min-w-0">
          {staff && (
            <form onSubmit={send}>
              {section === "Interactions" && (
                <>
                  <label>
                    Interaction type
                    <select name="channel">
                      {[
                        "meeting",
                        "call",
                        "email",
                        "conversation",
                        "feedback",
                        "requirement",
                        "decision",
                        "preference",
                        "correction",
                        "notes",
                      ].map((x) => (
                        <option key={x}>{x}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    When (defaults to now)
                    <input type="datetime-local" name="occurred_at" />
                  </label>
                  <textarea
                    aria-label="Interaction details"
                    name="content"
                    required
                    maxLength={20000}
                    placeholder="What changed? Include decisions and next steps."
                  />
                </>
              )}
              {section === "Commitments" && (
                <>
                  {suggestions.map((t, i) => (
                    <button
                      type="button"
                      key={i}
                      onClick={() => suggest(t.slice(0, 300))}
                    >
                      Suggested · {t.slice(0, 85)}
                    </button>
                  ))}
                  <input
                    name="title"
                    required
                    maxLength={300}
                    placeholder="What did you promise?"
                    value={draft}
                    onChange={(e) => suggest(e.target.value)}
                  />
                  <select name="commitment_type">
                    <option>follow_up</option>
                    <option>deadline</option>
                    <option>promise</option>
                    <option>approval</option>
                  </select>
                  <label>
                    <input
                      type="checkbox"
                      name="requires_approval"
                      value="true"
                    />{" "}
                    Require owner approval
                  </label>
                  <label>
                    Due date · assigned to you
                    <input type="datetime-local" name="due_date" />
                  </label>
                </>
              )}
              {canPublish && ["Commitments", "Interactions"].includes(section) && (
                <label>
                  <input
                    type="checkbox"
                    name="is_shared_with_client"
                    value="true"
                  />{" "}
                  Approve sharing this record in the client portal
                </label>
              )}
              {section === "Documents" && (
                <>
                  <h2>Extract for review</h2>
                  <p>
                    Private · 5 MB · 20,000 characters. Only approved text goes
                    to memory.
                  </p>
                  <input
                    type="file"
                    name="file"
                    accept=".pdf,.docx,.txt"
                    required
                  />
                </>
              )}
              {(memory || section === "Assistant") && (
                <>
                  <select
                    aria-label="Mode"
                    name="mode"
                    onChange={(e) => setMode(e.target.value)}
                  >
                    {(memory
                      ? ["recall", "reflect", "Ask Groq about saved records"]
                      : [
                          "Answer",
                          "Email",
                          "Proposal",
                          "Meeting summary",
                          "Message",
                          "Status report",
                          "Meeting brief",
                        ]
                    ).map((m) => (
                      <option key={m} value={m}>
                        {m === "recall"
                          ? "Recall · search client memory"
                          : m === "reflect"
                            ? "Reflect · synthesize with Groq"
                            : m}
                      </option>
                    ))}
                  </select>
                  {memory && mode !== "Ask Groq about saved records" && (
                    <label>
                      Category
                      <select name="category">
                        <option value="">All categories</option>
                        {[
                          "identity",
                          "company",
                          "budget",
                          "preference",
                          "requirement",
                          "feedback",
                          "complaint",
                          "decision",
                          "commitment",
                          "communication",
                          "opportunity",
                          "general",
                        ].map((c) => (
                          <option key={c}>{c}</option>
                        ))}
                      </select>
                    </label>
                  )}
                  <textarea
                    aria-label="Question"
                    name="query"
                    required
                    maxLength={1800}
                    placeholder="How have their preferences changed since our first meeting?"
                  />
                  <small>
                    Recall searches stored records. Reflection and assistant
                    requests send the question and selected evidence to Groq.
                    Review drafts before use.{" "}
                    {section === "Assistant" &&
                      "Follow-ups use your last five exchanges with this client."}
                  </small>
                </>
              )}
              <button>
                {busy
                  ? "Working…"
                  : (
                      {
                        Documents: "Upload and extract",
                        Interactions: "Save and retain",
                        Commitments: "Add commitment",
                        Assistant: "Generate draft",
                        Memory: "Explore memory",
                      } as Record<string, string>
                    )[section]}
              </button>
            </form>
          )}

          {(portal || section === "Documents") && (
            <>
              <h2>Documents</h2>
              {!docs.length && <p>No documents here.</p>}
              {docs.map((d) => (
                <article key={d.id}>
                  <h2>{d.file_name}</h2>
                  <small>{d.extraction_status}</small>
                  <button
                    onClick={() =>
                      apiDownloadBlob(
                        base + "/documents/" + d.id + "/download",
                        d.file_name,
                      ).catch((e) => fail(e.message))
                    }
                  >
                    Download original
                  </button>
                  {staff && d.extraction_status === "extracted" ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const data = new FormData(e.currentTarget);
                        void save(base + "/documents/" + d.id + "/approve", {
                          content: data.get("content"),
                          is_shared_with_client: data.has("share"),
                        });
                      }}
                    >
                      <label>
                        Extracted text
                        <textarea
                          rows={9}
                          name="content"
                          defaultValue={d.extracted_text}
                          required
                          maxLength={20000}
                        />
                      </label>
                      {canPublish && <label>
                        <input type="checkbox" name="share" /> Share the
                        original file and verified text in the portal
                      </label>}
                      <label>
                        <input type="checkbox" required /> I verified this text
                        and approve retaining it.
                      </label>
                      <button>Approve and retain</button>
                    </form>
                  ) : (
                    <details>
                      <summary>Read verified text</summary>
                      <p>{d.extracted_text}</p>
                    </details>
                  )}
                </article>
              ))}
            </>
          )}
          {section === "Assistant" &&
            activity.ai_sessions?.map((a) => (
              <article key={a.id}>
                <small>{a.title} · Private history</small>
                {a.messages.map((m, i) => (
                  <div key={i}>
                    <h2>{m.query}</h2>
                    {m.source === "workspace_only" && (
                      <small>Using recent workspace records only.</small>
                    )}
                    <p>{m.answer}</p>
                    <details>
                      <summary>Sources ({m.evidence?.length || 0})</summary>
                      <EvidenceList items={m.evidence || []} />
                    </details>
                  </div>
                ))}
              </article>
            ))}
          {memory && staff && (
            <article>
              <h2>Memory evidence</h2>
              <button type="button" onClick={() => listMemories()}>
                List saved memories
              </button>
              {listing && (
                <div className="flex flex-wrap items-center gap-3">
                  <span>{listing.total} saved records</span>
                  {listing.offset > 0 && (
                    <button
                      type="button"
                      onClick={() => listMemories(listing.offset - 20)}
                    >
                      Previous records
                    </button>
                  )}
                  {listing.offset + 20 < listing.total && (
                    <button
                      type="button"
                      onClick={() => listMemories(listing.offset + 20)}
                    >
                      Next records
                    </button>
                  )}
                </div>
              )}
              <p>{answer}</p>
              <EvidenceList items={facts} />
              {!facts.length && <p>No retrieved facts.</p>}
              <Link href={"/interactions?client=" + id}>
                Record a correction in Interactions
              </Link>
            </article>
          )}
          {(portal || section === "Commitments") && (
            <>
              <h2>Commitments</h2>
              {tasks.map((t) => (
                <article key={t.id}>
                  <h2>{t.title}</h2>
                  <small>
                    {date(t.due_date) || "No due date"} · {t.status}
                  </small>
                  {staff && t.description && <p>{t.description}</p>}
                  {staff &&
                    t.requires_approval &&
                    t.status === "awaiting_approval" &&
                    activeWorkspace?.role === "owner" && (
                      <div className="flex gap-2">
                        {["approve", "reject"].map((decision) => (
                          <button
                            key={decision}
                            onClick={() =>
                              save(
                                base + "/commitments/" + t.id + "/approval",
                                { decision },
                              )
                            }
                          >
                            {decision}
                          </button>
                        ))}
                      </div>
                    )}
                  {staff && !t.requires_approval && (
                    <select
                      aria-label="Update status"
                      value={t.status}
                      onChange={(e) =>
                        save(
                          base +
                            "/commitments/" +
                            t.id +
                            "?status=" +
                            e.target.value,
                          {},
                          "PATCH",
                        )
                      }
                    >
                      {["pending", "in_progress", "completed", "cancelled"].map(
                        (x) => (
                          <option key={x}>{x}</option>
                        ),
                      )}
                    </select>
                  )}
                </article>
              ))}
              {!tasks.length && <p>No commitments here.</p>}
            </>
          )}
          {(portal || section === "Interactions" || memory) && (
            <>
              <h2>Interaction timeline</h2>
              {memory && (
                <label>
                  Search this page of saved records
                  <input
                    type="search"
                    value={search}
                    onChange={(e) => filter(e.target.value)}
                  />
                </label>
              )}
              {!notes.length && <p>No interactions yet.</p>}
              {notes
                .filter((n) =>
                  n.content.toLowerCase().includes(search.trim().toLowerCase()),
                )
                .map((n) => (
                  <article key={n.id}>
                    <small>
                      {date(n.occurred_at)} · {n.channel}{" "}
                      {staff && "· Saved in Supabase"}
                    </small>
                    <p>{n.content}</p>
                    {staff && n.hindsight_status === "failed" && (
                      <button onClick={() => save(base + "/retry/" + n.id, {})}>
                        Refresh memory metadata
                      </button>
                    )}
                  </article>
                ))}
            </>
          )}
          {(page > 0 ||
            Object.values(activity).some((rows) => rows.length === 50)) && (
            <div>
              <button
                disabled={!page}
                onClick={() => load(page - 1).catch((e) => fail(e.message))}
              >
                Newer
              </button>
              Activity page {page + 1}
              <button
                disabled={
                  !Object.values(activity).some((rows) => rows.length === 50)
                }
                onClick={() => load(page + 1).catch((e) => fail(e.message))}
              >
                Older
              </button>
            </div>
          )}
          {!!audit.length && (
            <article>
              <h2>Memory activity</h2>
              {audit.map((a) => (
                <small key={a.id}>
                  {date(a.created_at)} · {a.operation} · {a.status}
                </small>
              ))}
            </article>
          )}
        </fieldset>
      )}
    </>
  );
}
