from abc import ABC, abstractmethod
from dataclasses import dataclass
import re
from uuid import UUID, uuid4

from app.schemas.auth import BusinessRole, UserProfile, WorkspaceContext, WorkspaceMembership
from app.schemas.business import (
    AssignmentResponse,
    BusinessMemberResponse,
    BusinessResponse,
    ClientArchiveResponse,
    ClientCreateRequest,
    ClientResponse,
    DashboardOverviewResponse,
    InvitationResponse,
)
from app.schemas.memory import MemoryAuditRecord, MemoryAuditStatus, MemoryOperation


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
    ) -> InvitationResponse:
        """Store a hashed invitation for an employee or portal client."""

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


def new_uuid() -> UUID:
    return uuid4()
