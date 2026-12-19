import { apiDownloadBlob, apiFetch } from "@/lib/api/client";
import type {
  AttachmentResponse,
  ChannelAudience,
  ChannelResponse,
  MessageResponse,
  NotificationListResponse,
  NotificationPreferencesResponse,
  NotificationResponse,
} from "@/types/api";

export function listProjectChannelsApi(
  projectId: string,
  fetchImpl?: typeof fetch
): Promise<ChannelResponse[]> {
  return apiFetch<ChannelResponse[]>(
    `/projects/${encodeURIComponent(projectId)}/channels`,
    { method: "GET" },
    fetchImpl
  );
}

export function createProjectChannelApi(
  projectId: string,
  audience: ChannelAudience,
  subject: string,
  fetchImpl?: typeof fetch
): Promise<ChannelResponse> {
  return apiFetch<ChannelResponse>(
    `/projects/${encodeURIComponent(projectId)}/channels`,
    { method: "POST", body: JSON.stringify({ audience, subject }) },
    fetchImpl
  );
}

export function listChannelMessagesApi(
  projectId: string,
  channelId: string,
  query?: string,
  fetchImpl?: typeof fetch
): Promise<MessageResponse[]> {
  const qs = query?.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
  return apiFetch<MessageResponse[]>(
    `/projects/${encodeURIComponent(projectId)}/channels/${encodeURIComponent(channelId)}/messages${qs}`,
    { method: "GET" },
    fetchImpl
  );
}

export function sendChannelMessageApi(
  projectId: string,
  channelId: string,
  body: string,
  requestKey?: string,
  fetchImpl?: typeof fetch
): Promise<MessageResponse> {
  return apiFetch<MessageResponse>(
    `/projects/${encodeURIComponent(projectId)}/channels/${encodeURIComponent(channelId)}/messages`,
    {
      method: "POST",
      body: JSON.stringify({
        body,
        ...(requestKey ? { request_key: requestKey } : {}),
      }),
    },
    fetchImpl
  );
}

export function markChannelReadApi(
  projectId: string,
  channelId: string,
  lastSeq: number,
  fetchImpl?: typeof fetch
): Promise<void> {
  return apiFetch<void>(
    `/projects/${encodeURIComponent(projectId)}/channels/${encodeURIComponent(channelId)}/read`,
    { method: "POST", body: JSON.stringify({ last_seq: lastSeq }) },
    fetchImpl
  );
}

export function uploadChannelAttachmentApi(
  projectId: string,
  channelId: string,
  seq: number,
  file: File,
  fetchImpl?: typeof fetch
): Promise<AttachmentResponse> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch<AttachmentResponse>(
    `/projects/${encodeURIComponent(projectId)}/channels/${encodeURIComponent(channelId)}/messages/${seq}/attachments`,
    { method: "POST", body: form },
    fetchImpl
  );
}

export function downloadChannelAttachmentApi(
  projectId: string,
  attachmentId: string,
  fallbackName: string,
  fetchImpl?: typeof fetch
): Promise<{ blob: Blob; filename: string }> {
  return apiDownloadBlob(
    `/projects/${encodeURIComponent(projectId)}/attachments/${encodeURIComponent(attachmentId)}/download`,
    fallbackName,
    {},
    fetchImpl
  );
}

export function fetchNotificationsApi(
  fetchImpl?: typeof fetch
): Promise<NotificationListResponse> {
  return apiFetch<NotificationListResponse>("/notifications", { method: "GET" }, fetchImpl);
}

export function markNotificationReadApi(
  notificationId: string,
  fetchImpl?: typeof fetch
): Promise<NotificationResponse> {
  return apiFetch<NotificationResponse>(
    `/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: "POST" },
    fetchImpl
  );
}

export function markAllNotificationsReadApi(
  fetchImpl?: typeof fetch
): Promise<{ updated: number }> {
  return apiFetch<{ updated: number }>("/notifications/read-all", { method: "POST" }, fetchImpl);
}

export function fetchNotificationPreferencesApi(
  fetchImpl?: typeof fetch
): Promise<NotificationPreferencesResponse> {
  return apiFetch<NotificationPreferencesResponse>(
    "/notifications/preferences",
    { method: "GET" },
    fetchImpl
  );
}

export function updateNotificationPreferencesApi(
  payload: {
    email_enabled: boolean;
    in_app_enabled: boolean;
    digest_mode: "immediate" | "daily" | "off";
  },
  fetchImpl?: typeof fetch
): Promise<NotificationPreferencesResponse> {
  return apiFetch<NotificationPreferencesResponse>(
    "/notifications/preferences",
    { method: "PUT", body: JSON.stringify(payload) },
    fetchImpl
  );
}
