from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError
from supabase import Client, ClientOptions, create_client
from supabase_auth.errors import (
    AuthApiError,
    AuthInvalidJwtError,
    AuthSessionMissingError,
)

from app.core.config import Settings
from app.database.repository import (
    AuthGateway,
    AuthSignInResult,
    AuthSignUpResult,
    WorkspaceRepository,
    make_business_slug,
    new_uuid,
    redact_client_for_role,
)
from app.schemas.auth import UserProfile, WorkspaceContext, WorkspaceMembership
from app.schemas.business import (
    AssignmentResponse,
    BusinessMemberResponse,
    BusinessResponse,
    ClientArchiveResponse,
    ClientCreateRequest,
    ClientResponse,
    DashboardClientStats,
    DashboardCommitmentSummary,
    DashboardInteractionSummary,
    DashboardMemorySummary,
    DashboardOverviewResponse,
    InvitationResponse,
)
from app.schemas.memory import MemoryAuditRecord, MemoryAuditStatus, MemoryOperation


_INVITATION_SAFE_COLUMNS = "id,business_id,email,role,client_id,status,expires_at"
_CLIENT_ID_BATCH_SIZE = 100


def _chunked(items: list[str], size: int = _CLIENT_ID_BATCH_SIZE) -> list[list[str]]:
    return [items[idx : idx + size] for idx in range(0, len(items), size)]


def _parse_iso_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return datetime.min.replace(tzinfo=timezone.utc)


def _require_supabase_configured(settings: Settings) -> None:
    if not settings.supabase_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase integration is not configured yet",
        )


@lru_cache
def _cached_admin_client(url: str, service_role_key: str) -> Client:
    return create_client(url, service_role_key)


def _new_anon_client(url: str, anon_key: str) -> Client:
    return create_client(url, anon_key)


class SupabaseAuthGateway(AuthGateway):
    """Supabase Auth wrapper using anon client for user flows and service role for admin APIs."""

    def __init__(self, settings: Settings) -> None:
        _require_supabase_configured(settings)
        self._settings = settings
        self._anon: Client = _new_anon_client(
            settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY
        )
        self._admin: Client = _cached_admin_client(
            settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY
        )

    def sign_up(self, email: str, password: str, full_name: str) -> AuthSignUpResult:
        try:
            response = self._anon.auth.sign_up(
                {
                    "email": email.lower(),
                    "password": password,
                    "options": {"data": {"full_name": full_name}},
                }
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to register user with provided credentials",
            ) from exc

        if not response.user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Registration did not return a valid user",
            )

        session = response.session
        return AuthSignUpResult(
            user_id=UUID(str(response.user.id)),
            email=str(response.user.email or email).lower(),
            full_name=full_name,
            access_token=session.access_token if session else None,
            refresh_token=session.refresh_token if session else None,
            requires_email_confirmation=session is None,
        )

    def sign_in_with_password(self, email: str, password: str) -> AuthSignInResult:
        try:
            response = self._anon.auth.sign_in_with_password(
                {"email": email.lower(), "password": password}
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            ) from exc

        if not response.user or not response.session:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        metadata = response.user.user_metadata or {}
        full_name = str(metadata.get("full_name") or email.split("@", 1)[0])
        return AuthSignInResult(
            user_id=UUID(str(response.user.id)),
            email=str(response.user.email or email).lower(),
            full_name=full_name,
            access_token=response.session.access_token,
            refresh_token=response.session.refresh_token,
        )

    def send_password_recovery(self, email: str, redirect_to: str | None = None) -> None:
        redirects = {
            origin + path: origin + "/reset-password"
            for origin in self._settings.CORS_ORIGINS
            for path in ("/login", "/reset-password")
        }
        if redirect_to and redirect_to not in redirects:
            raise HTTPException(400, "Invalid password recovery destination")
        options = {"redirect_to": redirects[redirect_to]} if redirect_to else None
        try:
            # The browser opening the email cannot access a server-side PKCE verifier.
            # Only recovery uses a fragment session. Other auth flows keep their defaults.
            recovery = create_client(
                self._settings.SUPABASE_URL,
                self._settings.SUPABASE_ANON_KEY,
                options=ClientOptions(flow_type="implicit", persist_session=False, auto_refresh_token=False),
            )
            recovery.auth.reset_password_for_email(email.lower(), options=options)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to initiate password recovery",
            ) from exc

    def sign_out(self, access_token: str) -> None:
        if not access_token or not access_token.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired session",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            self._admin.auth.admin.sign_out(access_token, scope="local")
        except (AuthInvalidJwtError, AuthSessionMissingError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired session",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        except AuthApiError as exc:
            session_error_codes = {
                "session_not_found",
                "bad_jwt",
                "invalid_jwt",
                "no_authorization",
                "user_not_found",
            }
            if (
                exc.status in (401, 404)
                or (exc.status == 403 and exc.code != "not_admin")
                or exc.code in session_error_codes
            ):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired session",
                    headers={"WWW-Authenticate": "Bearer"},
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Supabase session revocation failed",
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Supabase session revocation failed",
            ) from exc


