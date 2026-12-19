import { apiFetch } from "@/lib/api/client";
import type {
  ActivationActionResponse,
  ApplicationState,
  CompanyApplicationResponse,
  PlatformAnalyticsResponse,
  PlatformCompanySummary,
  PlatformEventResponse,
  PlatformInsightsResponse,
  PlatformOverviewResponse,
  PlatformProjectSummary,
  PlatformSessionResponse,
  PlatformSettingsResponse,
  PlatformUserSummary,
} from "@/types/api";

export async function getPlatformSession(
  fetchImpl?: typeof fetch
): Promise<PlatformSessionResponse> {
  return apiFetch<PlatformSessionResponse>("/platform/session", {}, fetchImpl);
}

export async function getPlatformOverview(
  fetchImpl?: typeof fetch
): Promise<PlatformOverviewResponse> {
  return apiFetch<PlatformOverviewResponse>("/platform/overview", {}, fetchImpl);
}

export async function listPlatformCompanies(
  state?: "activation_pending" | "active" | "suspended",
  fetchImpl?: typeof fetch
): Promise<PlatformCompanySummary[]> {
  const qs = state ? `?state=${encodeURIComponent(state)}` : "";
  return apiFetch<PlatformCompanySummary[]>(`/platform/companies${qs}`, {}, fetchImpl);
}

export async function updatePlatformCompanyState(
  businessId: string,
  state: "active" | "suspended",
  reason: string,
  fetchImpl?: typeof fetch
): Promise<PlatformCompanySummary> {
  return apiFetch<PlatformCompanySummary>(
    `/platform/companies/${businessId}/state`,
    {
      method: "POST",
      body: JSON.stringify({ state, reason }),
    },
    fetchImpl
  );
}

export async function listPlatformUsers(
  fetchImpl?: typeof fetch
): Promise<PlatformUserSummary[]> {
  return apiFetch<PlatformUserSummary[]>("/platform/users", {}, fetchImpl);
}

export async function updatePlatformUserState(
  userId: string,
  state: "active" | "suspended",
  reason: string,
  fetchImpl?: typeof fetch
): Promise<PlatformUserSummary> {
  return apiFetch<PlatformUserSummary>(
    `/platform/users/${userId}/state`,
    {
      method: "POST",
      body: JSON.stringify({ state, reason }),
    },
    fetchImpl
  );
}

export async function listPlatformProjects(
  fetchImpl?: typeof fetch
): Promise<PlatformProjectSummary[]> {
  return apiFetch<PlatformProjectSummary[]>("/platform/projects", {}, fetchImpl);
}

export async function getPlatformAnalytics(
  fetchImpl?: typeof fetch
): Promise<PlatformAnalyticsResponse> {
  return apiFetch<PlatformAnalyticsResponse>("/platform/analytics", {}, fetchImpl);
}

export async function getPlatformInsights(
  fetchImpl?: typeof fetch
): Promise<PlatformInsightsResponse> {
  return apiFetch<PlatformInsightsResponse>("/platform/insights", {}, fetchImpl);
}

export async function listPlatformAudit(
  result?: "allowed" | "denied" | "failed",
  fetchImpl?: typeof fetch
): Promise<PlatformEventResponse[]> {
  const qs = result ? `?result=${encodeURIComponent(result)}` : "";
  return apiFetch<PlatformEventResponse[]>(`/platform/audit${qs}`, {}, fetchImpl);
}

export async function getPlatformSettings(
  fetchImpl?: typeof fetch
): Promise<PlatformSettingsResponse> {
  return apiFetch<PlatformSettingsResponse>("/platform/settings", {}, fetchImpl);
}

export async function listPlatformApplications(
  state?: ApplicationState,
  fetchImpl?: typeof fetch
): Promise<CompanyApplicationResponse[]> {
  const qs = state ? `?state=${encodeURIComponent(state)}` : "";
  return apiFetch<CompanyApplicationResponse[]>(`/platform/applications${qs}`, {}, fetchImpl);
}

export async function decidePlatformApplication(
  applicationId: string,
  decision: "approve" | "reject",
  reason?: string,
  fetchImpl?: typeof fetch
): Promise<CompanyApplicationResponse> {
  return apiFetch<CompanyApplicationResponse>(
    `/platform/applications/${applicationId}/decision`,
    {
      method: "POST",
      body: JSON.stringify({ decision, reason: reason?.trim() || null }),
    },
    fetchImpl
  );
}

export async function resendCompanyActivation(
  businessId: string,
  fetchImpl?: typeof fetch
): Promise<ActivationActionResponse> {
  return apiFetch<ActivationActionResponse>(
    `/platform/companies/${businessId}/activation/resend`,
    { method: "POST" },
    fetchImpl
  );
}

export async function revokeCompanyActivation(
  businessId: string,
  fetchImpl?: typeof fetch
): Promise<ActivationActionResponse> {
  return apiFetch<ActivationActionResponse>(
    `/platform/companies/${businessId}/activation/revoke`,
    { method: "POST" },
    fetchImpl
  );
}
