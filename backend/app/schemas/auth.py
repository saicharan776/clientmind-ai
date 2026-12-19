from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

BusinessRole = Literal["owner", "employee", "client"]
AccessKind = Literal["admin", "employee", "client"]
EmployeeSpecialty = Literal["project_manager", "developer", "designer", "support", "general"]
AdminCapability = Literal[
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
]
ALL_ADMIN_CAPABILITIES: tuple[AdminCapability, ...] = (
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
)


class UserProfile(BaseModel):
    """Public profile for an authenticated user."""

    id: UUID
    email: EmailStr
    full_name: str
    avatar_url: str | None = None


class WorkspaceMembership(BaseModel):
    """Active business membership, access kind, specialty, and delegated admin capabilities."""

    business_id: UUID
    business_name: str
    business_slug: str
    hindsight_bank_id: str
    bank_status: Literal["pending", "ready", "failed"] = "pending"
    role: BusinessRole
    status: Literal["active", "suspended"]
    is_founder: bool = False
    access_kind: AccessKind = "employee"
    job: EmployeeSpecialty | None = None
    held: bool = False
    capabilities: list[AdminCapability] = Field(default_factory=list)

    def model_post_init(self, __context) -> None:
        if self.role == "owner":
            self.access_kind = "admin"
            if not self.capabilities:
                self.capabilities = list(ALL_ADMIN_CAPABILITIES)
        elif self.role == "client":
            self.access_kind = "client"


class WorkspaceContext(BaseModel):
    """Resolved authenticated user + business workspace + delegated capabilities."""

    user_id: UUID
    email: EmailStr
    full_name: str
    business_id: UUID
    business_name: str
    hindsight_bank_id: str
    role: BusinessRole
    is_founder: bool = False
    access_kind: AccessKind = "employee"
    job: EmployeeSpecialty | None = None
    held: bool = False
    capabilities: list[AdminCapability] = Field(default_factory=list)

    def model_post_init(self, __context) -> None:
        if self.role == "owner":
            self.access_kind = "admin"
            if not self.capabilities:
                self.capabilities = list(ALL_ADMIN_CAPABILITIES)
        elif self.role == "client":
            self.access_kind = "client"


class RegisterRequest(BaseModel):
    """Company applicant registration payload (creates verified user + pending application)."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    business_name: str = Field(min_length=2, max_length=120)
    industry: str | None = Field(default=None, max_length=100)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=2000)


class MemberRegisterRequest(BaseModel):
    """Independent Employee or Client account signup (never creates a company or admin access)."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    company_slug: str | None = Field(default=None, min_length=2, max_length=100)
    kind: Literal["employee", "client"] = "client"
    specialty: EmployeeSpecialty | None = None
    message: str | None = Field(default=None, max_length=1000)


class LoginRequest(BaseModel):
    """Email/password login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordRecoveryRequest(BaseModel):
    """Password recovery request payload."""

    email: EmailStr
    redirect_to: str | None = None


class AuthSessionResponse(BaseModel):
    """Authentication response containing session tokens, workspace context, or pending application."""

    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    requires_email_confirmation: bool = False
    user: UserProfile
    workspace: WorkspaceMembership | None = None
    memberships: list[WorkspaceMembership] = Field(default_factory=list)
    application_id: UUID | None = None
    application_state: Literal["pending", "approved", "rejected", "withdrawn"] | None = None


class MeResponse(BaseModel):
    """Current user and active workspace response."""

    user: UserProfile
    active_workspace: WorkspaceMembership | None = None
    memberships: list[WorkspaceMembership] = Field(default_factory=list)
    is_platform_ceo: bool = False
    account_state: Literal["active", "suspended"] = "active"
    aal: str = "aal1"
    mfa_verified: bool = False
    has_pending_application: bool = False
    has_activation_pending: bool = False
    recommended_destination: str = "/"


class MessageResponse(BaseModel):
    """Simple operational status message."""

    message: str
