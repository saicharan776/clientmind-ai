"use client";

import Link from "next/link";
import React, { FormEvent, useState } from "react";
import {
  Brain,
  CheckCircle2,
  Globe,
  MessageSquarePlus,
  Search,
  Send,
} from "lucide-react";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { formatUtcDateTime } from "@/lib/format";
import { InteractionChannel, MemoryCategory } from "@/types/domain";

const CHANNELS: Array<{ id: "all" | InteractionChannel; label: string }> = [
  { id: "all", label: "All Channels" },
  { id: "meeting", label: "Meeting Notes" },
  { id: "whatsapp", label: "WhatsApp" },
  { id: "email", label: "Email" },
  { id: "call", label: "Call" },
  { id: "feedback", label: "Feedback" },
  { id: "requirement", label: "Requirements" },
  { id: "portal", label: "Client Portal" },
];

export function InteractionsView() {
  const {
    visibleClients,
    visibleInteractions,
    activeRole,
    logInteraction,
  } = useClientMind();

  const [selectedClientId, setSelectedClientId] = useState(
    visibleClients[0]?.id ?? ""
  );
  const [channelFilter, setChannelFilter] = useState<"all" | InteractionChannel>("all");
  const [search, setSearch] = useState("");

  // Composer state
  const [formClientId, setFormClientId] = useState(visibleClients[0]?.id ?? "");
  const [channel, setChannel] = useState<InteractionChannel>(
    activeRole === "client" ? "portal" : "meeting"
  );
  const [category, setCategory] = useState<MemoryCategory>("preference");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [shareWithClient, setShareWithClient] = useState(activeRole === "client");

  const activeClientId =
    visibleClients.some((c) => c.id === formClientId)
      ? formClientId
      : visibleClients[0]?.id ?? "";

  const filtered = visibleInteractions.filter((item) => {
    const matchesChannel = channelFilter === "all" || item.channel === channelFilter;
    const matchesClient =
      selectedClientId === "all" || !selectedClientId || item.clientId === selectedClientId;
    const matchesSearch =
      !search ||
      `${item.title} ${item.content} ${item.category}`
        .toLowerCase()
        .includes(search.toLowerCase());
    return matchesChannel && matchesClient && matchesSearch;
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!activeClientId || !content.trim()) return;
    logInteraction({
      clientId: activeClientId,
      channel: activeRole === "client" ? "portal" : channel,
      category,
      title: title.trim() || `${category} update`,
      content,
      isSharedWithClient: activeRole === "client" ? true : shareWithClient,
    });
    setTitle("");
    setContent("");
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Interactions &amp; Memory Capture
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Capture meeting notes, client conversations, feedback, and requirements—each entry is
            saved in local demo memory with full provenance.
          </p>
        </div>
        {activeRole !== "client" ? (
          <Link
            href="/documents"
            className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
          >
            Upload PDF / DOCX / TXT →
          </Link>
        ) : null}
      </header>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Interaction Composer */}
        <form
          onSubmit={handleSubmit}
          className="h-fit space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs lg:sticky lg:top-24"
        >
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <MessageSquarePlus className="h-4 w-4 text-indigo-600" />
              Log Interaction
            </h2>
            <Badge variant="teal">Auto-Retain</Badge>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">Client</label>
            <select
              value={activeClientId}
              onChange={(e) => setFormClientId(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            >
              {visibleClients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.companyName})
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Channel</label>
              <select
                value={activeRole === "client" ? "portal" : channel}
                disabled={activeRole === "client"}
                onChange={(e) => setChannel(e.target.value as InteractionChannel)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
              >
                <option value="meeting">Meeting Notes</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="email">Email</option>
                <option value="call">Phone / Video Call</option>
                <option value="feedback">Client Feedback</option>
                <option value="requirement">Requirement</option>
                <option value="notes">Internal Notes</option>
                <option value="portal">Client Portal</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Memory Category
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as MemoryCategory)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
              >
                <option value="preference">Preference</option>
                <option value="budget">Budget</option>
                <option value="requirement">Requirement</option>
                <option value="decision">Decision</option>
                <option value="complaint">Complaint</option>
                <option value="feedback">Feedback</option>
                <option value="commitment">Commitment</option>
                <option value="opportunity">Opportunity</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">Summary Title</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Design preference shift review"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Interaction Details *
            </label>
            <textarea
              rows={5}
              required
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Example: Client said they want a more professional appearance instead of minimal designs, while keeping the ₹25,000 budget."
              className="mt-1 w-full rounded-xl border border-slate-200 p-3 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {activeRole !== "client" ? (
            <label className="flex items-center gap-2 rounded-xl bg-slate-50 p-3 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={shareWithClient}
                onChange={(e) => setShareWithClient(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600"
              />
              <span>Visible in Client Portal (explicit approval)</span>
            </label>
          ) : null}

          {activeClientId ? (
            <p className="rounded-xl border border-indigo-100 bg-indigo-50/60 px-3 py-2 text-[11px] font-medium text-indigo-900">
              Target client:{" "}
              <strong>
                {visibleClients.find((c) => c.id === activeClientId)?.name}
              </strong>{" "}
              ({visibleClients.find((c) => c.id === activeClientId)?.companyName})
            </p>
          ) : null}

          <button
            type="submit"
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-xs font-semibold text-white shadow-sm hover:opacity-95"
          >
            <Send className="h-3.5 w-3.5" />
            Save to Local Memory
          </button>
        </form>

        {/* Timeline Column */}
        <div className="space-y-4 lg:col-span-2">
          <div className="space-y-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-xs">
            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="relative flex-1">
                <Search className="absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search interactions..."
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pr-3 pl-9 text-xs focus:border-indigo-500 focus:bg-white focus:outline-none"
                />
              </div>
              <select
                value={selectedClientId}
                onChange={(e) => setSelectedClientId(e.target.value)}
                className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium"
              >
                <option value="all">All Visible Clients</option>
                {visibleClients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {CHANNELS.map((ch) => (
                <button
                  key={ch.id}
                  type="button"
                  onClick={() => setChannelFilter(ch.id)}
                  className={`rounded-full px-3 py-1 text-[11px] font-semibold transition-colors ${
                    channelFilter === ch.id
                      ? "bg-slate-900 text-white"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {ch.label}
                </button>
              ))}
            </div>
          </div>

          {filtered.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
              No interactions match your filters.
            </div>
          ) : (
            filtered.map((item) => {
              const client = visibleClients.find((c) => c.id === item.clientId);
              return (
                <article
                  key={item.id}
                  className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs transition-shadow hover:shadow-md"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          href={activeRole === "client" ? "/portal" : `/clients/${item.clientId}`}
                          className="text-sm font-bold text-indigo-700 hover:underline"
                        >
                          {client?.name ?? "Client"}
                        </Link>
                        <Badge variant="indigo">{item.channel}</Badge>
                        <Badge variant="violet">{item.category}</Badge>
                        {item.isSharedWithClient ? (
                          <Badge variant="sky">
                            <Globe className="h-3 w-3" />
                            Portal Shared
                          </Badge>
                        ) : null}
                      </div>
                      <h3 className="mt-1.5 text-base font-semibold text-slate-900">
                        {item.title}
                      </h3>
                    </div>

                    <Badge variant="emerald">
                      <CheckCircle2 className="h-3 w-3" />
                      {item.hindsightStatus}
                    </Badge>
                  </div>

                  <p className="mt-3 text-sm leading-relaxed text-slate-700">
                    {item.content}
                  </p>

                  {item.extractedSummary.length > 0 ? (
                    <div className="mt-4 rounded-xl border border-teal-100 bg-teal-50/50 p-3">
                      <p className="flex items-center gap-1.5 text-[11px] font-semibold text-teal-800">
                        <Brain className="h-3.5 w-3.5" />
                        Extracted Memory Takeaways
                      </p>
                      <ul className="mt-1.5 space-y-1 text-xs text-slate-700">
                        {item.extractedSummary.map((line, i) => (
                          <li key={i}>• {line}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  <div className="mt-4 flex flex-wrap items-center justify-between text-[11px] text-slate-400">
                    <span>
                      Recorded by {item.createdByName} · {formatUtcDateTime(item.occurredAt)}
                    </span>
                    <span className="font-mono">
                      {item.id} · {item.hindsightOperationId}
                    </span>
                  </div>
                </article>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
