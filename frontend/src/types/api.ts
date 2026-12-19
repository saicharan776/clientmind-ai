export type BusinessRole = "owner" | "employee" | "client";
export type AccessKind = "admin" | "employee" | "client";
export type EmployeeSpecialty = "project_manager" | "developer" | "designer" | "support" | "general";
export type AdminCapability =
  | "team"
  | "clients"
  | "projects"
  | "assign"
  | "review"
  | "documents"
  | "publish"
  | "reports"
  | "messages"
  | "settings"
  | "ai";

export const ALL_ADMIN_CAPABILITIES: AdminCapability[] = [
  "team",
  "clients",
  "projects",
  "assign",
  "review",
  "documents",
  "publish",
  "reports",
  "messages",
  "settings",
  "ai",
];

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
  is_founder?: boolean;
  access_kind?: AccessKind;
  job?: EmployeeSpecialty | null;
  held?: boolean;
  capabilities?: AdminCapability[];
}

export interface AuthSessionResponse {
  access_token: string | null;
  refresh_token: string | null;
  token_type: string;
  requires_email_confirmation: boolean;
  user: UserProfileApi;
  workspace: WorkspaceMembershipApi | null;
  memberships: WorkspaceMembershipApi[];
  application_id?: string | null;
  application_state?: "pending" | "approved" | "rejected" | "withdrawn" | null;
}

export interface MeResponse {
  user: UserProfileApi;
  active_workspace: WorkspaceMembershipApi | null;
  memberships: WorkspaceMembershipApi[];
  is_platform_ceo?: boolean;
  account_state?: "active" | "suspended";
  aal?: string;
  mfa_verified?: boolean;
  has_pending_application?: boolean;
  has_activation_pending?: boolean;
  recommended_destination?: string;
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
  contact_email?: string | null;
  contact_phone?: string | null;
  description?: string | null;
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
  is_founder?: boolean;
  access_kind?: AccessKind;
  job?: EmployeeSpecialty | null;
  held?: boolean;
  capabilities?: AdminCapability[];
  created_at: string;
}

export interface InvitationCreateRequest {
  email: string;
  role: "employee" | "client";
  client_id?: string | null;
  grant_admin?: boolean;
  capabilities?: AdminCapability[];
  specialty?: EmployeeSpecialty | null;
}

export interface InvitationResponse {
  id: string;
  business_id: string;
  email: string;
  role: "employee" | "client";
  client_id: string | null;
  invited_access_kind?: "standard" | "admin";
  invited_job?: EmployeeSpecialty | null;
  invited_capabilities?: AdminCapability[];
  status: "pending" | "accepted" | "revoked" | "expired" | string;
  expires_at: string;
  invite_token: string | null;
}

export interface ConnectionRequestCreate {
  company_slug: string;
  kind: "employee" | "client";
  specialty?: EmployeeSpecialty | null;
  message?: string | null;
}

export interface ConnectionRequestResponse {
  id: string;
  business_id: string;
  business_name: string | null;
  applicant: string;
  applicant_email: string | null;
  applicant_name: string | null;
  kind: "employee" | "client";
  requested_job: EmployeeSpecialty | null;
  message: string | null;
  state: "pending" | "approved" | "rejected" | "withdrawn";
  submitted_at: string;
  decided_by: string | null;
  decided_at: string | null;
  client_id: string | null;
  reason: string | null;
}

export interface ConnectionDecisionRequest {
  decision: "approve" | "reject";
  client_id?: string | null;
  specialty?: EmployeeSpecialty | null;
  reason?: string | null;
}

export interface EmployeeProfileResponse {
  user_id: string;
  business_id: string;
  email: string;
  full_name: string;
  job: EmployeeSpecialty | null;
  account_status: MemberStatus;
  held: boolean;
  access_kind: AccessKind;
  capabilities: AdminCapability[];
  assigned_clients: Array<{ id: string; name: string; status: string }>;
  assigned_projects_count: number;
  assigned_tasks_count: number;
  open_workload: number;
  completed_tasks: number;
  recent_activity: Array<{ id: string; action: string; object_kind: string; created_at: string }>;
}

