from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.schemas.auth import BusinessRole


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
    created_at: datetime


class InvitationCreateRequest(BaseModel):
    """Owner-only invitation payload for onboarding an employee or client."""

    email: EmailStr
    role: Literal["employee", "client"]
    client_id: UUID | None = None

    def model_post_init(self, __context) -> None:
        if (self.role == "client") != (self.client_id is not None):
            raise ValueError("A client link is required only for portal invitations")


class InvitationResponse(BaseModel):
    """Created invitation summary (plaintext token returned once upon creation)."""

    id: UUID
    business_id: UUID
    email: EmailStr
    role: Literal["employee", "client"]
    client_id: UUID | None = None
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
