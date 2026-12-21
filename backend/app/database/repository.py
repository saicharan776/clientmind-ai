from abc import ABC, abstractmethod
from dataclasses import dataclass
import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from app.schemas.applications import (
    ActivationActionResponse,
    CompanyApplicationCreateRequest,
    CompanyApplicationResponse,
)
from app.schemas.auth import (
    AdminCapability,
    BusinessRole,
    EmployeeSpecialty,
    UserProfile,
    WorkspaceContext,
    WorkspaceMembership,
)
from app.schemas.business import (
    AssignmentResponse,
    BusinessMemberResponse,
    BusinessResponse,
    ClientArchiveResponse,
    ClientCreateRequest,
    ClientResponse,
    ConnectionRequestCreate,
    ConnectionRequestResponse,
    ClientPortalFeedbackRequest,
    ClientPortalInteractionSummary,
    ClientPortalOverviewResponse,
    DashboardOverviewResponse,
    EmployeeProfileResponse,
    InvitationResponse,
)
from app.schemas.communication import (
    AttachmentResponse,
    ChangeRequestCreateRequest,
    ChangeRequestResponse,
    ChangeRequestUpdateRequest,
    ChannelCreateRequest,
    ChannelResponse,
    MessageCreateRequest,
    MessageResponse,
    NotificationListResponse,
    NotificationPreferencesRequest,
    NotificationPreferencesResponse,
    NotificationResponse,
    ReadPositionResponse,
)
from app.schemas.memory import MemoryAuditRecord, MemoryAuditStatus, MemoryOperation
from app.schemas.platform import (
    PlatformAnalyticsResponse,
    PlatformCompanySummary,
    PlatformEventResponse,
    PlatformInsightsResponse,
    PlatformOverviewResponse,
    PlatformProjectSummary,
    PlatformUserSummary,
)
from app.schemas.projects import (
    DecisionOutcome,
    MilestoneCreateRequest,
    MilestoneResponse,
    ProjectCreateRequest,
    ProjectDetailResponse,
    ProjectFeedbackResponse,
    ProjectResponse,
    ProjectStaffResponse,
    ProjectUpdateRequest,
    TaskCreateRequest,
    TaskResponse,
)
from app.schemas.reports import (
    ClientPublishedReportResponse,
    CompanyReportResponse,
    EmployeeSelfReportResponse,
)


