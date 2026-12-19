from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.schemas.auth import AccessKind, AdminCapability, BusinessRole, EmployeeSpecialty


class CreateBusinessRequest(BaseModel):
    """Create an additional business workspace."""

    name: str = Field(min_length=2, max_length=120)
    industry: str | None = Field(default=None, max_length=100)


class BusinessResponse(BaseModel):
    """Business workspace representation."""

    id: UUID
    name: str
    slug: str
    industry: str | None = None
    hindsight_bank_id: str
    bank_status: Literal["pending", "ready", "failed"] = "pending"
    retention_days: int
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class BusinessMemberResponse(BaseModel):
    """Team member within a business."""

    id: UUID
    business_id: UUID
    user_id: UUID
    email: EmailStr
    full_name: str
    role: BusinessRole
    status: Literal["active", "suspended"]
    is_founder: bool = False
    access_kind: AccessKind = "employee"
    job: EmployeeSpecialty | None = None
    held: bool = False
    capabilities: list[AdminCapability] = Field(default_factory=list)
    created_at: datetime


class InvitationCreateRequest(BaseModel):
    """Invitation payload for onboarding an employee, delegated admin, or portal client."""

    email: EmailStr
    role: Literal["employee", "client"]
    client_id: UUID | None = None
    grant_admin: bool = False
    capabilities: list[AdminCapability] = Field(default_factory=list)
    specialty: EmployeeSpecialty | None = None

    def model_post_init(self, __context) -> None:
        if (self.role == "client") != (self.client_id is not None):
            raise ValueError("A client link is required only for portal invitations")
        if self.grant_admin and self.role != "employee":
            raise ValueError("Only employee invitations may grant delegated admin capabilities")
        if self.grant_admin and not self.capabilities:
            raise ValueError("Select at least one admin capability when inviting an administrator")
        if not self.grant_admin and self.capabilities:
            raise ValueError("Capabilities cannot be assigned unless grant_admin is true")
        if self.grant_admin and self.specialty is not None:
            raise ValueError("Admin invitations must not specify an employee job specialty")


class InvitationResponse(BaseModel):
    """Created invitation summary (plaintext token returned once upon creation)."""

    id: UUID
    business_id: UUID
    email: EmailStr
    role: Literal["employee", "client"]
    client_id: UUID | None = None
    invited_access_kind: Literal["standard", "admin"] = "standard"
    invited_job: EmployeeSpecialty | None = None
    invited_capabilities: list[AdminCapability] = Field(default_factory=list)
    status: str
    expires_at: datetime
    invite_token: str | None = None


class AcceptInvitationRequest(BaseModel):
    """Accept a workspace invitation using the issued token."""

    token: str = Field(min_length=16, max_length=256)


class InvitedAccountRequest(AcceptInvitationRequest):
    password: str = Field(min_length=8, max_length=128, repr=False)
    full_name: str = Field(min_length=2, max_length=120, pattern=r"\S")


class AssignmentCreateRequest(BaseModel):
    """Assign an employee to a client within the same business."""

    client_id: UUID
    user_id: UUID


class AssignmentResponse(BaseModel):
    """Client assignment record."""

    id: UUID
    business_id: UUID
    client_id: UUID
    user_id: UUID
    assigned_by: UUID
    created_at: datetime


class ClientCreateRequest(BaseModel):
    """Create a client inside the active business workspace."""

    name: str = Field(min_length=1, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    company_name: str | None = Field(default=None, max_length=150)
    industry: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=4000)


class ClientResponse(BaseModel):
    """Client record returned according to RBAC permissions."""

    id: UUID
    business_id: UUID
    name: str
    email: EmailStr | None = None
    phone: str | None = None
    company_name: str | None = None
    industry: str | None = None
    status: str
    portal_user_id: UUID | None = None
    notes: str | None = None
    deleted_at: datetime | None = None
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class ClientArchiveResponse(BaseModel):
    """Result of owner-only soft deletion / archival of a client."""

    id: UUID
    business_id: UUID
    status: Literal["archived"]
    deleted_at: datetime


class DashboardClientStats(BaseModel):
    """Scoped active vs archived client counts."""

    total: int
    active: int
    inactive: int
    archived: int


class DashboardInteractionSummary(BaseModel):
    """Bounded recent interaction summary for dashboard overview."""

    id: UUID
    client_id: UUID
    source_type: str
    channel: str
    title: str | None = None
    occurred_at: datetime


class DashboardCommitmentSummary(BaseModel):
    """Bounded upcoming commitment summary for dashboard overview."""

    id: UUID
    client_id: UUID
    title: str
    commitment_type: str
    status: str
    requires_approval: bool
    due_date: datetime | None = None