export interface MemberRegisterRequest {
  email: string;
  password: string;
  full_name: string;
  company_slug?: string | null;
  kind?: "employee" | "client";
  specialty?: EmployeeSpecialty | null;
  message?: string | null;
}

export interface ClientPortalClientSummary {
  id: string;
  name: string;
  company_name: string | null;
  status: string;
}

export interface ClientPortalInteractionSummary {
  id: string;
  title: string | null;
  channel: string;
  content: string;
  occurred_at: string;
}

export interface ClientPortalCommitmentSummary {
  id: string;
  title: string;
  status: string;
  due_date: string | null;
}

export interface ClientPortalDocumentSummary {
  id: string;
  file_name: string;
  file_type: string;
  verified_at: string | null;
  extracted_text: string | null;
}

export interface ClientPortalOverviewResponse {
  business_id: string;
  business_name: string;
  business_slug: string;
  client: ClientPortalClientSummary;
  shared_interactions: ClientPortalInteractionSummary[];
  shared_commitments: ClientPortalCommitmentSummary[];
  shared_documents: ClientPortalDocumentSummary[];
  shared_projects: Array<{ id: string; name: string; status?: string; published_summary?: string | null }>;
}

export interface ClientPortalFeedbackRequest {
  category: "feedback" | "requirement";
  title: string;
  content: string;
}

export type ProjectState = "proposed" | "active" | "rejected" | "closed" | "archived";
export type TaskState =
  | "proposed"
  | "rejected"
  | "pending"
  | "assigned"
  | "in_progress"
  | "submitted"
  | "changes_requested"
  | "approved"
  | "completed"
  | "cancelled";
export type DecisionOutcome = "approved" | "changes_requested";

export interface ProjectResponse {
  id: string;
  business_id: string;
  client_id: string;
  client_name: string | null;
  title: string;
  description: string | null;
  state: ProjectState;
  proposed_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  due_at: string | null;
  published_at: string | null;
  published_summary: string | null;
  version: number;
  leaf_tasks_total: number;
  leaf_tasks_completed: number;
  progress_percent: number;
}

export interface ProjectStaffResponse {
  business_id: string;
  project_id: string;
  user_id: string;
  full_name: string;
  email: string;
  staff_role: "owner" | "employee";
  assigned_at: string;
  ended_at: string | null;
}

export interface MilestoneResponse {
  id: string;
  business_id: string;
  project_id: string;
  title: string;
  due_at: string;
  published_at: string | null;
  achieved_at: string | null;
}

export interface TaskResponse {
  id: string;
  business_id: string;
  project_id: string;
  parent_id: string | null;
  milestone_id: string | null;
  author: string | null;
  assignee: string | null;
  title: string;
  description: string | null;
  due_at: string | null;
  state: TaskState;
  version: number;
  revision: number;
  review_outcome: DecisionOutcome | null;
  completed_at: string | null;
  published_at: string | null;
  is_leaf: boolean;
}

export interface TaskSubmissionResponse {
  business_id: string;
  project_id: string;
  task_id: string;
  revision: number;
  submitted_by: string;
  submitted_at: string;
  work_summary: string;
}

export interface TaskDecisionResponse {
  business_id: string;
  project_id: string;
  task_id: string;
  revision: number;
  submitted_by: string;
  reviewer: string;
  reviewed_at: string;
  outcome: DecisionOutcome;
  reason: string | null;
}

export interface ProjectFeedbackResponse {
  business_id: string;
  project_id: string;
  user_id: string;
  client_id: string;
  rating: number;
  comment: string | null;
  created_at: string;
}

export interface ProjectDetailResponse {
  project: ProjectResponse;
  staff: ProjectStaffResponse[];
  milestones: MilestoneResponse[];
  tasks: TaskResponse[];
  submissions: TaskSubmissionResponse[];
  decisions: TaskDecisionResponse[];
  feedback: ProjectFeedbackResponse[];
}

