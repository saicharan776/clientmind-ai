import { apiFetch } from "@/lib/api/client";
import type {
  ClientArchiveResponse,
  ClientCreateRequest,
  ClientResponse,
  ClientUpdateRequest,
  DashboardOverviewResponse,
} from "@/types/api";

function toOptionalTrimmed(value: string | null | undefined): string | null {
  if (!value) return null;
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

export interface ClientFormInput {
  name: string;
  companyName?: string | null;
  email?: string | null;
  phone?: string | null;
  industry?: string | null;
  notes?: string | null;
  status?: "active" | "inactive" | string;
}

export function sanitizeClientCreatePayload(
  input: ClientFormInput
): ClientCreateRequest {
  return {
    name: input.name.trim(),
    company_name: toOptionalTrimmed(input.companyName),
    email: toOptionalTrimmed(input.email),
    phone: toOptionalTrimmed(input.phone),
    industry: toOptionalTrimmed(input.industry),
    notes: toOptionalTrimmed(input.notes),
  };
}

export function sanitizeClientUpdatePayload(
  input: ClientFormInput
): ClientUpdateRequest {
  const status = input.status === "inactive" ? "inactive" : "active";
  return {
    ...sanitizeClientCreatePayload(input),
    status,
  };
}

export function filterLiveClients(
  clients: ClientResponse[],
  search: string,
  statusFilter: "all" | "active" | "inactive"
): ClientResponse[] {
  const query = search.trim().toLowerCase();
  return clients.filter((client) => {
    if (client.status === "archived") {
      return false;
    }
    if (statusFilter !== "all" && client.status !== statusFilter) {
      return false;
    }
    if (!query) return true;
    const haystack = [
      client.name,
      client.company_name ?? "",
      client.email ?? "",
      client.industry ?? "",
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(query);
  });
}

export async function fetchDashboardOverview(
  fetchImpl?: typeof fetch
): Promise<DashboardOverviewResponse> {
  return apiFetch<DashboardOverviewResponse>("/dashboard/overview", {}, fetchImpl);
}

export async function listClientsApi(
  fetchImpl?: typeof fetch
): Promise<ClientResponse[]> {
  return apiFetch<ClientResponse[]>("/clients", {}, fetchImpl);
}

export async function getClientApi(
  clientId: string,
  fetchImpl?: typeof fetch
): Promise<ClientResponse> {
  return apiFetch<ClientResponse>(`/clients/${clientId}`, {}, fetchImpl);
}

export async function createClientApi(
  input: ClientFormInput,
  fetchImpl?: typeof fetch
): Promise<ClientResponse> {
  return apiFetch<ClientResponse>(
    "/clients",
    {
      method: "POST",
      body: JSON.stringify(sanitizeClientCreatePayload(input)),
    },
    fetchImpl
  );
}

export async function updateClientApi(
  clientId: string,
  input: ClientFormInput,
  fetchImpl?: typeof fetch
): Promise<ClientResponse> {
  return apiFetch<ClientResponse>(
    `/clients/${clientId}`,
    {
      method: "PATCH",
      body: JSON.stringify(sanitizeClientUpdatePayload(input)),
    },
    fetchImpl
  );
}

export async function archiveClientApi(
  clientId: string,
  fetchImpl?: typeof fetch
): Promise<ClientArchiveResponse> {
  return apiFetch<ClientArchiveResponse>(
    `/clients/${clientId}`,
    { method: "DELETE" },
    fetchImpl
  );
}
