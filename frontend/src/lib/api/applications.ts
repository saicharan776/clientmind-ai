import { apiFetch } from "@/lib/api/client";
import type {
  CompanyApplicationCreateRequest,
  CompanyApplicationResponse,
  WorkspaceMembershipApi,
} from "@/types/api";

export async function submitCompanyApplication(
  payload: CompanyApplicationCreateRequest,
  fetchImpl?: typeof fetch
): Promise<CompanyApplicationResponse> {
  return apiFetch<CompanyApplicationResponse>(
    "/applications/companies",
    { method: "POST", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export async function listMyApplications(
  fetchImpl?: typeof fetch
): Promise<CompanyApplicationResponse[]> {
  return apiFetch<CompanyApplicationResponse[]>("/applications/mine", {}, fetchImpl);
}

export async function withdrawMyApplication(
  applicationId: string,
  fetchImpl?: typeof fetch
): Promise<CompanyApplicationResponse> {
  return apiFetch<CompanyApplicationResponse>(
    `/applications/${applicationId}/withdraw`,
    { method: "POST" },
    fetchImpl
  );
}

export async function acceptCompanyActivation(
  token: string,
  fetchImpl?: typeof fetch
): Promise<WorkspaceMembershipApi> {
  return apiFetch<WorkspaceMembershipApi>(
    "/activations/accept",
    { method: "POST", body: JSON.stringify({ token: token.trim() }) },
    fetchImpl
  );
}
