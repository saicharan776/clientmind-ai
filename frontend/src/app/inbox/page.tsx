"use client";

import React, { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Bell,
  CheckCheck,
  Download,
  Lock,
  MessageSquare,
  Paperclip,
  Plus,
  RefreshCw,
  Send,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { ApiError } from "@/lib/api/client";
import {
  createProjectChannelApi,
  downloadChannelAttachmentApi,
  fetchNotificationPreferencesApi,
  fetchNotificationsApi,
  listChannelMessagesApi,
  listProjectChannelsApi,
  markAllNotificationsReadApi,
  markChannelReadApi,
  markNotificationReadApi,
  sendChannelMessageApi,
  updateNotificationPreferencesApi,
  uploadChannelAttachmentApi,
} from "@/lib/api/communication";
import { listProjectsApi } from "@/lib/api/projects";
import type {
  ChannelAudience,
  ChannelResponse,
  MessageResponse,
  NotificationListResponse,
  NotificationPreferencesResponse,
  ProjectResponse,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";

export default function InboxPage() {
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const canBrowseChannels = ws?.role === "owner" || ws?.is_founder || ws?.access_kind !== "admin" ||
    Boolean(ws.capabilities?.includes("projects") && ws.capabilities.includes("messages"));
  const isClient = ws?.role === "client";

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [selectedProjId, setSelectedProjId] = useState("");
  const [channels, setChannels] = useState<ChannelResponse[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState("");
  const [messages, setMessages] = useState<MessageResponse[]>([]);
  const [notifications, setNotifications] = useState<NotificationListResponse | null>(null);
  const [prefs, setPrefs] = useState<NotificationPreferencesResponse | null>(null);

  const [newSubject, setNewSubject] = useState("");
  const [newAudience, setNewAudience] = useState<ChannelAudience>("client");
  const [msgBody, setMsgBody] = useState("");
  const [searchQ, setSearchQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadInbox = useCallback(async () => {
    if (!ws || auth.isDemoMode) return;
    setError(null);
    try {
      const [pList, notifData, prefData] = await Promise.all([
        canBrowseChannels ? listProjectsApi() : Promise.resolve([]),
        fetchNotificationsApi(),
        fetchNotificationPreferencesApi(),
      ]);
      setProjects(pList);
      setNotifications(notifData);
      setPrefs(prefData);
      const pid = selectedProjId || pList[0]?.id || "";
      if (pid && !selectedProjId) setSelectedProjId(pid);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load inbox");
    }
  }, [ws, auth.isDemoMode, selectedProjId, canBrowseChannels]);

  const loadChannels = useCallback(async () => {
    if (!selectedProjId || auth.isDemoMode) return;
    try {
      const chList = await listProjectChannelsApi(selectedProjId);
      setChannels(chList);
      if (chList.length > 0 && !chList.some((c) => c.id === selectedChannelId)) {
        setSelectedChannelId(chList[0].id);
      } else if (chList.length === 0) {
        setSelectedChannelId("");
        setMessages([]);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load channels");
    }
  }, [selectedProjId, selectedChannelId, auth.isDemoMode]);

  const loadMessages = useCallback(async () => {
    if (!selectedProjId || !selectedChannelId || auth.isDemoMode) return;
    try {
      const msgs = await listChannelMessagesApi(selectedProjId, selectedChannelId, searchQ);
      setMessages(msgs);
      const lastSeq = msgs.length > 0 ? msgs[msgs.length - 1].seq : 0;
      if (lastSeq > 0) {
        await markChannelReadApi(selectedProjId, selectedChannelId, lastSeq);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load messages");
    }
  }, [selectedProjId, selectedChannelId, searchQ, auth.isDemoMode]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  useEffect(() => {
    void loadChannels();
  }, [loadChannels]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  if (auth.isDemoMode) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
        Exit demo mode to access audience-isolated channels, attachments, and live notifications.
      </div>
    );
  }

  async function handleCreateChannel(e: FormEvent) {
    e.preventDefault();
    if (!selectedProjId || !newSubject.trim()) return;
    setError(null);
    try {
      const created = await createProjectChannelApi(
        selectedProjId,
        isClient ? "client" : newAudience,
        newSubject.trim()
      );
      setNewSubject("");
      await loadChannels();
      setSelectedChannelId(created.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create channel");
    }
  }

  async function handleSend(e: FormEvent) {
    e.preventDefault();
    if (!selectedProjId || !selectedChannelId || !msgBody.trim()) return;
    setError(null);
    try {
      await sendChannelMessageApi(selectedProjId, selectedChannelId, msgBody.trim());
      setMsgBody("");
      await loadMessages();
      await loadChannels();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to send message");
    }
  }

  async function handleUploadFile(seq: number, file: File | undefined) {
    if (!file || !selectedProjId || !selectedChannelId) return;
    setError(null);
    try {
      await uploadChannelAttachmentApi(selectedProjId, selectedChannelId, seq, file);
      setNotice(`Attached ${file.name}`);
      await loadMessages();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Attachment upload failed");
    }
  }

  async function handleDownload(attId: string, filename: string) {
    if (!selectedProjId) return;
    try {
      const { blob, filename: safeName } = await downloadChannelAttachmentApi(
        selectedProjId,
        attId,
        filename
      );
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = safeName;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to download attachment");
    }
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Project Communication &amp; Notifications
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Strict audience-separated internal &amp; client threads with private attachments and
            real-time notifications.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadInbox()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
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

      {canBrowseChannels ? <div className="grid gap-6 lg:grid-cols-3">
        {/* Channels Sidebar */}
        <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">Project</label>
            <select
              value={selectedProjId}
              onChange={(e) => setSelectedProjId(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium"
            >
              {projects.length === 0 ? (
                <option value="">No accessible projects</option>
              ) : (
                projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="space-y-2">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Channels ({channels.length})
            </h2>
            {channels.map((ch) => (
              <button
                key={ch.id}
                type="button"
                onClick={() => setSelectedChannelId(ch.id)}
                className={`flex w-full items-center justify-between rounded-xl border px-3 py-2.5 text-left text-xs ${
                  ch.id === selectedChannelId
                    ? "border-indigo-500 bg-indigo-50 font-semibold text-indigo-900"
                    : "border-slate-200 text-slate-700 hover:bg-slate-50"
                }`}
              >
                <span className="flex items-center gap-1.5 truncate">
                  {ch.audience === "internal" ? (
                    <Lock className="h-3.5 w-3.5 text-amber-600" />
                  ) : (
                    <MessageSquare className="h-3.5 w-3.5 text-sky-600" />
                  )}
                  {ch.subject}
                </span>
                <Badge variant={ch.audience === "internal" ? "amber" : "sky"}>
                  {ch.audience}
                  {ch.unread_count > 0 ? ` · ${ch.unread_count}` : ""}
                </Badge>
              </button>
            ))}
          </div>

          {selectedProjId ? (
            <form onSubmit={handleCreateChannel} className="space-y-2 border-t border-slate-100 pt-3">
              <input
                required
                value={newSubject}
                onChange={(e) => setNewSubject(e.target.value)}
                placeholder="New channel subject..."
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
              />
              {!isClient ? (
                <select
                  value={newAudience}
                  onChange={(e) => setNewAudience(e.target.value as ChannelAudience)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                >
                  <option value="client">Client-facing channel</option>
                  <option value="internal">Internal staff-only channel</option>
                </select>
              ) : null}
              <button
                type="submit"
                className="inline-flex w-full items-center justify-center gap-1 rounded-xl bg-slate-900 py-2 text-xs font-semibold text-white"
              >
                <Plus className="h-3.5 w-3.5" /> Create Channel
              </button>
            </form>
          ) : null}
        </section>

        {/* Thread & Composer */}
        <section className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
          <div>
            <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <h2 className="text-sm font-semibold text-slate-900">Conversation Stream</h2>
              <input
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
                placeholder="Search visible messages..."
                className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs"
              />
            </div>

            <div className="mt-4 max-h-96 space-y-3 overflow-y-auto">
              {messages.length === 0 ? (
                <p className="text-xs text-slate-500">Select or start a channel conversation.</p>
              ) : (
                messages.map((m) => (
                  <div key={m.seq} className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-900">
                        {m.author_name ?? m.author}
                      </span>
                      <label className="inline-flex cursor-pointer items-center gap-1 text-[11px] font-medium text-indigo-600 hover:underline">
                        <Paperclip className="h-3 w-3" />
                        Attach
                        <input
                          type="file"
                          className="sr-only"
                          accept=".pdf,.docx,.txt"
                          onChange={(e) => void handleUploadFile(m.seq, e.target.files?.[0])}
                        />
                      </label>
                    </div>
                    <p className="mt-1 text-slate-700">{m.body}</p>
                    {m.attachments.length > 0 ? (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {m.attachments.map((att) => (
                          <button
                            key={att.id}
                            type="button"
                            onClick={() => void handleDownload(att.id, att.file_name)}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                          >
                            <Download className="h-3 w-3" />
                            {att.file_name}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ))
              )}
            </div>
          </div>

          {selectedChannelId ? (
            <form onSubmit={handleSend} className="mt-4 flex gap-2 border-t border-slate-100 pt-3">
              <input
                required
                value={msgBody}
                onChange={(e) => setMsgBody(e.target.value)}
                placeholder="Write a message..."
                className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-xs"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
              >
                <Send className="h-3.5 w-3.5" /> Send
              </button>
            </form>
          ) : null}
        </section>
      </div> : <p role="status">Browsing project channels requires both projects and messages access.</p>}

      {/* Notifications Center & Preferences */}
      <div className="grid gap-6 lg:grid-cols-3">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Bell className="h-4 w-4 text-indigo-600" />
              Notifications ({notifications?.unread_count ?? 0} unread)
            </h2>
            <button
              type="button"
              onClick={() => void markAllNotificationsReadApi().then(loadInbox)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-700"
            >
              <CheckCheck className="h-3.5 w-3.5" /> Mark all read
            </button>
          </div>
          <div className="mt-3 space-y-2">
            {!notifications || notifications.items.length === 0 ? (
              <p className="text-xs text-slate-500">All caught up.</p>
            ) : (
              notifications.items.map((n) => (
                <div
                  key={n.id}
                  className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-xs ${
                    n.is_read ? "border-slate-100 bg-white" : "border-indigo-200 bg-indigo-50/50"
                  }`}
                >
                  <div>
                    <p className="font-semibold text-slate-900">{n.title}</p>
                    <p className="text-slate-600">{n.message}</p>
                  </div>
                  {!n.is_read ? (
                    <button
                      type="button"
                      onClick={() => void markNotificationReadApi(n.id).then(loadInbox)}
                      className="font-semibold text-indigo-700 hover:underline"
                    >
                      Mark read
                    </button>
                  ) : null}
                </div>
              ))
            )}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">Notification Preferences</h2>
          {prefs ? (
            <div className="mt-3 space-y-3 text-xs">
              <label className="flex items-center justify-between">
                <span>In-app notifications</span>
                <input
                  type="checkbox"
                  checked={prefs.in_app_enabled}
                  onChange={(e) =>
                    void updateNotificationPreferencesApi({
                      email_enabled: prefs.email_enabled,
                      in_app_enabled: e.target.checked,
                      digest_mode: prefs.digest_mode,
                    }).then(setPrefs)
                  }
                />
              </label>
              <label className="flex items-center justify-between">
                <span>Email alerts</span>
                <input
                  type="checkbox"
                  checked={prefs.email_enabled}
                  onChange={(e) =>
                    void updateNotificationPreferencesApi({
                      email_enabled: e.target.checked,
                      in_app_enabled: prefs.in_app_enabled,
                      digest_mode: prefs.digest_mode,
                    }).then(setPrefs)
                  }
                />
              </label>
              <div>
                <label className="mb-1 block font-medium text-slate-600">Digest cadence</label>
                <select
                  value={prefs.digest_mode}
                  onChange={(e) =>
                    void updateNotificationPreferencesApi({
                      email_enabled: prefs.email_enabled,
                      in_app_enabled: prefs.in_app_enabled,
                      digest_mode: e.target.value as "immediate" | "daily" | "off",
                    }).then(setPrefs)
                  }
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                >
                  <option value="immediate">Immediate</option>
                  <option value="daily">Daily digest</option>
                  <option value="off">Off</option>
                </select>
              </div>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