class SupabaseWorkspaceRepository(WorkspaceRepository):
    """Supabase PostgreSQL persistence using the backend-only service role client.

    Every query explicitly filters by `business_id` and enforces role rules in
    addition to database RLS policies.
    """

    def __init__(self, settings: Settings) -> None:
        _require_supabase_configured(settings)
        self._db: Client = _cached_admin_client(
            settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY
        )

    def upsert_user(self, user_id: UUID, email: str, full_name: str) -> UserProfile:
        res = (
            self._db.table("users")
            .upsert(
                {
                    "id": str(user_id),
                    "email": email.lower(),
                    "full_name": full_name,
                },
                on_conflict="id",
            )
            .execute()
        )
        row = res.data[0]
        return UserProfile.model_validate(row)

    def get_user(self, user_id: UUID) -> UserProfile | None:
        res = (
            self._db.table("users")
            .select("id,email,full_name,avatar_url")
            .eq("id", str(user_id))
            .limit(1)
            .execute()
        )
        return UserProfile.model_validate(res.data[0]) if res.data else None

    def create_business_with_owner(
        self,
        owner_id: UUID,
        owner_email: str,
        owner_name: str,
        business_name: str,
        industry: str | None = None,
    ) -> tuple[BusinessResponse, WorkspaceMembership]:
        business_id = new_uuid()
        result = self._db.rpc("create_workspace_with_owner", {
            "p_id": str(business_id),
            "p_owner": str(owner_id),
            "p_email": owner_email,
            "p_full_name": owner_name,
            "p_name": business_name.strip(),
            "p_slug": make_business_slug(business_name, str(business_id)),
            "p_industry": industry,
        }).execute()
        if not result.data or len(result.data) != 1:
            raise HTTPException(502, "Workspace transaction outcome unknown. Check memberships before retrying.")
        biz = BusinessResponse.model_validate(result.data[0])

        membership = WorkspaceMembership(
            business_id=biz.id,
            business_name=biz.name,
            business_slug=biz.slug,
            hindsight_bank_id=biz.hindsight_bank_id,
            role="owner",
            status="active",
        )
        return biz, membership

    def list_user_memberships(self, user_id: UUID) -> list[WorkspaceMembership]:
        res = (
            self._db.table("business_members")
            .select("role,status,businesses!business_members_business_id_fkey(id,name,slug,hindsight_bank_id,bank_status)")
            .eq("user_id", str(user_id))
            .eq("status", "active")
            .execute()
        )
        memberships: list[WorkspaceMembership] = []
        for row in res.data or []:
            biz = row.get("businesses")
            if not biz:
                continue
            memberships.append(
                WorkspaceMembership(
                    business_id=UUID(str(biz["id"])),
                    business_name=biz["name"],
                    business_slug=biz["slug"],
                    hindsight_bank_id=biz["hindsight_bank_id"],
                    bank_status=biz["bank_status"],
                    role=row["role"],
                    status=row["status"],
                )
            )
        return memberships

    def get_business(self, business_id: UUID) -> BusinessResponse | None:
        res = (
            self._db.table("businesses")
            .select("*")
            .eq("id", str(business_id))
            .limit(1)
            .execute()
        )
        return BusinessResponse.model_validate(res.data[0]) if res.data else None

    def list_business_members(self, business_id: UUID) -> list[BusinessMemberResponse]:
        res = (
            self._db.table("business_members")
            .select("id,business_id,user_id,role,status,created_at,users!business_members_user_id_fkey(email,full_name)")
            .eq("business_id", str(business_id))
            .order("created_at")
            .execute()
        )
        members: list[BusinessMemberResponse] = []
        for row in res.data or []:
            user_info = row.get("users") or {}
            members.append(
                BusinessMemberResponse(
                    id=UUID(str(row["id"])),
                    business_id=UUID(str(row["business_id"])),
                    user_id=UUID(str(row["user_id"])),
                    email=user_info.get("email", ""),
                    full_name=user_info.get("full_name", ""),
                    role=row["role"],
                    status=row["status"],
                    created_at=row["created_at"],
                )
            )
        return members

    def create_invitation(
        self,
        business_id: UUID,
        email: str,
        role: str,
        invited_by: UUID,
        token_hash: str,
        client_id: UUID | None = None,
    ) -> InvitationResponse:
        if role == "client":
            if client_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="client_id is required when inviting a client portal user",
                )
            client_check = (
                self._db.table("clients")
                .select("id")
                .eq("id", str(client_id))
                .eq("business_id", str(business_id))
                .is_("deleted_at", "null")
                .neq("status", "archived")
                .limit(1)
                .execute()
            )
            if not client_check.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target client not found in this business",
                )

        expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        inv_id = new_uuid()
        res = (
            self._db.table("business_invitations")
            .insert(
                {
                    "id": str(inv_id),
                    "business_id": str(business_id),
                    "email": email.lower(),
                    "role": role,
                    "client_id": str(client_id) if client_id else None,
                    "token_hash": token_hash,
                    "invited_by": str(invited_by),
                    "status": "pending",
                    "expires_at": expires_at.isoformat(),
                }
            )
            .select(_INVITATION_SAFE_COLUMNS)
            .execute()
        )
        return InvitationResponse.model_validate(res.data[0])

    def check_invitation_limits(self, business_id: UUID, email: str) -> None:
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        rows = (self._db.table("business_invitations").select("email")
                .eq("business_id", str(business_id)).gte("created_at", since.isoformat())
                .limit(30).execute().data)
        if len(rows) >= 30 or sum(row["email"] == email.lower() for row in rows) >= 3:
            raise HTTPException(429, "Invitation limit reached. Try again in an hour.")

    def accept_invitation(
        self,
        user_id: UUID,
        user_email: str,
        user_name: str,
        token_hash: str,
    ) -> WorkspaceMembership:
        try:
            result = self._db.rpc("accept_workspace_invitation", {
                "p_actor": str(user_id), "p_email": user_email,
                "p_name": user_name, "p_hash": token_hash,
            }).execute()
        except APIError as exc:
            if exc.code in {"23505", "23514"}:
                raise HTTPException(409, "Membership or portal link conflicts with existing records") from None
            raise
        if not result.data:
            raise HTTPException(409, "No matching active invitation for this user")
        business_id = UUID(result.data[0]["accepted_business"])
        memberships = self.list_user_memberships(user_id)
        for membership in memberships:
            if membership.business_id == business_id:
                return membership
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to resolve accepted workspace membership",
        )

    def list_invitations(
        self,
        business_id: UUID,
        status_filter: str | None = None,
    ) -> list[InvitationResponse]:
        try:
            query = (
                self._db.table("business_invitations")
                .select(_INVITATION_SAFE_COLUMNS)
                .eq("business_id", str(business_id))
            )
            if status_filter is not None:
                query = query.eq("status", status_filter)
            res = query.order("created_at", desc=True).limit(200).execute()
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to load invitations",
            ) from exc
        return [
            InvitationResponse.model_validate(row).model_copy(update={"invite_token": None})
            for row in res.data or []
        ]

    def revoke_invitation(
        self,
        business_id: UUID,
        invitation_id: UUID,
    ) -> InvitationResponse:
        try:
            res = (
                self._db.table("business_invitations")
                .update({"status": "revoked"})
                .eq("id", str(invitation_id))
                .eq("business_id", str(business_id))
                .eq("status", "pending")
                .select(_INVITATION_SAFE_COLUMNS)
                .execute()
            )
            if res.data:
                return InvitationResponse.model_validate(res.data[0]).model_copy(
                    update={"invite_token": None}
                )
            existing = (
                self._db.table("business_invitations")
                .select("status")
                .eq("id", str(invitation_id))
                .eq("business_id", str(business_id))
                .limit(1)
                .execute()
            )
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to revoke invitation",
            ) from exc

        if not existing.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invitation not found",
            )
        current_status = existing.data[0].get("status", "unknown")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot revoke invitation with status '{current_status}'",
        )

    def create_client(
        self,
        business_id: UUID,
        created_by: UUID,
        payload: ClientCreateRequest,
        auto_assign_creator: bool = False,
    ) -> ClientResponse:
        client_id = new_uuid()
        try:
            result = self._db.rpc(
                "create_client_with_assignment",
                {
                    "p_id": str(client_id),
                    "p_business": str(business_id),
                    "p_actor": str(created_by),
                    "p_name": payload.name.strip(),
                    "p_email": str(payload.email).lower() if payload.email else None,
                    "p_phone": payload.phone,
                    "p_company": payload.company_name,
                    "p_industry": payload.industry,
                    "p_notes": payload.notes,
                    "p_auto_assign": auto_assign_creator,
                },
            ).execute()
        except APIError as exc:
            if exc.code == "42501":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Staff membership required to create client",
                ) from None
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Client creation failed",
            ) from None
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Client creation outcome unknown. Refresh before retrying.",
            )
        return ClientResponse.model_validate(result.data[0])

    def list_clients_for_context(self, ctx: WorkspaceContext) -> list[ClientResponse]:
        if ctx.role == "owner":
            res = (
                self._db.table("clients")
                .select("*")
                .eq("business_id", str(ctx.business_id))
                .is_("deleted_at", "null")
                .neq("status", "archived")
                .order("created_at", desc=True)
                .execute()
            )
            return [ClientResponse.model_validate(row) for row in res.data or []]

        if ctx.role == "employee":
            assign_res = (
                self._db.table("client_assignments")
                .select("client_id")
                .eq("business_id", str(ctx.business_id))
                .eq("user_id", str(ctx.user_id))
                .execute()
            )
            client_ids = [row["client_id"] for row in assign_res.data or []]
            if not client_ids:
                return []
            res = (
                self._db.table("clients")
                .select("*")
                .eq("business_id", str(ctx.business_id))
                .in_("id", client_ids)
                .is_("deleted_at", "null")
                .neq("status", "archived")
                .order("created_at", desc=True)
                .execute()
            )
            return [ClientResponse.model_validate(row) for row in res.data or []]

        # client role: only their own linked portal record
        res = (
            self._db.table("clients")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("portal_user_id", str(ctx.user_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .execute()
        )
        return [
            redact_client_for_role(ClientResponse.model_validate(row), ctx.role)
            for row in res.data or []
        ]

    def get_client_for_context(
        self, ctx: WorkspaceContext, client_id: UUID
    ) -> ClientResponse | None:
        res = (
            self._db.table("clients")
            .select("*")
            .eq("id", str(client_id))
            .eq("business_id", str(ctx.business_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .limit(1)
            .execute()
        )
        if not res.data:
            return None

        client = ClientResponse.model_validate(res.data[0])
        if client.deleted_at is not None or client.status == "archived":
            return None
        if ctx.role == "owner":
            return client

        if ctx.role == "employee":
            assigned = (
                self._db.table("client_assignments")
                .select("id")
                .eq("business_id", str(ctx.business_id))
                .eq("client_id", str(client_id))
                .eq("user_id", str(ctx.user_id))
                .limit(1)
                .execute()
            )
            return client if assigned.data else None

        if ctx.role == "client" and client.portal_user_id == ctx.user_id:
            return redact_client_for_role(client, ctx.role)

        return None

    def assign_employee_to_client(
        self,
        business_id: UUID,
        client_id: UUID,
        employee_user_id: UUID,
        assigned_by: UUID,
    ) -> AssignmentResponse:
        client_check = (
            self._db.table("clients")
            .select("id")
            .eq("id", str(client_id))
            .eq("business_id", str(business_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .limit(1)
            .execute()
        )
        if not client_check.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Client not found in this business",
            )

        member_check = (
            self._db.table("business_members")
            .select("role,status")
            .eq("business_id", str(business_id))
            .eq("user_id", str(employee_user_id))
            .eq("status", "active")
            .limit(1)
            .execute()
        )
        if not member_check.data or member_check.data[0]["role"] not in {"employee", "owner"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target user must be an active employee or owner in this business",
            )

        res = (
            self._db.table("client_assignments")
            .upsert(
                {
                    "id": str(new_uuid()),
                    "business_id": str(business_id),
                    "client_id": str(client_id),
                    "user_id": str(employee_user_id),
                    "assigned_by": str(assigned_by),
                },
                on_conflict="client_id,user_id",
            )
            .execute()
        )
        return AssignmentResponse.model_validate(res.data[0])

    def remove_employee_assignment(
        self,
        business_id: UUID,
        client_id: UUID,
        employee_user_id: UUID,
    ) -> bool:
        res = (
            self._db.table("client_assignments")
            .delete()
            .eq("business_id", str(business_id))
            .eq("client_id", str(client_id))
            .eq("user_id", str(employee_user_id))
            .execute()
        )
        return bool(res.data)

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
        audit_id = new_uuid()
        res = (
            self._db.table("memory_audit")
            .insert(
                {
                    "id": str(audit_id),
                    "business_id": str(business_id),
                    "client_id": str(client_id) if client_id else None,
                    "actor_user_id": str(actor_user_id),
                    "operation": operation,
                    "hindsight_bank_id": hindsight_bank_id,
                    "hindsight_memory_id": hindsight_memory_id,
                    "hindsight_operation_id": hindsight_operation_id,
                    "status": status,
                    "request_summary": request_summary[:500] if request_summary else None,
                    "error_message": error_message[:1000] if error_message else None,
                }
            )
            .execute()
        )
        return MemoryAuditRecord.model_validate(res.data[0])

    def list_memory_audit(
        self,
        ctx: WorkspaceContext,
        client_id: UUID | None = None,
        limit: int = 50,
    ) -> list[MemoryAuditRecord]:
        if ctx.role == "client":
            return []

        query = (
            self._db.table("memory_audit")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .order("created_at", desc=True)
            .limit(limit)
        )
        if client_id is not None:
            query = query.eq("client_id", str(client_id))
        elif ctx.role == "employee":
            assign_res = (
                self._db.table("client_assignments")
                .select("client_id")
                .eq("business_id", str(ctx.business_id))
                .eq("user_id", str(ctx.user_id))
                .execute()
            )
            assigned_ids = [row["client_id"] for row in assign_res.data or []]
            if not assigned_ids:
                return []
            query = query.in_("client_id", assigned_ids)

        res = query.execute()
        return [MemoryAuditRecord.model_validate(row) for row in res.data or []]

    def _cleanup_archived_client_links(
        self,
        business_id: UUID,
        client_id: UUID,
        portal_user_id: str | None,
    ) -> bool:
        """Revoke pending invites, remove assignments, and suspend linked portal membership.

        Returns True when the portal user membership was transitioned to suspended.
        """
        suspended = False
        if portal_user_id:
            mem_res = (
                self._db.table("business_members")
                .update({"status": "suspended"})
                .eq("business_id", str(business_id))
                .eq("user_id", str(portal_user_id))
                .eq("role", "client")
                .eq("status", "active")
                .execute()
            )
            suspended = bool(mem_res.data)
        (
            self._db.table("business_invitations")
            .update({"status": "revoked"})
            .eq("business_id", str(business_id))
            .eq("client_id", str(client_id))
            .eq("status", "pending")
            .select(_INVITATION_SAFE_COLUMNS)
            .execute()
        )
        (
            self._db.table("client_assignments")
            .delete()
            .eq("business_id", str(business_id))
            .eq("client_id", str(client_id))
            .execute()
        )
        return suspended

    def _has_uncleaned_archive_links(
        self,
        business_id: UUID,
        client_id: UUID,
        portal_user_id: str | None,
    ) -> bool:
        pending_inv = (
            self._db.table("business_invitations")
            .select("id")
            .eq("business_id", str(business_id))
            .eq("client_id", str(client_id))
            .eq("status", "pending")
            .limit(1)
            .execute()
            .data
        )
        if pending_inv:
            return True
        leftover_asg = (
            self._db.table("client_assignments")
            .select("id")
            .eq("business_id", str(business_id))
            .eq("client_id", str(client_id))
            .limit(1)
            .execute()
            .data
        )
        if leftover_asg:
            return True
        if portal_user_id:
            active_portal = (
                self._db.table("business_members")
                .select("id")
                .eq("business_id", str(business_id))
                .eq("user_id", str(portal_user_id))
                .eq("role", "client")
                .eq("status", "active")
                .limit(1)
                .execute()
                .data
            )
            if active_portal:
                return True
        return False

    def archive_client(
        self,
        business_id: UUID,
        client_id: UUID,
    ) -> ClientArchiveResponse | None:
        now = datetime.now(timezone.utc)
        try:
            existing_rows = (
                self._db.table("clients")
                .select("id,business_id,status,portal_user_id,deleted_at")
                .eq("id", str(client_id))
                .eq("business_id", str(business_id))
                .limit(1)
                .execute()
                .data
            )
            if not existing_rows:
                return None

            existing = existing_rows[0]
            portal_user_id = existing.get("portal_user_id")
            portal_user_id_str = str(portal_user_id) if portal_user_id else None
            if existing.get("deleted_at") is not None:
                # Recover safely only if a prior interrupted archival left residual links.
                if not self._has_uncleaned_archive_links(
                    business_id, client_id, portal_user_id_str
                ):
                    return None
                self._cleanup_archived_client_links(
                    business_id, client_id, portal_user_id_str
                )
                return ClientArchiveResponse(
                    id=UUID(str(existing["id"])),
                    business_id=UUID(str(existing["business_id"])),
                    status="archived",
                    deleted_at=existing.get("deleted_at") or now,
                )

            prev_status = str(existing.get("status") or "active")
            if prev_status == "archived":
                prev_status = "active"

            res = (
                self._db.table("clients")
                .update({"deleted_at": now.isoformat(), "status": "archived"})
                .eq("id", str(client_id))
                .eq("business_id", str(business_id))
                .is_("deleted_at", "null")
                .execute()
            )
            if not res.data:
                # Concurrent archive won the optimistic lock.
                return None
            row = res.data[0]
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to archive client",
            ) from exc

        # Snapshot pre-archive links so partial cleanup failures roll back cleanly.
        assignment_rows: list[dict[str, Any]] = []
        revoked_invite_ids: list[str] = []
        suspended_portal = False
        deleted_assignments = False

        try:
            pending_invite_rows = (
                self._db.table("business_invitations")
                .select("id")
                .eq("business_id", str(business_id))
                .eq("client_id", str(client_id))
                .eq("status", "pending")
                .execute()
                .data
                or []
            )
            pending_invite_ids = [str(item["id"]) for item in pending_invite_rows]

            assignment_rows = (
                self._db.table("client_assignments")
                .select("id,business_id,client_id,user_id,assigned_by,created_at")
                .eq("business_id", str(business_id))
                .eq("client_id", str(client_id))
                .execute()
                .data
                or []
            )

            if portal_user_id_str:
                mem_res = (
                    self._db.table("business_members")
                    .update({"status": "suspended"})
                    .eq("business_id", str(business_id))
                    .eq("user_id", portal_user_id_str)
                    .eq("role", "client")
                    .eq("status", "active")
                    .execute()
                )
                suspended_portal = bool(mem_res.data)

            if pending_invite_ids:
                for chunk in _chunked(pending_invite_ids):
                    inv_res = (
                        self._db.table("business_invitations")
                        .update({"status": "revoked"})
                        .eq("business_id", str(business_id))
                        .eq("client_id", str(client_id))
                        .eq("status", "pending")
                        .in_("id", chunk)
                        .select(_INVITATION_SAFE_COLUMNS)
                        .execute()
                    )
                    revoked_invite_ids.extend(
                        str(item["id"]) for item in (inv_res.data or [])
                    )

            if assignment_rows:
                (
                    self._db.table("client_assignments")
                    .delete()
                    .eq("business_id", str(business_id))
                    .eq("client_id", str(client_id))
                    .execute()
                )
                deleted_assignments = True
        except APIError as exc:
            # Roll back in reverse order; keep client archived fail-closed if link restore fails.
            rollback_ok = True
            try:
                if deleted_assignments and assignment_rows:
                    self._db.table("client_assignments").insert(assignment_rows).execute()
                if revoked_invite_ids:
                    for chunk in _chunked(revoked_invite_ids):
                        (
                            self._db.table("business_invitations")
                            .update({"status": "pending"})
                            .eq("business_id", str(business_id))
                            .eq("client_id", str(client_id))
                            .eq("status", "revoked")
                            .in_("id", chunk)
                            .select(_INVITATION_SAFE_COLUMNS)
                            .execute()
                        )
                if suspended_portal and portal_user_id_str:
                    (
                        self._db.table("business_members")
                        .update({"status": "active"})
                        .eq("business_id", str(business_id))
                        .eq("user_id", portal_user_id_str)
                        .eq("role", "client")
                        .eq("status", "suspended")
                        .execute()
                    )
            except Exception:
                rollback_ok = False

            if rollback_ok:
                try:
                    (
                        self._db.table("clients")
                        .update({"deleted_at": None, "status": prev_status})
                        .eq("id", str(client_id))
                        .eq("business_id", str(business_id))
                        .execute()
                    )
                except Exception:
                    pass

            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to archive client cleanly",
            ) from exc

        return ClientArchiveResponse(
            id=UUID(str(row["id"])),
            business_id=UUID(str(row["business_id"])),
            status="archived",
            deleted_at=row.get("deleted_at") or now,
        )

    def _exact_count(self, query: Any) -> int:
        res = query.execute()
        return int(res.count) if res.count is not None else len(res.data or [])

    def get_dashboard_overview(
        self,
        ctx: WorkspaceContext,
    ) -> DashboardOverviewResponse:
        if ctx.role not in {"owner", "employee"}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Staff access required",
            )

        try:
            business = self.get_business(ctx.business_id)
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to load dashboard overview",
            ) from exc

        if business is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business workspace not found",
            )

        assigned_ids: list[str] | None = None
        if ctx.role == "employee":
            try:
                assigned_ids_raw: list[str] = []
                asg_offset = 0
                while True:
                    asg_batch = (
                        self._db.table("client_assignments")
                        .select("client_id")
                        .eq("business_id", str(ctx.business_id))
                        .eq("user_id", str(ctx.user_id))
                        .order("client_id")
                        .range(asg_offset, asg_offset + 999)
                        .execute()
                        .data
                        or []
                    )
                    assigned_ids_raw.extend(str(row["client_id"]) for row in asg_batch)
                    if len(asg_batch) < 1000:
                        break
                    asg_offset += 1000
                assigned_ids = list(dict.fromkeys(assigned_ids_raw))
            except APIError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to load dashboard overview",
                ) from exc
            if not assigned_ids:
                return DashboardOverviewResponse(
                    business_id=business.id,
                    role="employee",
                    hindsight_bank_id=business.hindsight_bank_id,
                    bank_status=business.bank_status,
                    clients=DashboardClientStats(total=0, active=0, inactive=0, archived=0),
                    recent_interactions_count=0,
                    recent_interactions=[],
                    pending_commitments_count=0,
                    awaiting_approval_count=0,
                    upcoming_commitments=[],
                    memory=DashboardMemorySummary(
                        total_events=0,
                        retained=0,
                        recalled=0,
                        reflected=0,
                        failed=0,
                        recent=[],
                    ),
                )

        try:
            client_rows: list[dict[str, Any]] = []
            if assigned_ids is None:
                offset = 0
                while True:
                    batch = (
                        self._db.table("clients")
                        .select("id,status,deleted_at")
                        .eq("business_id", str(ctx.business_id))
                        .order("id")
                        .range(offset, offset + 999)
                        .execute()
                        .data
                        or []
                    )
                    client_rows.extend(batch)
                    if len(batch) < 1000:
                        break
                    offset += 1000
            else:
                for chunk in _chunked(assigned_ids):
                    batch = (
                        self._db.table("clients")
                        .select("id,status,deleted_at")
                        .eq("business_id", str(ctx.business_id))
                        .in_("id", chunk)
                        .order("id")
                        .execute()
                        .data
                        or []
                    )
                    client_rows.extend(batch)

            active_client_ids = [
                str(r["id"])
                for r in client_rows
                if r.get("deleted_at") is None and r.get("status") != "archived"
            ]
            active_count = sum(
                1 for r in client_rows if r.get("deleted_at") is None and r.get("status") == "active"
            )
            inactive_count = sum(
                1 for r in client_rows if r.get("deleted_at") is None and r.get("status") == "inactive"
            )
            archived_count = sum(
                1 for r in client_rows if r.get("deleted_at") is not None or r.get("status") == "archived"
            )

            int_rows: list[dict[str, Any]] = []
            interaction_total = 0
            com_rows: list[dict[str, Any]] = []
            pending_commitments_total = 0
            awaiting_count = 0

            if active_client_ids:
                # Owner with zero archived clients queries directly without large IN(...) filters.
                if assigned_ids is None and archived_count == 0:
                    client_chunks: list[list[str] | None] = [None]
                else:
                    client_chunks = list(_chunked(active_client_ids))

                for chunk in client_chunks:
                    int_q = (
                        self._db.table("interactions")
                        .select("id,client_id,source_type,channel,title,occurred_at")
                        .eq("business_id", str(ctx.business_id))
                    )
                    int_cnt_q = (
                        self._db.table("interactions")
                        .select("id", count="exact", head=True)
                        .eq("business_id", str(ctx.business_id))
                    )
                    com_q = (
                        self._db.table("commitments")
                        .select("id,client_id,title,commitment_type,status,requires_approval,due_date")
                        .eq("business_id", str(ctx.business_id))
                        .in_("status", ["pending", "in_progress", "awaiting_approval", "approved"])
                    )
                    com_cnt_q = (
                        self._db.table("commitments")
                        .select("id", count="exact", head=True)
                        .eq("business_id", str(ctx.business_id))
                        .in_("status", ["pending", "in_progress", "awaiting_approval", "approved"])
                    )
                    await_cnt_q = (
                        self._db.table("commitments")
                        .select("id", count="exact", head=True)
                        .eq("business_id", str(ctx.business_id))
                        .eq("status", "awaiting_approval")
                    )
                    if chunk is not None:
                        int_q = int_q.in_("client_id", chunk)
                        int_cnt_q = int_cnt_q.in_("client_id", chunk)
                        com_q = com_q.in_("client_id", chunk)
                        com_cnt_q = com_cnt_q.in_("client_id", chunk)
                        await_cnt_q = await_cnt_q.in_("client_id", chunk)

                    int_rows.extend(
                        int_q.order("occurred_at", desc=True).limit(10).execute().data or []
                    )
                    interaction_total += self._exact_count(int_cnt_q)
                    com_rows.extend(
                        com_q.order("due_date", nullsfirst=False).limit(10).execute().data or []
                    )
                    pending_commitments_total += self._exact_count(com_cnt_q)
                    awaiting_count += self._exact_count(await_cnt_q)

                int_rows.sort(key=lambda r: _parse_iso_dt(r.get("occurred_at")), reverse=True)
                com_rows.sort(
                    key=lambda r: (
                        r.get("due_date") is None,
                        _parse_iso_dt(r.get("due_date"))
                        if r.get("due_date") is not None
                        else datetime.max.replace(tzinfo=timezone.utc),
                    )
                )

            audit_chunks: list[list[str] | None] = (
                [None] if assigned_ids is None else list(_chunked(assigned_ids))
            )
            audit_rows: list[dict[str, Any]] = []
            total_events = 0
            retained = 0
            recalled = 0
            reflected = 0
            failed = 0
            for chunk in audit_chunks:
                def _audit_base(head: bool = False, cid_chunk: list[str] | None = chunk):
                    q = (
                        self._db.table("memory_audit")
                        .select("id" if head else "*", count="exact" if head else None, head=head)
                        .eq("business_id", str(ctx.business_id))
                    )
                    if cid_chunk is not None:
                        q = q.in_("client_id", cid_chunk)
                    return q

                audit_rows.extend(
                    _audit_base(head=False).order("created_at", desc=True).limit(10).execute().data
                    or []
                )
                total_events += self._exact_count(_audit_base(head=True))
                retained += self._exact_count(
                    _audit_base(head=True).eq("operation", "retain").eq("status", "success")
                )
                recalled += self._exact_count(
                    _audit_base(head=True).eq("operation", "recall").eq("status", "success")
                )
                reflected += self._exact_count(
                    _audit_base(head=True).eq("operation", "reflect").eq("status", "success")
                )
                failed += self._exact_count(_audit_base(head=True).eq("status", "failed"))

            audit_rows.sort(key=lambda r: _parse_iso_dt(r.get("created_at")), reverse=True)
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to load dashboard overview",
            ) from exc

        recent_audits = [
            MemoryAuditRecord.model_validate(r).model_dump(mode="json") for r in audit_rows[:10]
        ]

        return DashboardOverviewResponse(
            business_id=business.id,
            role=ctx.role,  # type: ignore[arg-type]
            hindsight_bank_id=business.hindsight_bank_id,
            bank_status=business.bank_status,
            clients=DashboardClientStats(
                total=active_count + inactive_count,
                active=active_count,
                inactive=inactive_count,
                archived=archived_count,
            ),
            recent_interactions_count=interaction_total,
            recent_interactions=[
                DashboardInteractionSummary.model_validate(r) for r in int_rows[:10]
            ],
            pending_commitments_count=pending_commitments_total,
            awaiting_approval_count=awaiting_count,
            upcoming_commitments=[
                DashboardCommitmentSummary.model_validate(r) for r in com_rows[:10]
            ],
            memory=DashboardMemorySummary(
                total_events=total_events,
                retained=retained,
                recalled=recalled,
                reflected=reflected,
                failed=failed,
                recent=recent_audits,
            ),
        )