def make_business_slug(name: str, unique_suffix: str) -> str:
    """Create a URL-safe, collision-resistant business slug."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return f"{base[:48]}-{unique_suffix[:8]}"


def make_hindsight_bank_id(business_id: UUID) -> str:
    """Return the deterministic Hindsight memory bank ID for a business."""
    return f"biz_{business_id}"


def redact_client_for_role(client: ClientResponse, role: BusinessRole) -> ClientResponse:
    """Redact internal staff-only fields when returning a client record to a portal client."""
    if role == "client":
        return client.model_copy(update={"notes": None})
    return client


@dataclass
class AuthSignUpResult:
    user_id: UUID
    email: str
    full_name: str
    access_token: str | None
    refresh_token: str | None
    requires_email_confirmation: bool


@dataclass
class AuthSignInResult:
    user_id: UUID
    email: str
    full_name: str
    access_token: str
    refresh_token: str | None


class AuthGateway(ABC):
    """Abstraction over Supabase Auth for registration, login, and password recovery."""

    @abstractmethod
    def sign_up(self, email: str, password: str, full_name: str) -> AuthSignUpResult:
        """Create a new auth user."""

    @abstractmethod
    def sign_in_with_password(self, email: str, password: str) -> AuthSignInResult:
        """Authenticate an existing user with email and password."""

    @abstractmethod
    def send_password_recovery(self, email: str, redirect_to: str | None = None) -> None:
        """Trigger password recovery email."""

    @abstractmethod
    def sign_out(self, access_token: str) -> None:
        """Revoke or close the current session if supported."""


class WorkspaceRepository(ABC):
    """Persistence contract for multi-tenant workspaces, RBAC, and client scoping."""

    @abstractmethod
    def upsert_user(self, user_id: UUID, email: str, full_name: str) -> UserProfile:
        """Create or update a user profile row."""

    @abstractmethod
    def get_user(self, user_id: UUID) -> UserProfile | None:
        """Fetch a user profile by UUID."""

    @abstractmethod
    def create_business_with_owner(
        self,
        owner_id: UUID,
        owner_email: str,
        owner_name: str,
        business_name: str,
        industry: str | None = None,
    ) -> tuple[BusinessResponse, WorkspaceMembership]:
        """Create a business workspace and assign the creator as active owner."""

    @abstractmethod
    def list_user_memberships(self, user_id: UUID) -> list[WorkspaceMembership]:
        """Return active business memberships for a user."""

    @abstractmethod
    def get_business(self, business_id: UUID) -> BusinessResponse | None:
        """Return business details by ID."""

    @abstractmethod
    def list_business_members(self, business_id: UUID) -> list[BusinessMemberResponse]:
        """List all members belonging to a business."""

    @abstractmethod
    def create_invitation(
        self,
        business_id: UUID,
        email: str,
        role: str,
        invited_by: UUID,
        token_hash: str,
        client_id: UUID | None = None,
        grant_admin: bool = False,
        capabilities: list[AdminCapability] | None = None,
        specialty: EmployeeSpecialty | None = None,
    ) -> InvitationResponse:
        """Store a hashed invitation for an employee, delegated admin, or portal client."""

    @abstractmethod
    def check_invitation_limits(self, business_id: UUID, email: str) -> None:
        """Limit email invitations per workspace and recipient."""
        ...

    @abstractmethod
    def accept_invitation(
        self,
        user_id: UUID,
        user_email: str,
        user_name: str,
        token_hash: str,
    ) -> WorkspaceMembership:
        """Validate and accept an invitation token, creating membership."""

    @abstractmethod
    def list_invitations(
        self,
        business_id: UUID,
        status_filter: str | None = None,
    ) -> list[InvitationResponse]:
        """List invitations for a business without exposing secret token hashes."""

    @abstractmethod
    def revoke_invitation(
        self,
        business_id: UUID,
        invitation_id: UUID,
    ) -> InvitationResponse:
        """Conditionally revoke a pending invitation within a business."""

    @abstractmethod
    def create_client(
        self,
        business_id: UUID,
        created_by: UUID,
        payload: ClientCreateRequest,
        auto_assign_creator: bool = False,
    ) -> ClientResponse:
        """Create a client inside a business workspace."""

    @abstractmethod
    def list_clients_for_context(self, ctx: WorkspaceContext) -> list[ClientResponse]:
        """List clients visible to the active workspace role."""

    @abstractmethod
    def get_client_for_context(
        self, ctx: WorkspaceContext, client_id: UUID
    ) -> ClientResponse | None:
        """Return client only if it belongs to ctx.business_id and ctx.role allows access."""

    @abstractmethod
    def assign_employee_to_client(
        self,
        business_id: UUID,
        client_id: UUID,
        employee_user_id: UUID,
        assigned_by: UUID,
    ) -> AssignmentResponse:
        """Assign an employee member to a client within the same business."""

    @abstractmethod
    def remove_employee_assignment(
        self,
        business_id: UUID,
        client_id: UUID,
        employee_user_id: UUID,
    ) -> bool:
        """Remove an employee-to-client assignment."""

    @abstractmethod
    def record_memory_audit(
        self,
        business_id: UUID,
        actor_user_id: UUID,
        operation: MemoryOperation,
        hindsight_bank_id: str,
        status: MemoryAuditStatus,
        client_id: UUID | None = None,
        hindsight_memory_id: str | None = None,
        hindsight_operation_id: str | None = None,
        request_summary: str | None = None,
        error_message: str | None = None,
    ) -> MemoryAuditRecord:
        """Persist an immutable memory_audit entry."""

    @abstractmethod
    def list_memory_audit(
        self,
        ctx: WorkspaceContext,
        client_id: UUID | None = None,
        limit: int = 50,
    ) -> list[MemoryAuditRecord]:
        """List memory audit logs permitted for the caller's role."""

    @abstractmethod
    def archive_client(
        self,
        business_id: UUID,
        client_id: UUID,
    ) -> ClientArchiveResponse | None:
        """Soft-delete/archive a client and revoke pending portal invitations."""

    @abstractmethod
    def get_dashboard_overview(
        self,
        ctx: WorkspaceContext,
    ) -> DashboardOverviewResponse:
        """Return business- and role-scoped dashboard overview metrics and feeds."""

    @abstractmethod
    def is_platform_ceo(self, user_id: UUID) -> tuple[bool, datetime | None]:
        """Return (True, bound_at) iff user_id holds the singleton active platform binding."""

    @abstractmethod
    def get_company_lifecycle_state(
        self, business_id: UUID
    ) -> Literal["activation_pending", "active", "suspended"]:
        """Return lifecycle state for a business ('active' default for legacy rows)."""

    @abstractmethod
    def bind_platform_ceo(
        self,
        user_id: UUID,
        bound_by: str = "operator_cli",
        rotate: bool = False,
    ) -> datetime:
        """Out-of-band singleton CEO binding (never called from public HTTP routes)."""

    @abstractmethod
    def get_account_state(self, user_id: UUID) -> tuple[Literal["active", "suspended"], datetime | None]:
        """Return (state, token_valid_after) for global identity checks."""

    @abstractmethod
    def set_account_state(
        self,
        user_id: UUID,
        state: Literal["active", "suspended"],
        actor_id: UUID,
        reason: str,
        revoke_before: datetime | None = None,
    ) -> PlatformUserSummary:
        """Update global account suspension/restoration and record audit event."""

    @abstractmethod
    def record_audit_event(
        self,
        business_id: UUID | None,
        actor: UUID | None,
        actor_kind: Literal["user", "ceo", "system", "anonymous"],
        action: str,
        object_kind: str,
        object_id: UUID | None,
        trace_id: UUID,
        result: Literal["allowed", "denied", "failed"],
        reason_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PlatformEventResponse:
        """Append an immutable sanitized audit event."""

    @abstractmethod
    def get_platform_overview(
        self,
        *,
        supabase_configured: bool,
        groq_configured: bool,
        hindsight_configured: bool,
        brevo_configured: bool,
        ceo_mfa_enforced: bool,
        environment: str,
    ) -> PlatformOverviewResponse:
        """Compute database-backed Platform CEO overview metrics and recent events."""

    @abstractmethod
    def list_platform_companies(
        self,
        state_filter: str | None = None,
        limit: int = 100,
    ) -> list[PlatformCompanySummary]:
        """List all registered companies and lifecycle states for CEO oversight."""

    @abstractmethod
    def update_platform_company_state(
        self,
        business_id: UUID,
        state: Literal["active", "suspended"],
        actor_id: UUID,
        reason: str,
        trace_id: UUID,
    ) -> PlatformCompanySummary:
        """Place or lift a company suspension hold without altering historical ownership."""

    @abstractmethod
    def list_platform_users(self, limit: int = 100) -> list[PlatformUserSummary]:
        """List user accounts with global suspension status and membership counts."""

    @abstractmethod
    def list_platform_projects(self, limit: int = 100) -> list[PlatformProjectSummary]:
        """List projects across companies for CEO oversight."""

    @abstractmethod
    def get_platform_analytics(self) -> PlatformAnalyticsResponse:
        """Return aggregated platform metrics derived strictly from persisted tables."""

    @abstractmethod
    def get_platform_insights(
        self,
        *,
        supabase_configured: bool,
        groq_configured: bool,
        hindsight_configured: bool,
        brevo_configured: bool,
        ceo_mfa_enforced: bool,
        environment: str,
    ) -> PlatformInsightsResponse:
        """Return operational risks and AI readiness insights from database records."""

    @abstractmethod
    def list_platform_events(
        self,
        limit: int = 100,
        result_filter: str | None = None,
    ) -> list[PlatformEventResponse]:
        """List recent immutable platform/tenant audit events."""

    @abstractmethod
    def submit_company_application(
        self,
        applicant_id: UUID,
        payload: CompanyApplicationCreateRequest,
    ) -> CompanyApplicationResponse:
        """Submit or idempotently return a pending company workspace application."""

    @abstractmethod
    def list_my_company_applications(self, applicant_id: UUID) -> list[CompanyApplicationResponse]:
        """List applications submitted by the authenticated user."""

    def application_flags(self, applicant_id: UUID) -> tuple[bool, bool]:
        apps = self.list_my_company_applications(applicant_id)
        return (any(a.state == "pending" for a in apps),
                any(a.state == "approved" and a.company_lifecycle_state == "activation_pending"
                    for a in apps))

    @abstractmethod
    def withdraw_company_application(
        self,
        application_id: UUID,
        applicant_id: UUID,
        trace_id: UUID,
    ) -> CompanyApplicationResponse:
        """Withdraw an applicant's own pending company application."""

    @abstractmethod
    def list_platform_applications(
        self,
        state_filter: str | None = None,
        limit: int = 100,
    ) -> list[CompanyApplicationResponse]:
        """List company applications for Platform CEO review."""

    @abstractmethod
    def decide_company_application(
        self,
        application_id: UUID,
        ceo_id: UUID,
        decision: Literal["approve", "reject"],
        reason: str | None,
        token_hash: str | None,
        expires_at: datetime | None,
        trace_id: UUID,
    ) -> tuple[CompanyApplicationResponse, bool]:
        """Atomically approve or reject a company application; returns (response, newly_approved)."""

    @abstractmethod
    def accept_company_activation(
        self,
        actor_id: UUID,
        token_hash: str,
        trace_id: UUID,
    ) -> WorkspaceMembership:
        """Activate an approved activation_pending company via one-time founder activation digest."""

    @abstractmethod
    def reissue_company_activation(
        self,
        business_id: UUID,
        ceo_id: UUID,
        token_hash: str,
        expires_at: datetime,
        trace_id: UUID,
    ) -> tuple[str, str, datetime]:
        """Rotate an open activation link; returns (founder_email, business_name, expires_at)."""

    @abstractmethod
    def revoke_company_activation(
        self,
        business_id: UUID,
        ceo_id: UUID,
        trace_id: UUID,
    ) -> ActivationActionResponse:
        """Revoke any open activation link for an activation_pending company."""

    @abstractmethod
    def set_admin_grants(
        self,
        business_id: UUID,
        target_user_id: UUID,
        actor_id: UUID,
        actor_is_founder: bool,
        actor_capabilities: list[AdminCapability],
        capabilities: list[AdminCapability],
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        """Grant or update delegated admin capabilities with strict anti-escalation rules."""

    @abstractmethod
    def revoke_admin_access(
        self,
        business_id: UUID,
        target_user_id: UUID,
        actor_id: UUID,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        """Revoke delegated admin status and revert member back to ordinary employee."""

    @abstractmethod
    def update_employee_specialty(
        self,
        business_id: UUID,
        target_user_id: UUID,
        job: EmployeeSpecialty,
        actor_id: UUID,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        """Update an ordinary employee's job specialty without modifying privileges."""

    @abstractmethod
    def set_member_hold(
        self,
        business_id: UUID,
        target_user_id: UUID,
        held: bool,
        reason: str,
        actor_id: UUID,
        actor_is_founder: bool,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        """Place or lift operational hold respecting last-admin continuity."""

    @abstractmethod
    def submit_connection_request(
        self,
        applicant_id: UUID,
        payload: ConnectionRequestCreate,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        """Submit an independent employee or client join request to a target company slug."""

    @abstractmethod
    def list_my_connection_requests(self, applicant_id: UUID) -> list[ConnectionRequestResponse]:
        """List connection requests submitted by the authenticated user."""

    @abstractmethod
    def withdraw_connection_request(
        self,
        request_id: UUID,
        applicant_id: UUID,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        """Withdraw caller's own pending connection request."""

    @abstractmethod
    def list_business_connection_requests(
        self,
        business_id: UUID,
        state_filter: str | None = None,
    ) -> list[ConnectionRequestResponse]:
        """List connection requests scoped to a business for authorized Company Admins."""

    @abstractmethod
    def decide_connection_request(
        self,
        business_id: UUID,
        request_id: UUID,
        actor_id: UUID,
        decision: Literal["approve", "reject"],
        client_id: UUID | None,
        specialty: EmployeeSpecialty | None,
        reason: str | None,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        """Approve or reject an independent employee/client connection request atomically."""

    @abstractmethod
    def list_employee_profiles(self, business_id: UUID) -> list[EmployeeProfileResponse]:
        """List employee profiles with specialties, assignments, workload, and recorded activity."""

    @abstractmethod
    def get_employee_profile(
        self,
        business_id: UUID,
        target_user_id: UUID,
    ) -> EmployeeProfileResponse | None:
        """Return detailed employee profile inside the business."""

    @abstractmethod
    def get_client_portal_overview(
        self,
        ctx: WorkspaceContext,
    ) -> ClientPortalOverviewResponse:
        """Return strictly allowlisted Client Portal view scoped to caller's linked client."""

    @abstractmethod
    def submit_client_portal_feedback(
        self,
        ctx: WorkspaceContext,
        payload: ClientPortalFeedbackRequest,
    ) -> ClientPortalInteractionSummary:
        """Submit client-authored portal feedback or requirement marked shared with client."""

    @abstractmethod
    def list_projects(self, ctx: WorkspaceContext) -> list[ProjectResponse]:
        """List projects scoped to caller's role, assignments, or published client portal link."""

    @abstractmethod
    def create_project(
        self, ctx: WorkspaceContext, payload: ProjectCreateRequest, trace_id: UUID
    ) -> ProjectResponse:
        """Create an active project (admin) or proposed project (employee)."""

    @abstractmethod
    def decide_project(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        decision: Literal["approve", "reject"],
        reason: str | None,
        trace_id: UUID,
    ) -> ProjectResponse:
        """Approve or reject a proposed project."""

    @abstractmethod
    def update_project(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        payload: ProjectUpdateRequest,
        trace_id: UUID,
    ) -> ProjectResponse:
        """Update project metadata, lifecycle state, or client publication settings."""

    @abstractmethod
    def get_project_detail(
        self, ctx: WorkspaceContext, project_id: UUID
    ) -> ProjectDetailResponse:
        """Return role-filtered project detail including staff, milestones, tasks, and review trail."""

    @abstractmethod
    def assign_project_staff(
        self, ctx: WorkspaceContext, project_id: UUID, target_user_id: UUID, trace_id: UUID
    ) -> ProjectStaffResponse:
        """Enroll an active staff member onto a project."""

    @abstractmethod
    def remove_project_staff(
        self, ctx: WorkspaceContext, project_id: UUID, target_user_id: UUID, trace_id: UUID
    ) -> bool:
        """End an active project staff enrollment cleanly."""

    @abstractmethod
    def create_milestone(
        self, ctx: WorkspaceContext, project_id: UUID, payload: MilestoneCreateRequest, trace_id: UUID
    ) -> MilestoneResponse:
        """Create a project milestone."""

    @abstractmethod
    def create_task(
        self, ctx: WorkspaceContext, project_id: UUID, payload: TaskCreateRequest, trace_id: UUID
    ) -> TaskResponse:
        """Create a task or subtask inside a project, checking parent/milestone same-project invariants."""

    @abstractmethod
    def decide_task_proposal(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        task_id: UUID,
        decision: Literal["approve", "reject"],
        assignee: UUID | None,
        reason: str | None,
        trace_id: UUID,
    ) -> TaskResponse:
        """Accept or reject an employee-proposed task."""

    @abstractmethod
    def assign_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, assignee: UUID, trace_id: UUID
    ) -> TaskResponse:
        """Assign a task to an active member of project_staff."""

    @abstractmethod
    def start_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, trace_id: UUID
    ) -> TaskResponse:
        """Transition assigned task to in_progress by its assignee."""

    @abstractmethod
    def submit_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, work_summary: str, trace_id: UUID
    ) -> TaskResponse:
        """Submit task revision for mandatory admin review."""

    @abstractmethod
    def review_task(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        task_id: UUID,
        outcome: DecisionOutcome,
        reason: str | None,
        trace_id: UUID,
    ) -> TaskResponse:
        """Review submitted revision (never self-review, never duplicate decision on same revision)."""

    @abstractmethod
    def complete_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, trace_id: UUID
    ) -> TaskResponse:
        """Complete a task strictly after mandatory approval."""

    @abstractmethod
    def submit_project_feedback(
        self, ctx: WorkspaceContext, project_id: UUID, rating: int, comment: str | None, trace_id: UUID
    ) -> ProjectFeedbackResponse:
        """Record client rating/feedback for a published project."""

    @abstractmethod
    def list_project_channels(self, ctx: WorkspaceContext, project_id: UUID) -> list[ChannelResponse]:
        """List audience-permitted channels for a project."""

    @abstractmethod
    def create_project_channel(
        self, ctx: WorkspaceContext, project_id: UUID, payload: ChannelCreateRequest, trace_id: UUID
    ) -> ChannelResponse:
        """Create a project channel with strict audience authorization."""

    @abstractmethod
    def list_channel_messages(
        self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID, query_text: str | None = None
    ) -> list[MessageResponse]:
        """List or search messages inside one authorized channel only."""

    @abstractmethod
    def send_channel_message(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        payload: MessageCreateRequest,
        trace_id: UUID,
    ) -> MessageResponse:
        """Send an idempotent message, generate notifications, and enqueue outbox delivery."""

    @abstractmethod
    def update_read_position(
        self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID, last_seq: int
    ) -> ReadPositionResponse:
        """Update caller's read cursor inside an authorized channel."""

    @abstractmethod
    def create_change_request(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        payload: ChangeRequestCreateRequest,
        trace_id: UUID,
    ) -> ChangeRequestResponse:
        """Post a client-channel message anchored change/requirement request."""

    @abstractmethod
    def update_change_request(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        seq: int,
        payload: ChangeRequestUpdateRequest,
        trace_id: UUID,
    ) -> ChangeRequestResponse:
        """Transition a client change request and optionally link resulting task."""

    @abstractmethod
    def upload_channel_attachment(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        seq: int,
        file_name: str,
        media_type: Literal["pdf", "docx", "txt"],
        content: bytes,
        trace_id: UUID,
    ) -> AttachmentResponse:
        """Validate, quarantine-scan, and upload an attachment to private object storage."""

    @abstractmethod
    def download_channel_attachment(
        self, ctx: WorkspaceContext, project_id: UUID, attachment_id: UUID
    ) -> tuple[AttachmentResponse, bytes]:
        """Authorize audience access, verify integrity, and stream attachment bytes."""

    @abstractmethod
    def list_notifications(self, ctx: WorkspaceContext) -> NotificationListResponse:
        """Return business-scoped in-app notifications for the caller."""

    @abstractmethod
    def mark_notification_read(self, ctx: WorkspaceContext, notification_id: UUID) -> NotificationResponse:
        """Mark one caller notification as read."""

    @abstractmethod
    def mark_all_notifications_read(self, ctx: WorkspaceContext) -> int:
        """Mark all caller notifications in active business read."""

    @abstractmethod
    def get_notification_preferences(self, ctx: WorkspaceContext) -> NotificationPreferencesResponse:
        """Fetch caller notification preferences."""

    @abstractmethod
    def update_notification_preferences(
        self, ctx: WorkspaceContext, payload: NotificationPreferencesRequest
    ) -> NotificationPreferencesResponse:
        """Update caller notification preferences."""

    @abstractmethod
    def get_company_report(self, ctx: WorkspaceContext) -> CompanyReportResponse:
        """Compute company delivery, review quality, and per-staff metrics."""

    @abstractmethod
    def get_employee_self_report(self, ctx: WorkspaceContext) -> EmployeeSelfReportResponse:
        """Compute personal delivery and first-pass metrics for the authenticated staff caller."""

    @abstractmethod
    def get_client_published_report(self, ctx: WorkspaceContext) -> ClientPublishedReportResponse:
        """Compute strictly published project and milestone progress for portal client."""


def new_uuid() -> UUID:
    return uuid4()