class DashboardMemorySummary(BaseModel):
    """Scoped Hindsight memory audit summary."""

    total_events: int
    retained: int
    recalled: int
    reflected: int
    failed: int
    recent: list[dict] = Field(default_factory=list)


class DashboardOverviewResponse(BaseModel):
    """Business- and role-scoped operational overview."""

    business_id: UUID
    role: Literal["owner", "employee"]
    hindsight_bank_id: str
    bank_status: Literal["pending", "ready", "failed"]
    clients: DashboardClientStats
    recent_interactions_count: int
    recent_interactions: list[DashboardInteractionSummary]
    pending_commitments_count: int
    awaiting_approval_count: int
    upcoming_commitments: list[DashboardCommitmentSummary]
    memory: DashboardMemorySummary


class AdminGrantUpdateRequest(BaseModel):
    """Appoint or update delegated admin capabilities for an employee member."""

    capabilities: list[AdminCapability] = Field(min_length=1)


class MemberSpecialtyUpdateRequest(BaseModel):
    """Assign an employee job specialty (never grants admin privileges)."""

    job: EmployeeSpecialty


class MemberHoldUpdateRequest(BaseModel):
    """Place or lift an operational hold on a workspace member (including continuity-checked founder holds)."""

    held: bool
    reason: str = Field(min_length=3, max_length=500)


class ConnectionRequestCreate(BaseModel):
    """Independent join/connection request from an authenticated user targeting a company slug."""

    company_slug: str = Field(min_length=2, max_length=100)
    kind: Literal["employee", "client"]
    specialty: EmployeeSpecialty | None = None
    message: str | None = Field(default=None, max_length=1000)


class ConnectionRequestResponse(BaseModel):
    """Connection request status visible to applicant or authorized company admin."""

    id: UUID
    business_id: UUID
    business_name: str | None = None
    applicant: UUID
    applicant_email: str | None = None
    applicant_name: str | None = None
    kind: Literal["employee", "client"]
    requested_job: EmployeeSpecialty | None = None
    message: str | None = None
    state: Literal["pending", "approved", "rejected", "withdrawn"]
    submitted_at: datetime
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    client_id: UUID | None = None
    reason: str | None = None


class ConnectionDecisionRequest(BaseModel):
    """Company Admin approval or rejection decision on an independent join request."""

    decision: Literal["approve", "reject"]
    client_id: UUID | None = None
    specialty: EmployeeSpecialty | None = None
    reason: str | None = Field(default=None, max_length=1000)


class EmployeeProfileResponse(BaseModel):
    """Detailed employee profile with assignments, workload, and recorded activity."""

    user_id: UUID
    business_id: UUID
    email: EmailStr
    full_name: str
    job: EmployeeSpecialty | None = None
    account_status: Literal["active", "suspended"]
    held: bool = False
    access_kind: AccessKind = "employee"
    capabilities: list[AdminCapability] = Field(default_factory=list)
    assigned_clients: list[dict[str, Any]] = Field(default_factory=list)
    assigned_projects_count: int = 0
    assigned_tasks_count: int = 0
    open_workload: int = 0
    completed_tasks: int = 0
    recent_activity: list[dict[str, Any]] = Field(default_factory=list)


class ClientPortalClientSummary(BaseModel):
    """Explicit allowlist client projection for Client Portal (zero internal notes or staff metadata)."""

    id: UUID
    name: str
    company_name: str | None = None
    status: str


class ClientPortalInteractionSummary(BaseModel):
    """Explicit allowlist shared update visible on Client Portal."""

    id: UUID
    title: str | None = None
    channel: str
    content: str
    occurred_at: datetime


class ClientPortalCommitmentSummary(BaseModel):
    """Explicit allowlist shared deliverable/milestone visible on Client Portal."""

    id: UUID
    title: str
    status: str
    due_date: datetime | None = None


class ClientPortalDocumentSummary(BaseModel):
    """Explicit allowlist shared verified document visible on Client Portal."""

    id: UUID
    file_name: str
    file_type: str
    verified_at: datetime | None = None
    extracted_text: str | None = None


class ClientPortalOverviewResponse(BaseModel):
    """Strictly isolated Client Portal view containing only published/shared records."""

    business_id: UUID
    business_name: str
    business_slug: str
    client: ClientPortalClientSummary
    shared_interactions: list[ClientPortalInteractionSummary] = Field(default_factory=list)
    shared_commitments: list[ClientPortalCommitmentSummary] = Field(default_factory=list)
    shared_documents: list[ClientPortalDocumentSummary] = Field(default_factory=list)
    shared_projects: list[dict[str, Any]] = Field(default_factory=list)


class ClientPortalFeedbackRequest(BaseModel):
    """Client portal feedback or project requirement submission."""

    category: Literal["feedback", "requirement"] = "feedback"
    title: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=2, max_length=5000)