export type ChannelAudience = "internal" | "client";

export interface ChannelResponse {
  id: string;
  business_id: string;
  project_id: string;
  audience: ChannelAudience;
  subject: string;
  unread_count: number;
  last_seq: number;
}

export interface AttachmentResponse {
  id: string;
  business_id: string;
  project_id: string;
  channel_id: string;
  seq: number;
  file_name: string;
  bytes: number;
  media_type: "pdf" | "docx" | "txt";
  sha256: string;
  state: "quarantined" | "clean" | "blocked" | "removed";
}

export interface MessageResponse {
  business_id: string;
  project_id: string;
  channel_id: string;
  audience: ChannelAudience;
  seq: number;
  author: string;
  author_name: string | null;
  body: string;
  sent_at: string;
  request_key: string;
  attachments: AttachmentResponse[];
}

export interface NotificationResponse {
  id: string;
  business_id: string;
  user_id: string;
  type: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface NotificationListResponse {
  unread_count: number;
  items: NotificationResponse[];
}

export interface NotificationPreferencesResponse {
  user_id: string;
  email_enabled: boolean;
  in_app_enabled: boolean;
  digest_mode: "immediate" | "daily" | "off";
  updated_at: string;
}

export interface StaffPerformanceMetric {
  user_id: string;
  full_name: string;
  job: string | null;
  open_tasks: number;
  overdue_tasks: number;
  undated_open_tasks: number;
  completed_tasks: number;
  on_time_rate: number | null;
  first_pass_approval_rate: number | null;
}

export interface CompanyReportResponse {
  business_id: string;
  generated_at: string;
  projects_total: number;
  projects_active: number;
  projects_published: number;
  tasks_total: number;
  tasks_completed: number;
  tasks_overdue: number;
  tasks_undated_open: number;
  on_time_rate: number | null;
  first_pass_approval_rate: number | null;
  review_rejection_rate: number | null;
  client_satisfaction_avg: number | null;
  client_feedback_count: number;
  staff_metrics: StaffPerformanceMetric[];
}

export interface EmployeeSelfReportResponse {
  user_id: string;
  business_id: string;
  generated_at: string;
  assigned_projects_count: number;
  open_tasks: number;
  overdue_tasks: number;
  undated_open_tasks: number;
  completed_tasks: number;
  on_time_rate: number | null;
  first_pass_approval_rate: number | null;
}

export interface ClientPublishedReportResponse {
  business_id: string;
  client_id: string;
  generated_at: string;
  published_projects: Array<{
    id: string;
    title: string;
    state: string;
    progress_percent: number;
  }>;
  published_milestones_total: number;
  published_milestones_achieved: number;
  submitted_ratings_count: number;
}

export type AiStatusValue =
  | "configured"
  | "connected"
  | "tested"
  | "indexed"
  | "degraded"
  | "unavailable";

export interface AiProviderStatusResponse {
  groq_status: AiStatusValue;
  hindsight_status: AiStatusValue;
  supabase_memory_status: AiStatusValue;
  detail: string;
}

export interface ScopedAiAskResponse {
  answer: string;
  mode: string;
  provider_status: AiStatusValue;
  hindsight_status: AiStatusValue;
  degraded: boolean;
  evidence: Array<{
    id?: string;
    source?: string;
    text: string;
    occurred_at?: string | null;
    interaction_id?: string | null;
    document_id?: string | null;
  }>;
  scope_summary: string;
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

export interface PlatformSessionResponse {
  user_id: string;
  email: string;
  full_name: string;
  is_platform_ceo: boolean;
  account_state: "active" | "suspended";
  aal: string;
  amr: string[];
  mfa_verified: boolean;
  mfa_required: boolean;
  bound_at: string | null;
  session_issued_at: number | null;
  max_session_age_seconds: number;
}

export interface PlatformEventResponse {
  id: number;
  occurred_at: string;
  business_id: string | null;
  actor: string | null;
  actor_kind: "user" | "ceo" | "system" | "anonymous";
  action: string;
  object_kind: string;
  object_id: string | null;
  trace_id: string;
  result: "allowed" | "denied" | "failed";
  reason_code: string | null;
  metadata: Record<string, unknown>;
}

export interface PlatformRiskItem {
  code: string;
  severity: "low" | "medium" | "high";
  title: string;
  detail: string;
  count: number;
}

export interface PlatformAiInsightsSummary {
  groq_configured: boolean;
  hindsight_configured: boolean;
  supabase_memory_configured: boolean;
  total_memory_events: number;
  failed_memory_events: number;
  banks_pending_or_failed: number;
  note: string;
}

export interface PlatformSystemHealth {
  api_status: "ok";
  environment: string;
  supabase_configured: boolean;
  groq_configured: boolean;
  hindsight_configured: boolean;
  brevo_configured: boolean;
  ceo_mfa_enforced: boolean;
}

export interface PlatformOverviewResponse {
  total_companies: number;
  active_companies: number;
  suspended_companies: number;
  activation_pending_companies: number;
  pending_applications: number;
  company_admins: number;
  employees: number;
  clients: number;
  active_projects: number;
  pending_work: number;
  completed_work: number;
  overdue_work: number;
  recent_activity: PlatformEventResponse[];
  operational_risks: PlatformRiskItem[];
  ai_insights: PlatformAiInsightsSummary;
  system_health: PlatformSystemHealth;
  audit_history: PlatformEventResponse[];
}

export interface PlatformCompanySummary {
  id: string;
  name: string;
  slug: string;
  industry: string | null;
  hindsight_bank_id: string;
  bank_status: BankStatus;
  lifecycle_state: "activation_pending" | "active" | "suspended";
  origin: "legacy" | "approved";
  member_count: number;
  client_count: number;
  created_by: string;
  created_at: string;
}

export interface PlatformUserSummary {
  id: string;
  email: string;
  full_name: string;
  is_platform_ceo: boolean;
  account_state: "active" | "suspended";
  membership_count: number;
  state_changed_at: string | null;
  state_reason: string | null;
  created_at: string;
}

export interface PlatformProjectSummary {
  id: string;
  business_id: string;
  business_name: string | null;
  client_id: string;
  title: string;
  state: string;
  due_at: string | null;
}

export interface PlatformAnalyticsResponse {
  companies_by_state: Record<string, number>;
  members_by_role: Record<string, number>;
  applications_by_state: Record<string, number>;
  projects_by_state: Record<string, number>;
  tasks_by_state: Record<string, number>;
  audit_events_by_result: Record<string, number>;
  definitions: Record<string, string>;
}

export interface PlatformInsightsResponse {
  risks: PlatformRiskItem[];
  ai_summary: PlatformAiInsightsSummary;
  system_health: PlatformSystemHealth;
}

export interface PlatformSettingsResponse {
  ceo_user_id: string;
  ceo_email: string;
  bound_at: string | null;
  mfa_verified: boolean;
  aal: string;
  mfa_enforced_by_config: boolean;
  session_max_age_seconds: number;
  environment: string;
  out_of_band_cli_path: string;
  recovery_notes: string[];
}

export type ApplicationState = "pending" | "approved" | "rejected" | "withdrawn";

export interface CompanyApplicationCreateRequest {
  company_name: string;
  industry?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  description?: string | null;
  request_key?: string;
}

export interface CompanyApplicationResponse {
  id: string;
  applicant: string;
  applicant_email: string | null;
  applicant_name: string | null;
  requested_name: string;
  industry: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  description: string | null;
  request_key: string;
  submitted_at: string;
  state: ApplicationState;
  decided_by: string | null;
  decided_at: string | null;
  reason: string | null;
  business_id: string | null;
  company_lifecycle_state: "activation_pending" | "active" | "suspended" | null;
  activation_expires_at: string | null;
  activation_token?: string | null;
}

export interface ActivationActionResponse {
  business_id: string;
  status: "activation_pending" | "revoked" | "active";
  expires_at: string | null;
  activation_token?: string | null;
  message: string;
}
