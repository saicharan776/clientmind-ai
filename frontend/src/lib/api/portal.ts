import { apiFetch } from "@/lib/api/client";
import type {
  AuthSessionResponse,
  ClientPortalFeedbackRequest,
  ClientPortalInteractionSummary,
  ClientPortalOverviewResponse,
  MemberRegisterRequest,
} from "@/types/api";

export function fetchPortalOverview(
  fetchImpl?: typeof fetch
): Promise<ClientPortalOverviewResponse> {
  return apiFetch<ClientPortalOverviewResponse>("/portal/overview", { method: "GET" }, fetchImpl);
}

export function submitPortalFeedback(
  payload: ClientPortalFeedbackRequest,
  fetchImpl?: typeof fetch
): Promise<ClientPortalInteractionSummary> {
  return apiFetch<ClientPortalInteractionSummary>(
    "/portal/feedback",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    fetchImpl
  );
}

export function registerMemberAccount(
  payload: MemberRegisterRequest,
  fetchImpl?: typeof fetch
): Promise<AuthSessionResponse> {
  return apiFetch<AuthSessionResponse>(
    "/auth/register-member",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    fetchImpl
  );
}
