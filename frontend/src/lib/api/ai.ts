import { apiFetch } from "@/lib/api/client";
import type { AiProviderStatusResponse, ScopedAiAskResponse } from "@/types/api";

export function getAiStatusApi(fetchImpl?: typeof fetch): Promise<AiProviderStatusResponse> {
  return apiFetch<AiProviderStatusResponse>("/ai/status", { method: "GET" }, fetchImpl);
}

export function askScopedAiApi(
  payload: {
    query: string;
    project_id?: string | null;
    client_id?: string | null;
    mode?: "Answer" | "Summary" | "Draft" | "RiskReview";
  },
  fetchImpl?: typeof fetch
): Promise<ScopedAiAskResponse> {
  return apiFetch<ScopedAiAskResponse>(
    "/ai/ask",
    { method: "POST", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export function askPlatformCeoAiApi(
  query: string,
  fetchImpl?: typeof fetch
): Promise<ScopedAiAskResponse> {
  return apiFetch<ScopedAiAskResponse>(
    "/platform/ai/ask",
    { method: "POST", body: JSON.stringify({ query, mode: "RiskReview" }) },
    fetchImpl
  );
}
