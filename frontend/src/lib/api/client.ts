import { publicEnv } from "@/lib/env";

const PUBLIC_AUTH_PATHS = new Set([
  "/auth/login",
  "/auth/register",
  "/auth/password-recovery",
]);

export interface ApiAuthAdapter {
  getAccessToken: () => Promise<string | null> | string | null;
  refreshAccessToken: () => Promise<string | null>;
  getBusinessId: () => string | null;
  onUnauthorized?: () => void;
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly code?: string;
  readonly rawBody?: unknown;

  constructor(
    status: number,
    detail: string,
    options?: { code?: string; rawBody?: unknown }
  ) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = options?.code;
    this.rawBody = options?.rawBody;
  }
}

let activeAdapter: ApiAuthAdapter = {
  getAccessToken: () => null,
  refreshAccessToken: async () => null,
  getBusinessId: () => null,
};

let inFlightRefresh: Promise<string | null> | null = null;

export function configureApiAuthAdapter(adapter: ApiAuthAdapter): void {
  activeAdapter = adapter;
}

export function resetApiAuthAdapterForTests(): void {
  inFlightRefresh = null;
  activeAdapter = {
    getAccessToken: () => null,
    refreshAccessToken: async () => null,
    getBusinessId: () => null,
  };
}

function extractErrorDetail(status: number, body: unknown): string {
  if (body && typeof body === "object") {
    const record = body as Record<string, unknown>;
    if (typeof record.detail === "string" && record.detail.trim()) {
      return record.detail;
    }
    if (Array.isArray(record.detail) && record.detail.length > 0) {
      const messages = record.detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg?: unknown }).msg ?? "").trim();
          }
          return "";
        })
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
    if (typeof record.message === "string" && record.message.trim()) {
      return record.message;
    }
  }
  if (status === 422) {
    return "Check the required fields and try again.";
  }
  if (status === 401) {
    return "Your session has expired. Please sign in again.";
  }
  return `Request failed (${status})`;
}

async function refreshOnce(): Promise<string | null> {
  if (!inFlightRefresh) {
    inFlightRefresh = (async () => {
      try {
        return await activeAdapter.refreshAccessToken();
      } catch {
        return null;
      } finally {
        inFlightRefresh = null;
      }
    })();
  }
  return inFlightRefresh;
}

function shouldAttemptRefresh(path: string): boolean {
  const cleanPath = path.split("?")[0];
  return !PUBLIC_AUTH_PATHS.has(cleanPath);
}

async function executeWithRefresh(
  path: string,
  options: RequestInit,
  fetchImpl: typeof fetch
): Promise<Response> {
  const baseUrl = publicEnv.apiBaseUrl.replace(/\/+$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${baseUrl}${normalizedPath}`;
  // Keep the initiating workspace even if the user switches during token refresh.
  const businessId = activeAdapter.getBusinessId();

  async function runAttempt(tokenOverride?: string | null): Promise<Response> {
    const headers = new Headers(options.headers);
    if (
      !headers.has("Content-Type") &&
      options.body !== undefined &&
      options.body !== null &&
      !(typeof FormData !== "undefined" && options.body instanceof FormData)
    ) {
      headers.set("Content-Type", "application/json");
    }

    const token =
      tokenOverride !== undefined
        ? tokenOverride
        : await activeAdapter.getAccessToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    if (businessId && !headers.has("X-Business-Id")) {
      headers.set("X-Business-Id", businessId);
    }

    return fetchImpl(url, {
      ...options,
      headers,
      cache: options.cache ?? "no-store",
    });
  }

  let response: Response;
  try {
    response = await runAttempt();
  } catch (err) {
    throw new ApiError(
      0,
      err instanceof Error && err.message
        ? `Network error: ${err.message}`
        : "Unable to reach backend API"
    );
  }

  if (response.status === 401 && shouldAttemptRefresh(normalizedPath)) {
    const refreshedToken = await refreshOnce();
    if (refreshedToken) {
      try {
        const retryHeaders = new Headers(options.headers);
        retryHeaders.delete("Authorization");
        response = await fetchImpl(url, {
          ...options,
          headers: (() => {
            if (
              !retryHeaders.has("Content-Type") &&
              options.body !== undefined &&
              options.body !== null &&
              !(typeof FormData !== "undefined" && options.body instanceof FormData)
            ) {
              retryHeaders.set("Content-Type", "application/json");
            }
            retryHeaders.set("Authorization", `Bearer ${refreshedToken}`);
            if (businessId && !retryHeaders.has("X-Business-Id")) {
              retryHeaders.set("X-Business-Id", businessId);
            }
            return retryHeaders;
          })(),
          cache: options.cache ?? "no-store",
        });
      } catch (err) {
        throw new ApiError(
          0,
          err instanceof Error && err.message
            ? `Network error: ${err.message}`
            : "Unable to reach backend API"
        );
      }
    }

    if (response.status === 401) {
      activeAdapter.onUnauthorized?.();
    }
  }

  return response;
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      body = await response.json();
    } else {
      const text = await response.text();
      body = text ? { detail: text } : null;
    }
  } catch {
    body = null;
  }
  const code =
    body && typeof body === "object" && "code" in body
      ? String((body as { code?: unknown }).code ?? "") || undefined
      : undefined;
  return new ApiError(response.status, extractErrorDetail(response.status, body), {
    code,
    rawBody: body,
  });
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  fetchImpl: typeof fetch = fetch
): Promise<T> {
  const response = await executeWithRefresh(path, options, fetchImpl);
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function sanitizeDownloadFilename(rawName: string, fallback: string): string {
  const base = rawName
    .replace(/\\/g, "/")
    .split("/")
    .pop()
    ?.replace(/[\r\n\0"]/g, "")
    .replace(/[^A-Za-z0-9._-]+/g, "_")
    .replace(/^[._]+|[._]+$/g, "");
  return base || fallback;
}

export function parseContentDispositionFilename(
  headerValue: string | null,
  fallback: string
): string {
  if (!headerValue) return sanitizeDownloadFilename(fallback, "document");
  const utf8Match = headerValue.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return sanitizeDownloadFilename(decodeURIComponent(utf8Match[1]), fallback);
    } catch {
      return sanitizeDownloadFilename(utf8Match[1], fallback);
    }
  }
  const quotedMatch = headerValue.match(/filename="([^"]+)"/i);
  if (quotedMatch?.[1]) {
    return sanitizeDownloadFilename(quotedMatch[1], fallback);
  }
  const unquotedMatch = headerValue.match(/filename=([^;\s]+)/i);
  if (unquotedMatch?.[1]) {
    return sanitizeDownloadFilename(unquotedMatch[1], fallback);
  }
  return sanitizeDownloadFilename(fallback, "document");
}

export async function apiDownloadBlob(
  path: string,
  fallbackFilename: string,
  options: RequestInit = {},
  fetchImpl: typeof fetch = fetch
): Promise<{ blob: Blob; filename: string }> {
  const response = await executeWithRefresh(
    path,
    { ...options, method: options.method ?? "GET" },
    fetchImpl
  );
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  const blob = await response.blob();
  const filename = parseContentDispositionFilename(
    response.headers.get("content-disposition"),
    fallbackFilename
  );

  if (
    typeof window !== "undefined" &&
    typeof document !== "undefined" &&
    typeof URL.createObjectURL === "function"
  ) {
    const objectUrl = URL.createObjectURL(blob);
    try {
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = filename;
      anchor.rel = "noopener";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
  }

  return { blob, filename };
}
