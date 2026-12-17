from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

BusinessRole = Literal["owner", "employee", "client"]


class UserProfile(BaseModel):
    """Public profile for an authenticated user."""

    id: UUID
    email: EmailStr
    full_name: str
    avatar_url: str | None = None


class WorkspaceMembership(BaseModel):
    """Active business membership and role."""

    business_id: UUID
    business_name: str
    business_slug: str
    hindsight_bank_id: str
    bank_status: Literal["pending", "ready", "failed"] = "pending"
    role: BusinessRole
    status: Literal["active", "suspended"]


class WorkspaceContext(BaseModel):
    """Resolved authenticated user + business workspace + role."""

    user_id: UUID
    email: EmailStr
    full_name: str
    business_id: UUID
    business_name: str
    hindsight_bank_id: str
    role: BusinessRole


class RegisterRequest(BaseModel):
    """Business owner registration + workspace creation payload."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    business_name: str = Field(min_length=2, max_length=120)
    industry: str | None = Field(default=None, max_length=100)


class LoginRequest(BaseModel):
    """Email/password login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordRecoveryRequest(BaseModel):
    """Password recovery request payload."""

    email: EmailStr
    redirect_to: str | None = None


class AuthSessionResponse(BaseModel):
    """Authentication response containing session tokens and workspace context."""

    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    requires_email_confirmation: bool = False
    user: UserProfile
    workspace: WorkspaceMembership | None = None
    memberships: list[WorkspaceMembership] = Field(default_factory=list)


class MeResponse(BaseModel):
    """Current user and active workspace response."""

    user: UserProfile
    active_workspace: WorkspaceMembership | None = None
    memberships: list[WorkspaceMembership] = Field(default_factory=list)


class MessageResponse(BaseModel):
    """Simple operational status message."""

    message: str
