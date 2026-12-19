import { apiFetch } from "@/lib/api/client";
import type {
  AdminCapability,
  AssignmentCreateRequest,
  AssignmentResponse,
  BusinessMemberResponse,
  ConnectionDecisionRequest,
  ConnectionRequestCreate,
  ConnectionRequestResponse,
  EmployeeProfileResponse,
  EmployeeSpecialty,
  InvitationCreateRequest,
  InvitationResponse,
} from "@/types/api";

function bizHeaders(businessId: string): Record<string, string> {
  return { "X-Business-Id": businessId };
}

export function listTeamMembers(businessId: string): Promise<BusinessMemberResponse[]> {
  return apiFetch<BusinessMemberResponse[]>("/businesses/current/members", {
    method: "GET",
    headers: bizHeaders(businessId),
  });
}

export function listTeamInvitations(
  businessId: string,
  statusFilter?: "pending" | "accepted" | "revoked" | "expired"
): Promise<InvitationResponse[]> {
  const qs = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
  return apiFetch<InvitationResponse[]>(`/businesses/current/invitations${qs}`, {
    method: "GET",
    headers: bizHeaders(businessId),
  });
}

export function createTeamInvitation(
  businessId: string,
  payload: InvitationCreateRequest,
  sendEmail = false
): Promise<InvitationResponse> {
  const path = sendEmail
    ? "/businesses/current/invitations/email"
    : "/businesses/current/invitations";
  return apiFetch<InvitationResponse>(path, {
    method: "POST",
    headers: bizHeaders(businessId),
    body: JSON.stringify(payload),
  });
}

export function revokeTeamInvitation(
  businessId: string,
  invitationId: string
): Promise<InvitationResponse> {
  return apiFetch<InvitationResponse>(
    `/businesses/current/invitations/${encodeURIComponent(invitationId)}/revoke`,
    { method: "POST", headers: bizHeaders(businessId) }
  );
}

export function setAdminGrants(
  businessId: string,
  userId: string,
  capabilities: AdminCapability[]
): Promise<BusinessMemberResponse> {
  return apiFetch<BusinessMemberResponse>(
    `/businesses/current/admins/${encodeURIComponent(userId)}/grants`,
    {
      method: "PUT",
      headers: bizHeaders(businessId),
      body: JSON.stringify({ capabilities }),
    }
  );
}

export function revokeAdminAccess(
  businessId: string,
  userId: string
): Promise<BusinessMemberResponse> {
  return apiFetch<BusinessMemberResponse>(
    `/businesses/current/admins/${encodeURIComponent(userId)}`,
    { method: "DELETE", headers: bizHeaders(businessId) }
  );
}

export function updateMemberSpecialty(
  businessId: string,
  userId: string,
  job: EmployeeSpecialty
): Promise<BusinessMemberResponse> {
  return apiFetch<BusinessMemberResponse>(
    `/businesses/current/members/${encodeURIComponent(userId)}/specialty`,
    {
      method: "PATCH",
      headers: bizHeaders(businessId),
      body: JSON.stringify({ job }),
    }
  );
}

export function setMemberHold(
  businessId: string,
  userId: string,
  held: boolean,
  reason: string
): Promise<BusinessMemberResponse> {
  return apiFetch<BusinessMemberResponse>(
    `/businesses/current/members/${encodeURIComponent(userId)}/hold`,
    {
      method: "POST",
      headers: bizHeaders(businessId),
      body: JSON.stringify({ held, reason }),
    }
  );
}

export function assignEmployeeClient(
  businessId: string,
  payload: AssignmentCreateRequest
): Promise<AssignmentResponse> {
  return apiFetch<AssignmentResponse>("/businesses/current/assignments", {
    method: "POST",
    headers: bizHeaders(businessId),
    body: JSON.stringify(payload),
  });
}

export function unassignEmployeeClient(
  businessId: string,
  clientId: string,
  userId: string
): Promise<void> {
  return apiFetch<void>(
    `/businesses/current/assignments/${encodeURIComponent(clientId)}/${encodeURIComponent(userId)}`,
    { method: "DELETE", headers: bizHeaders(businessId) }
  );
}

export function listEmployeeProfiles(businessId: string): Promise<EmployeeProfileResponse[]> {
  return apiFetch<EmployeeProfileResponse[]>("/businesses/current/employees", {
    method: "GET",
    headers: bizHeaders(businessId),
  });
}

export function getEmployeeProfile(
  businessId: string,
  userId: string
): Promise<EmployeeProfileResponse> {
  return apiFetch<EmployeeProfileResponse>(
    `/businesses/current/employees/${encodeURIComponent(userId)}`,
    { method: "GET", headers: bizHeaders(businessId) }
  );
}

export function listBusinessRequests(
  businessId: string,
  state?: "pending" | "approved" | "rejected" | "withdrawn"
): Promise<ConnectionRequestResponse[]> {
  const qs = state ? `?state=${encodeURIComponent(state)}` : "";
  return apiFetch<ConnectionRequestResponse[]>(`/businesses/current/requests${qs}`, {
    method: "GET",
    headers: bizHeaders(businessId),
  });
}

export function decideBusinessRequest(
  businessId: string,
  requestId: string,
  payload: ConnectionDecisionRequest
): Promise<ConnectionRequestResponse> {
  return apiFetch<ConnectionRequestResponse>(
    `/businesses/current/requests/${encodeURIComponent(requestId)}/decision`,
    {
      method: "POST",
      headers: bizHeaders(businessId),
      body: JSON.stringify(payload),
    }
  );
}

export function submitConnectionRequest(
  payload: ConnectionRequestCreate
): Promise<ConnectionRequestResponse> {
  return apiFetch<ConnectionRequestResponse>("/connections", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listMyConnectionRequests(): Promise<ConnectionRequestResponse[]> {
  return apiFetch<ConnectionRequestResponse[]>("/connections/mine", { method: "GET" });
}

export function withdrawConnectionRequest(
  requestId: string
): Promise<ConnectionRequestResponse> {
  return apiFetch<ConnectionRequestResponse>(
    `/connections/${encodeURIComponent(requestId)}/withdraw`,
    { method: "POST" }
  );
}
