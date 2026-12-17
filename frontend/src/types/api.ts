export type BusinessRole = "owner" | "employee" | "client";
export type BankStatus = "pending" | "ready" | "failed";
export type MemberStatus = "active" | "suspended";
export type ClientStatusApi = "active" | "inactive" | "archived";

export interface UserProfileApi {
  id: string;
  email: string;
  full_name: string;
  avatar_url: string | null;
}

export interface WorkspaceMembershipApi {
  business_id: string;
  business_name: string;
  business_slug: string;
  hindsight_bank_id: string;
  bank_status: BankStatus;
  role: BusinessRole;
  status: MemberStatus;
}

export interface AuthSessionResponse {
  access_token: string | null;
  refresh_token: string | null;
  token_type: string;
  requires_email_confirmation: boolean;
  user: UserProfileApi;
  workspace: WorkspaceMembershipApi | null;
  memberships: WorkspaceMembershipApi[];
}

export interface MeResponse {
  user: UserProfileApi;
  active_workspace: WorkspaceMembershipApi | null;
  memberships: WorkspaceMembershipApi[];
}

export interface MessageResponse {
  message: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
  full_name: string;
  business_name: string;
  industry?: string | null;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface PasswordRecoveryRequest {
  email: string;
  redirect_to?: string | null;
}

export interface BusinessResponse {
  id: string;
  name: string;
  slug: string;
  industry: string | null;
  hindsight_bank_id: string;
  bank_status: BankStatus;
  retention_days: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface BusinessMemberResponse {
  id: string;
  business_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: BusinessRole;
  status: MemberStatus;
  created_at: string;
}

export interface InvitationCreateRequest {
  email: string;
  role: "employee" | "client";
  client_id?: string | null;
}

export interface InvitationResponse {
  id: string;
  business_id: string;
  email: string;
  role: "employee" | "client";
  client_id: string | null;
  status: "pending" | "accepted" | "revoked" | "expired" | string;
  expires_at: string;
  invite_token: string | null;
}

export interface AcceptInvitationRequest {
  token: string;
}

export interface AssignmentCreateRequest {
  client_id: string;
  user_id: string;
}

export interface AssignmentResponse {
  id: string;
  business_id: string;
  client_id: string;
  user_id: string;
  assigned_by: string;
  created_at: string;
}

export interface ClientCreateRequest {
  name: string;
  email?: string | null;
  phone?: string | null;
  company_name?: string | null;
  industry?: string | null;
  notes?: string | null;
}

export interface ClientUpdateRequest extends ClientCreateRequest {
  status: "active" | "inactive";
}

export interface ClientResponse {
  id: string;
  business_id: string;
  name: string;
  email: string | null;
  phone: string | null;
  company_name: string | null;
  industry: string | null;
  status: ClientStatusApi;
  portal_user_id: string | null;
  notes: string | null;
  deleted_at: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface ClientArchiveResponse {
  id: string;
  business_id: string;
  status: "archived";
  deleted_at: string;
}

export interface DashboardClientStats {
  total: number;
  active: number;
  inactive: number;
  archived: number;
}

export interface DashboardInteractionSummary {
  id: string;
  client_id: string;
  source_type: string;
  channel: string;
  title: string | null;
  occurred_at: string;
}

export interface DashboardCommitmentSummary {
  id: string;
  client_id: string;
  title: string;
  commitment_type: string;
  status: string;
  requires_approval: boolean;
  due_date: string | null;
}

export interface DashboardMemorySummary {
  total_events: number;
  retained: number;
  recalled: number;
  reflected: number;
  failed: number;
  recent: MemoryAuditRecordApi[];
}

export interface DashboardOverviewResponse {
  business_id: string;
  role: "owner" | "employee";
  hindsight_bank_id: string;
  bank_status: BankStatus;
  clients: DashboardClientStats;
  recent_interactions_count: number;
  recent_interactions: DashboardInteractionSummary[];
  pending_commitments_count: number;
  awaiting_approval_count: number;
  upcoming_commitments: DashboardCommitmentSummary[];
  memory: DashboardMemorySummary;
}

export type StaffInteractionChannel =
  | "meeting"
  | "call"
  | "email"
  | "conversation"
  | "feedback"
  | "requirement"
  | "decision"
  | "notes"
  | "correction"
  | "preference";

export interface InteractionCreateRequest {
  content: string;
  channel?: StaffInteractionChannel;
  occurred_at?: string | null;
  is_shared_with_client?: boolean;
}

export interface CommitmentCreateRequest {
  title: string;
  description?: string | null;
  due_date?: string | null;
  commitment_type?: "promise" | "deadline" | "follow_up" | "approval";
  requires_approval?: boolean;
  is_shared_with_client?: boolean;
}

export interface CommitmentApprovalRequest {
  decision: "approve" | "reject";
}

export type AssistantMode =
  | "Answer"
  | "Email"
  | "Proposal"
  | "Meeting summary"
  | "Message"
  | "Status report"
  | "Meeting brief";

export interface AskAssistantRequest {
  query: string;
  mode?: AssistantMode;
}

export type MemoryCategoryApi =
  | "identity"
  | "company"
  | "budget"
  | "preference"
  | "requirement"
  | "feedback"
  | "complaint"
  | "decision"
  | "commitment"
  | "communication"
  | "opportunity"
  | "general";

export type MemoryBudgetApi = "low" | "mid" | "high";

export interface MemoryEvidenceItemApi {
  id: string;
  text: string;
  type: string | null;
  context: string | null;
  occurred_at: string | null;
  mentioned_at: string | null;
  interaction_id: string | null;
  document_id: string | null;
  source_type: string | null;
  category: string | null;
  tags: string[];
  metadata: Record<string, string>;
  scores: Record<string, unknown> | null;
}

export interface MemoryRecallRequest {
  client_id: string;
  query: string;
  category?: MemoryCategoryApi | null;
  budget?: MemoryBudgetApi;
  max_tokens?: number;
  include_source_facts?: boolean;
}

export interface MemoryRecallResponse {
  bank_id: string;
  client_id: string;
  query: string;
  results: MemoryEvidenceItemApi[];
  audit_id: string;
}

export interface MemoryReflectRequest {
  client_id: string;
  query: string;
  category?: MemoryCategoryApi | null;
  budget?: MemoryBudgetApi;
  max_tokens?: number | null;
  context?: string | null;
}

export interface MemoryReflectResponse {
  bank_id: string;
  client_id: string;
  query: string;
  answer: string;
  supporting_memories: MemoryEvidenceItemApi[];
  audit_id: string;
}

export interface ClientMemoryListResponse {
  bank_id: string;
  client_id: string;
  total: number;
  items: MemoryEvidenceItemApi[];
  audit_id: string;
}

export interface MemoryAuditRecordApi {
  id: string;
  business_id: string;
  client_id: string | null;
  actor_user_id: string;
  operation: string;
  hindsight_bank_id: string;
  hindsight_memory_id: string | null;
  hindsight_operation_id: string | null;
  status: "success" | "failed" | "denied";
  request_summary: string | null;
  error_message: string | null;
  created_at: string;
}
