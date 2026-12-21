from app.database.read_pool import reads
from hashlib import sha256
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Literal
from uuid import UUID, uuid4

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
from app.schemas.applications import (
    ActivationActionResponse,
    CompanyApplicationCreateRequest,
    CompanyApplicationResponse,
)
from app.schemas.auth import (
    ALL_ADMIN_CAPABILITIES,
    AccessKind,
    AdminCapability,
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
    ClientPortalClientSummary,
    ClientPortalCommitmentSummary,
    ClientPortalDocumentSummary,
    ClientPortalFeedbackRequest,
    ClientPortalInteractionSummary,
    ClientPortalOverviewResponse,
    ClientResponse,
    ConnectionRequestCreate,
    ConnectionRequestResponse,
    DashboardClientStats,
    DashboardCommitmentSummary,
    DashboardInteractionSummary,
    DashboardMemorySummary,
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
from app.schemas.reports import (
    ClientPublishedReportResponse,
    CompanyReportResponse,
    EmployeeSelfReportResponse,
    StaffPerformanceMetric,
)
from app.services.analytics_calc import compute_task_and_review_rates
from app.schemas.platform import (
    PlatformAiInsightsSummary,
    PlatformAnalyticsResponse,
    PlatformCompanySummary,
    PlatformEventResponse,
    PlatformInsightsResponse,
    PlatformOverviewResponse,
    PlatformProjectSummary,
    PlatformRiskItem,
    PlatformSystemHealth,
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
    TaskDecisionResponse,
    TaskResponse,
    TaskSubmissionResponse,
)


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
    # Concurrent PostgREST reads use separate pooled connections. Avoid sharing
    # HTTP/2 stream state between worker threads.
    import httpx
    transport = httpx.Client(http2=False, timeout=30, limits=httpx.Limits(
        max_connections=60, max_keepalive_connections=16, keepalive_expiry=30))
    return create_client(url, service_role_key, options=ClientOptions(httpx_client=transport))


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
        conflict = "Could not create a new account. If you already registered, sign in with your existing password."
        try:
            response = self._anon.auth.sign_up(
                {
                    "email": email.lower(),
                    "password": password,
                    "options": {"data": {"full_name": full_name}},
                }
            )
        except AuthApiError as exc:
            if exc.code in {"user_already_exists", "email_exists"}:
                raise HTTPException(409, conflict) from exc
            if exc.status == 429:
                raise HTTPException(429, "Registration is temporarily rate limited. Please try again later.") from exc
            raise HTTPException(400, "Unable to register. Check your email and password.") from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Registration service unavailable. Please try again later.",
            ) from exc

        if not response.user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Registration did not return a valid user",
            )

        # Supabase may mask repeat signups with a synthetic user and no identities.
        # That ID cannot be used as an auth.users foreign key.
        if not response.session and not response.user.identities:
            raise HTTPException(409, conflict)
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
            is_founder=True,
            access_kind="admin",
            job=None,
            held=False,
            capabilities=list(ALL_ADMIN_CAPABILITIES),
        )
        return biz, membership

    def _resolve_business_access_maps(
        self, business_id: UUID | None = None, user_id: UUID | None = None
    ) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[tuple[str, str], set[AdminCapability]]]:
        def scoped(table: str, columns: str):
            query = self._db.table(table).select(columns)
            if business_id:
                query = query.eq("business_id", str(business_id))
            if user_id:
                query = query.eq("user_id", str(user_id))
            return query.execute().data or []

        ma_rows = scoped("member_access", "business_id,user_id,base_role,access_kind,job,held")
        grant_rows = scoped("admin_grants", "business_id,user_id,capability")
        ma_map: dict[tuple[str, str], dict[str, Any]] = {}
        for r in ma_rows:
            bid, uid = str(r["business_id"]), str(r["user_id"])
            if business_id and bid != str(business_id):
                continue
            if user_id and uid != str(user_id):
                continue
            ma_map[(bid, uid)] = r
        grant_map: dict[tuple[str, str], set[AdminCapability]] = {}
        for g in grant_rows:
            bid, uid = str(g["business_id"]), str(g["user_id"])
            if business_id and bid != str(business_id):
                continue
            if user_id and uid != str(user_id):
                continue
            grant_map.setdefault((bid, uid), set()).add(g["capability"])
        return ma_map, grant_map

    def list_user_memberships(self, user_id: UUID) -> list[WorkspaceMembership]:
        res = (
            self._db.table("business_members")
            .select("role,status,businesses!business_members_business_id_fkey(id,name,slug,hindsight_bank_id,bank_status,created_by),"
                    "member_access(business_id,user_id,base_role,access_kind,job,held,"
                    "company_state!member_access_business_id_fkey(state),admin_grants(capability))")
            .eq("user_id", str(user_id))
            .eq("status", "active")
            .execute()
        )
        memberships: list[WorkspaceMembership] = []
        for row in res.data or []:
            biz = row.get("businesses")
            if not biz:
                continue
            bid = str(biz["id"])
            base_role = row["role"]
            is_founder = base_role == "owner" and str(biz.get("created_by") or "") == str(user_id)
            # Composite FKs scope both nested access and grants to this membership.
            access_rows = row.get("member_access") or []
            if len(access_rows) != 1:
                continue
            ma = access_rows[0]
            if (not ma or str(ma["business_id"]) != bid or str(ma["user_id"]) != str(user_id)
                    or ma["base_role"] != base_role or ma["held"] is not False
                    or (ma.get("company_state") or {}).get("state") != "active"):
                continue
            access_kind = ma["access_kind"]
            job = ma.get("job")
            held = False
            if is_founder or base_role == "owner":
                caps = list(ALL_ADMIN_CAPABILITIES)
            elif access_kind == "admin":
                caps = sorted({g["capability"] for g in ma["admin_grants"]})  # type: ignore[assignment]
            else:
                caps = []
            memberships.append(
                WorkspaceMembership(
                    business_id=UUID(bid),
                    business_name=biz["name"],
                    business_slug=biz["slug"],
                    hindsight_bank_id=biz["hindsight_bank_id"],
                    bank_status=biz["bank_status"],
                    role=base_role,
                    status=row["status"],
                    is_founder=is_founder,
                    access_kind=access_kind,
                    job=job,
                    held=held,
                    capabilities=caps,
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
        biz = self.get_business(business_id)
        founder_id = str(biz.created_by) if biz else ""
        res = (
            self._db.table("business_members")
            .select("id,business_id,user_id,role,status,created_at,users!business_members_user_id_fkey(email,full_name)")
            .eq("business_id", str(business_id))
            .order("created_at")
            .execute()
        )
        ma_map, grant_map = self._resolve_business_access_maps(business_id=business_id)
        members: list[BusinessMemberResponse] = []
        for row in res.data or []:
            user_info = row.get("users") or {}
            bid = str(row["business_id"])
            uid = str(row["user_id"])
            base_role = row["role"]
            is_founder = base_role == "owner" and uid == founder_id
            ma = ma_map.get((bid, uid))
            if ma is None:
                access_kind: AccessKind = (
                    "admin" if base_role == "owner" else ("client" if base_role == "client" else "employee")
                )
                job: EmployeeSpecialty | None = "general" if access_kind == "employee" else None
                held = row["status"] != "active"
            else:
                access_kind = ma["access_kind"]
                job = ma.get("job")
                held = bool(ma.get("held", False))
            if is_founder or base_role == "owner":
                caps = list(ALL_ADMIN_CAPABILITIES)
            elif access_kind == "admin":
                caps = sorted(grant_map.get((bid, uid), set()))  # type: ignore[assignment]
            else:
                caps = []
            members.append(
                BusinessMemberResponse(
                    id=UUID(str(row["id"])),
                    business_id=UUID(bid),
                    user_id=UUID(uid),
                    email=user_info.get("email", ""),
                    full_name=user_info.get("full_name", ""),
                    role=base_role,
                    status=row["status"],
                    is_founder=is_founder,
                    access_kind=access_kind,
                    job=job,
                    held=held,
                    capabilities=caps,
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
        grant_admin: bool = False,
        capabilities: list[AdminCapability] | None = None,
        specialty: EmployeeSpecialty | None = None,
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
        invited_access_kind: Literal["standard", "admin"] = "admin" if grant_admin else "standard"
        invited_caps = sorted(set(capabilities or [])) if grant_admin else []
        invited_job = None if (role == "client" or grant_admin) else (specialty or "general")
        res = (
            self._db.table("business_invitations")
            .insert(
                {
                    "id": str(inv_id),
                    "business_id": str(business_id),
                    "email": email.lower(),
                    "role": role,
                    "client_id": str(client_id) if client_id else None,
                    "invited_access_kind": invited_access_kind,
                    "invited_job": invited_job,
                    "invited_capabilities": invited_caps,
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

    def _ctx_has_all_clients(self, ctx: WorkspaceContext) -> bool:
        return ctx.is_founder or ctx.role == "owner" or (
            ctx.access_kind == "admin" and "clients" in ctx.capabilities
        )

    def list_clients_for_context(self, ctx: WorkspaceContext) -> list[ClientResponse]:
        if self._ctx_has_all_clients(ctx):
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

        if ctx.access_kind == "admin":
            return []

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
        if self._ctx_has_all_clients(ctx):
            return client
        if ctx.access_kind == "admin":
            return None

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
        elif self._ctx_has_all_clients(ctx) or (ctx.access_kind == "admin" and "ai" in ctx.capabilities):
            pass
        elif ctx.access_kind == "admin":
            return []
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
        if self._ctx_has_all_clients(ctx):
            assigned_ids = None
        elif ctx.access_kind == "admin":
            assigned_ids = []
        elif ctx.role == "employee":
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
                        .select("id,client_id,source_type,channel,title,occurred_at", count="exact")
                        .eq("business_id", str(ctx.business_id))
                    )
                    com_q = (
                        self._db.table("commitments")
                        .select("id,client_id,title,commitment_type,status,requires_approval,due_date", count="exact")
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
                        com_q = com_q.in_("client_id", chunk)
                        await_cnt_q = await_cnt_q.in_("client_id", chunk)

                    interactions = reads.submit(int_q.order("occurred_at", desc=True).limit(10).execute)
                    commitments = reads.submit(com_q.order("due_date", nullsfirst=False).limit(10).execute)
                    awaiting_count += self._exact_count(await_cnt_q)
                    ints, coms = interactions.result(), commitments.result()
                    int_rows.extend(ints.data or [])
                    interaction_total += int(ints.count)
                    com_rows.extend(coms.data or [])
                    pending_commitments_total += int(coms.count)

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
                        .select("id" if head else "*", count="exact", head=head)
                        .eq("business_id", str(ctx.business_id))
                    )
                    if cid_chunk is not None:
                        q = q.in_("client_id", cid_chunk)
                    return q

                events = _audit_base().order("created_at", desc=True).limit(10).execute()
                recent = events.data or []
                audit_rows.extend(recent)
                total_events += int(events.count)
                if len(recent) == events.count:
                    successful = [row["operation"] for row in recent if row["status"] == "success"]
                    retained += successful.count("retain")
                    recalled += successful.count("recall")
                    reflected += successful.count("reflect")
                    failed += sum(row["status"] == "failed" for row in recent)
                    continue
                successes = [
                    reads.submit(self._exact_count, _audit_base(True).eq("operation", op).eq("status", "success"))
                    for op in ("retain", "recall", "reflect")
                ]
                failed += self._exact_count(_audit_base(True).eq("status", "failed"))
                retained += successes[0].result()
                recalled += successes[1].result()
                reflected += successes[2].result()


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

    def _safe_optional_select(self, table: str, columns: str = "*", limit: int = 1000) -> list[dict[str, Any]]:
        try:
            return self._db.table(table).select(columns).limit(limit).execute().data or []
        except APIError as exc:
            code = getattr(exc, "code", None)
            msg = str(exc)
            if code in {"PGRST205", "42P01"} or "Could not find the table" in msg or "does not exist" in msg:
                return []
            raise

    def is_platform_ceo(self, user_id: UUID) -> tuple[bool, datetime | None]:
        rows = self._safe_optional_select("platform_principal", "user_id,bound_at", limit=1)
        if not rows:
            return False, None
        row = rows[0]
        if str(row.get("user_id")) != str(user_id):
            return False, None
        bound_at = _parse_iso_dt(row.get("bound_at")) if row.get("bound_at") else None
        return True, bound_at

    def get_company_lifecycle_state(
        self, business_id: UUID
    ) -> Literal["activation_pending", "active", "suspended"]:
        try:
            res = (
                self._db.table("company_state")
                .select("state")
                .eq("business_id", str(business_id))
                .limit(1)
                .execute()
            )
            rows = res.data or []
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to resolve company lifecycle state",
            ) from exc
        if not rows or rows[0].get("state") not in {"active", "suspended", "activation_pending"}:
            raise HTTPException(status_code=503, detail="Company lifecycle state unavailable")
        return rows[0]["state"]

    def bind_platform_ceo(
        self,
        user_id: UUID,
        bound_by: str = "operator_cli",
        rotate: bool = False,
    ) -> datetime:
        res = self._db.rpc(
            "bind_platform_ceo",
            {"p_user_id": str(user_id), "p_bound_by": bound_by, "p_rotate": rotate},
        ).execute()
        data = res.data or []
        row = data[0] if isinstance(data, list) and data else (data if isinstance(data, dict) else {})
        return _parse_iso_dt(row.get("bound_at")) if row.get("bound_at") else datetime.now(timezone.utc)

    def get_account_state(self, user_id: UUID) -> tuple[Literal["active", "suspended"], datetime | None]:
        try:
            res = (
                self._db.table("account_state")
                .select("state,token_valid_after")
                .eq("user_id", str(user_id))
                .limit(1)
                .execute()
            )
            rows = res.data or []
        except APIError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to resolve account state",
            ) from exc

        if not rows or rows[0].get("state") not in ("active", "suspended"):
            raise HTTPException(status_code=503, detail="Account state unavailable")
        row = rows[0]
        state = row["state"]
        valid_after = _parse_iso_dt(row["token_valid_after"]) if row.get("token_valid_after") else None
        return state, valid_after

    def set_account_state(
        self,
        user_id: UUID,
        state: Literal["active", "suspended"],
        actor_id: UUID,
        reason: str,
        revoke_before: datetime | None = None,
    ) -> PlatformUserSummary:
        is_ceo, _ = self.is_platform_ceo(user_id)
        if is_ceo and state == "suspended":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Platform CEO cannot suspend their own active singleton binding",
            )

        user_row_res = (
            self._db.table("users")
            .select("id,email,full_name,created_at")
            .eq("id", str(user_id))
            .limit(1)
            .execute()
        )
        if not user_row_res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        user_row = user_row_res.data[0]

        now = datetime.now(timezone.utc)
        cutoff = revoke_before or (now if state == "suspended" else None)
        payload: dict[str, Any] = {
            "user_id": str(user_id),
            "state": state,
            "reason": reason.strip(),
            "changed_by": str(actor_id),
            "changed_at": now.isoformat(),
        }
        if cutoff is not None:
            payload["token_valid_after"] = cutoff.isoformat()
        self._db.table("account_state").upsert(payload, on_conflict="user_id").execute()

        members_cnt = (
            self._db.table("business_members")
            .select("user_id", count="exact", head=True)
            .eq("user_id", str(user_id))
            .execute()
        )
        return PlatformUserSummary(
            id=UUID(str(user_row["id"])),
            email=str(user_row["email"]),
            full_name=str(user_row["full_name"]),
            is_platform_ceo=is_ceo,
            account_state=state,
            membership_count=members_cnt.count or 0,
            state_changed_at=now,
            state_reason=reason.strip(),
            created_at=_parse_iso_dt(user_row.get("created_at")),
        )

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
        now = datetime.now(timezone.utc)
        row_payload = {
            "business_id": str(business_id) if business_id else None,
            "actor": str(actor) if actor else None,
            "actor_kind": actor_kind,
            "action": action,
            "object_kind": object_kind,
            "object_id": str(object_id) if object_id else None,
            "trace_id": str(trace_id),
            "result": result,
            "reason_code": reason_code,
            "metadata": metadata or {},
        }
        try:
            inserted = self._db.table("events").insert(row_payload).execute().data or []
        except APIError as exc:
            raise HTTPException(status_code=503, detail="Audit log unavailable") from exc
        if not inserted:
            raise HTTPException(status_code=503, detail="Audit event was not confirmed")
        return PlatformEventResponse.model_validate(inserted[0])

    def _build_risks_and_ai(
        self,
        companies: list[PlatformCompanySummary],
        pending_apps: int,
        mem_rows: list[dict[str, Any]],
        overdue_work: int,
        *,
        supabase_configured: bool,
        groq_configured: bool,
        hindsight_configured: bool,
        brevo_configured: bool,
        ceo_mfa_enforced: bool,
        environment: str,
    ) -> tuple[list[PlatformRiskItem], PlatformAiInsightsSummary, PlatformSystemHealth]:
        risks: list[PlatformRiskItem] = []
        suspended_cos = sum(1 for c in companies if c.lifecycle_state == "suspended")
        banks_unready = sum(1 for c in companies if c.bank_status != "ready")
        failed_mem = sum(1 for m in mem_rows if m.get("status") == "failed")

        if suspended_cos:
            risks.append(
                PlatformRiskItem(
                    code="suspended_companies",
                    severity="medium",
                    title="Companies on Hold",
                    detail=f"{suspended_cos} company workspace(s) are currently suspended.",
                    count=suspended_cos,
                )
            )
        if pending_apps:
            risks.append(
                PlatformRiskItem(
                    code="pending_applications",
                    severity="low",
                    title="Company Applications Awaiting Review",
                    detail=f"{pending_apps} application(s) await CEO approval or rejection.",
                    count=pending_apps,
                )
            )
        if overdue_work:
            risks.append(
                PlatformRiskItem(
                    code="overdue_work",
                    severity="high",
                    title="Overdue Scheduled Work",
                    detail=f"{overdue_work} open item(s) are past their due date.",
                    count=overdue_work,
                )
            )
        if failed_mem or banks_unready:
            risks.append(
                PlatformRiskItem(
                    code="memory_degraded",
                    severity="medium",
                    title="Memory Bank / Indexing Attention Needed",
                    detail=f"{banks_unready} bank(s) pending/failed; {failed_mem} memory audit failure(s).",
                    count=banks_unready + failed_mem,
                )
            )
        if not ceo_mfa_enforced:
            risks.append(
                PlatformRiskItem(
                    code="ceo_mfa_optional",
                    severity="low",
                    title="CEO AAL2 MFA Enforcement Disabled by Config",
                    detail="Enable CEO_REQUIRE_MFA=true after verifying hardware/TOTP enrollment on the CEO account.",
                    count=1,
                )
            )

        ai_summary = PlatformAiInsightsSummary(
            groq_configured=groq_configured,
            hindsight_configured=hindsight_configured,
            supabase_memory_configured=supabase_configured,
            total_memory_events=len(mem_rows),
            failed_memory_events=failed_mem,
            banks_pending_or_failed=banks_unready,
            note="Configuration status reflects backend settings; remote provider readiness requires live verified calls.",
        )
        system_health = PlatformSystemHealth(
            environment=environment,
            supabase_configured=supabase_configured,
            groq_configured=groq_configured,
            hindsight_configured=hindsight_configured,
            brevo_configured=brevo_configured,
            ceo_mfa_enforced=ceo_mfa_enforced,
        )
        return risks, ai_summary, system_health

    def list_platform_companies(
        self,
        state_filter: str | None = None,
        limit: int = 100,
    ) -> list[PlatformCompanySummary]:
        biz_rows = (
            self._db.table("businesses")
            .select("id,name,slug,industry,hindsight_bank_id,bank_status,created_by,created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
            .data
            or []
        )
        state_rows = {str(r["business_id"]): r for r in self._safe_optional_select("company_state", "*")}
        member_rows = self._db.table("business_members").select("business_id,status").execute().data or []
        client_rows = (
            self._db.table("clients")
            .select("business_id,deleted_at")
            .is_("deleted_at", "null")
            .execute()
            .data
            or []
        )
        member_counts: dict[str, int] = {}
        for m in member_rows:
            bid = str(m["business_id"])
            member_counts[bid] = member_counts.get(bid, 0) + 1
        client_counts: dict[str, int] = {}
        for c in client_rows:
            bid = str(c["business_id"])
            client_counts[bid] = client_counts.get(bid, 0) + 1

        results: list[PlatformCompanySummary] = []
        for b in biz_rows:
            bid = str(b["id"])
            st = state_rows.get(bid, {})
            lifecycle: Literal["activation_pending", "active", "suspended"] = st.get("state", "active")
            if state_filter and lifecycle != state_filter:
                continue
            results.append(
                PlatformCompanySummary(
                    id=UUID(bid),
                    name=str(b["name"]),
                    slug=str(b["slug"]),
                    industry=b.get("industry"),
                    hindsight_bank_id=str(b["hindsight_bank_id"]),
                    bank_status=b.get("bank_status", "pending"),
                    lifecycle_state=lifecycle,
                    origin=st.get("origin", "legacy"),
                    member_count=member_counts.get(bid, 0),
                    client_count=client_counts.get(bid, 0),
                    created_by=UUID(str(b["created_by"])),
                    created_at=_parse_iso_dt(b.get("created_at")),
                )
            )
        return results

    def update_platform_company_state(
        self,
        business_id: UUID,
        state: Literal["active", "suspended"],
        actor_id: UUID,
        reason: str,
        trace_id: UUID,
    ) -> PlatformCompanySummary:
        companies = [c for c in self.list_platform_companies(limit=500) if c.id == business_id]
        if not companies:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
        company = companies[0]
        state_rows = self._safe_optional_select("company_state", "business_id,state")
        if any(str(r["business_id"]) == str(business_id) for r in state_rows):
            try:
                self._db.table("company_state").update(
                    {"state": state, "changed_at": datetime.now(timezone.utc).isoformat()}
                ).eq("business_id", str(business_id)).execute()
            except APIError as exc:
                code = getattr(exc, "code", None)
                if code not in {"PGRST205", "42P01"}:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail="Failed to update company lifecycle state",
                    ) from exc
        self.record_audit_event(
            business_id=business_id,
            actor=actor_id,
            actor_kind="ceo",
            action=f"platform.company.{state}",
            object_kind="business",
            object_id=business_id,
            trace_id=trace_id,
            result="allowed",
            reason_code=reason[:120],
        )
        return company.model_copy(update={"lifecycle_state": state})

    def list_platform_users(self, limit: int = 100) -> list[PlatformUserSummary]:
        user_rows = (
            self._db.table("users")
            .select("id,email,full_name,created_at")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
            .data
            or []
        )
        principal_rows = self._safe_optional_select("platform_principal", "user_id", limit=1)
        ceo_uid = str(principal_rows[0]["user_id"]) if principal_rows else None
        state_map = {str(r["user_id"]): r for r in self._safe_optional_select("account_state", "*")}
        member_rows = self._db.table("business_members").select("user_id").execute().data or []
        counts: dict[str, int] = {}
        for m in member_rows:
            uid = str(m["user_id"])
            counts[uid] = counts.get(uid, 0) + 1

        summaries: list[PlatformUserSummary] = []
        for u in user_rows:
            uid = str(u["id"])
            st = state_map.get(uid, {})
            summaries.append(
                PlatformUserSummary(
                    id=UUID(uid),
                    email=str(u["email"]),
                    full_name=str(u["full_name"]),
                    is_platform_ceo=(ceo_uid == uid),
                    account_state="suspended" if st.get("state") == "suspended" else "active",
                    membership_count=counts.get(uid, 0),
                    state_changed_at=_parse_iso_dt(st["changed_at"]) if st.get("changed_at") else None,
                    state_reason=st.get("reason"),
                    created_at=_parse_iso_dt(u.get("created_at")),
                )
            )
        return summaries

    def list_platform_projects(self, limit: int = 100) -> list[PlatformProjectSummary]:
        proj_rows = self._safe_optional_select("projects", "*", limit=limit)
        if not proj_rows:
            return []
        biz_rows = self._db.table("businesses").select("id,name").execute().data or []
        biz_names = {str(b["id"]): str(b["name"]) for b in biz_rows}
        return [
            PlatformProjectSummary(
                id=UUID(str(p["id"])),
                business_id=UUID(str(p["business_id"])),
                business_name=biz_names.get(str(p["business_id"])),
                client_id=UUID(str(p["client_id"])),
                title=str(p["title"]),
                state=str(p["state"]),
                due_at=_parse_iso_dt(p["due_at"]) if p.get("due_at") else None,
            )
            for p in proj_rows
        ]

    def list_platform_events(
        self,
        limit: int = 100,
        result_filter: str | None = None,
    ) -> list[PlatformEventResponse]:
        try:
            q = self._db.table("events").select("*").order("id", desc=True).limit(limit)
            if result_filter:
                q = q.eq("result", result_filter)
            rows = q.execute().data or []
            return [PlatformEventResponse.model_validate(r) for r in rows]
        except APIError as exc:
            code = getattr(exc, "code", None)
            if code in {"PGRST205", "42P01"}:
                return []
            raise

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
        companies = self.list_platform_companies(limit=500)
        member_rows = self._db.table("business_members").select("role,status").execute().data or []
        client_cnt = (
            self._db.table("clients")
            .select("id", count="exact", head=True)
            .is_("deleted_at", "null")
            .execute()
            .count
            or 0
        )
        apps = self._safe_optional_select("company_requests", "state")
        pending_apps = sum(1 for a in apps if a.get("state") == "pending")

        projects = self._safe_optional_select("projects", "id,state")
        tasks = self._safe_optional_select("tasks", "state,due_at")
        mem_rows = self._db.table("memory_audit").select("status").execute().data or []
        events = self.list_platform_events(limit=25)

        now = datetime.now(timezone.utc)
        pending_work = sum(
            1 for t in tasks if t.get("state") in {"proposed", "pending", "assigned", "in_progress", "submitted", "changes_requested"}
        )
        completed_work = sum(1 for t in tasks if t.get("state") == "completed")
        overdue_work = sum(
            1
            for t in tasks
            if t.get("due_at")
            and t.get("state") not in {"completed", "cancelled", "rejected"}
            and _parse_iso_dt(t["due_at"]) < now
        )

        risks, ai_insights, system_health = self._build_risks_and_ai(
            companies,
            pending_apps,
            mem_rows,
            overdue_work,
            supabase_configured=supabase_configured,
            groq_configured=groq_configured,
            hindsight_configured=hindsight_configured,
            brevo_configured=brevo_configured,
            ceo_mfa_enforced=ceo_mfa_enforced,
            environment=environment,
        )

        return PlatformOverviewResponse(
            total_companies=len(companies),
            active_companies=sum(1 for c in companies if c.lifecycle_state == "active"),
            suspended_companies=sum(1 for c in companies if c.lifecycle_state == "suspended"),
            activation_pending_companies=sum(1 for c in companies if c.lifecycle_state == "activation_pending"),
            pending_applications=pending_apps,
            company_admins=sum(1 for m in member_rows if m.get("role") == "owner" and m.get("status") == "active"),
            employees=sum(1 for m in member_rows if m.get("role") == "employee" and m.get("status") == "active"),
            clients=client_cnt,
            active_projects=sum(1 for p in projects if p.get("state") == "active"),
            pending_work=pending_work,
            completed_work=completed_work,
            overdue_work=overdue_work,
            recent_activity=events[:10],
            operational_risks=risks,
            ai_insights=ai_insights,
            system_health=system_health,
            audit_history=events,
        )

    def get_platform_analytics(self) -> PlatformAnalyticsResponse:
        companies = self.list_platform_companies(limit=500)
        member_rows = self._db.table("business_members").select("role").execute().data or []
        apps = self._safe_optional_select("company_requests", "state")
        projects = self._safe_optional_select("projects", "state")
        tasks = self._safe_optional_select("tasks", "state")
        events = self.list_platform_events(limit=500)

        def _tally(rows: list[Any], key_fn) -> dict[str, int]:
            counts: dict[str, int] = {}
            for row in rows:
                k = str(key_fn(row))
                counts[k] = counts.get(k, 0) + 1
            return counts

        return PlatformAnalyticsResponse(
            companies_by_state=_tally(companies, lambda c: c.lifecycle_state),
            members_by_role=_tally(member_rows, lambda r: r.get("role", "unknown")),
            applications_by_state=_tally(apps, lambda r: r.get("state", "unknown")),
            projects_by_state=_tally(projects, lambda r: r.get("state", "unknown")),
            tasks_by_state=_tally(tasks, lambda r: r.get("state", "unknown")),
            audit_events_by_result=_tally(events, lambda e: e.result),
            definitions={
                "companies_by_state": "Count of businesses grouped by company_state lifecycle status (defaults to active for pre-0012 legacy rows).",
                "members_by_role": "Count of business_members rows grouped by base role.",
                "audit_events_by_result": "Recent immutable platform/tenant events grouped by outcome.",
            },
        )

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
        companies = self.list_platform_companies(limit=500)
        apps = self._safe_optional_select("company_requests", "state")
        pending_apps = sum(1 for a in apps if a.get("state") == "pending")
        tasks = self._safe_optional_select("tasks", "state,due_at")
        mem_rows = self._db.table("memory_audit").select("status").execute().data or []
        now = datetime.now(timezone.utc)
        overdue = sum(
            1
            for t in tasks
            if t.get("due_at")
            and t.get("state") not in {"completed", "cancelled", "rejected"}
            and _parse_iso_dt(t["due_at"]) < now
        )
        risks, ai_summary, system_health = self._build_risks_and_ai(
            companies,
            pending_apps,
            mem_rows,
            overdue,
            supabase_configured=supabase_configured,
            groq_configured=groq_configured,
            hindsight_configured=hindsight_configured,
            brevo_configured=brevo_configured,
            ceo_mfa_enforced=ceo_mfa_enforced,
            environment=environment,
        )
        return PlatformInsightsResponse(risks=risks, ai_summary=ai_summary, system_health=system_health)

    def _hydrate_application(self, row: dict[str, Any]) -> CompanyApplicationResponse:
        req_id = str(row["id"])
        applicant_id = str(row["applicant"])
        users = {
            str(u["id"]): u
            for u in (
                self._db.table("users")
                .select("id,email,full_name")
                .eq("id", applicant_id)
                .limit(1)
                .execute()
                .data
                or []
            )
        }
        user_info = users.get(applicant_id, {})
        cs_rows = [
            cs
            for cs in self._safe_optional_select("company_state", "business_id,request_id,state")
            if str(cs.get("request_id")) == req_id
        ]
        biz_id = UUID(str(cs_rows[0]["business_id"])) if cs_rows else None
        lifecycle = cs_rows[0].get("state") if cs_rows else None
        exp_at: datetime | None = None
        if biz_id and lifecycle == "activation_pending":
            links = [
                ln
                for ln in self._safe_optional_select("activation_links", "business_id,expires_at,closed_at")
                if str(ln.get("business_id")) == str(biz_id) and ln.get("closed_at") is None
            ]
            if links and links[0].get("expires_at"):
                exp_at = _parse_iso_dt(links[0]["expires_at"])

        return CompanyApplicationResponse(
            id=UUID(req_id),
            applicant=UUID(applicant_id),
            applicant_email=user_info.get("email"),
            applicant_name=user_info.get("full_name"),
            requested_name=str(row["requested_name"]),
            industry=row.get("industry"),
            contact_email=row.get("contact_email"),
            contact_phone=row.get("contact_phone"),
            description=row.get("description"),
            request_key=UUID(str(row["request_key"])),
            submitted_at=_parse_iso_dt(row.get("submitted_at")),
            state=row["state"],
            decided_by=UUID(str(row["decided_by"])) if row.get("decided_by") else None,
            decided_at=_parse_iso_dt(row["decided_at"]) if row.get("decided_at") else None,
            reason=row.get("reason"),
            business_id=biz_id,
            company_lifecycle_state=lifecycle,
            activation_expires_at=exp_at,
        )

    def submit_company_application(
        self,
        applicant_id: UUID,
        payload: CompanyApplicationCreateRequest,
    ) -> CompanyApplicationResponse:
        existing_key = (
            self._db.table("company_requests")
            .select("*")
            .eq("applicant", str(applicant_id))
            .eq("request_key", str(payload.request_key))
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing_key:
            return self._hydrate_application(existing_key[0])

        pending_rows = (
            self._db.table("company_requests")
            .select("id")
            .eq("applicant", str(applicant_id))
            .eq("state", "pending")
            .limit(1)
            .execute()
            .data
            or []
        )
        if pending_rows:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You already have a pending company application",
            )

        res = (
            self._db.table("company_requests")
            .insert(
                {
                    "applicant": str(applicant_id),
                    "requested_name": payload.company_name.strip(),
                    "industry": payload.industry.strip() if payload.industry else None,
                    "contact_email": str(payload.contact_email).lower() if payload.contact_email else None,
                    "contact_phone": payload.contact_phone.strip() if payload.contact_phone else None,
                    "description": payload.description.strip() if payload.description else None,
                    "request_key": str(payload.request_key),
                    "state": "pending",
                }
            )
            .execute()
            .data
            or []
        )
        if not res:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to submit application")
        return self._hydrate_application(res[0])

    def application_flags(self, applicant_id: UUID) -> tuple[bool, bool]:
        rows = (self._db.table("company_requests")
                .select("state,company_state(state)")
                .eq("applicant", str(applicant_id))
                .in_("state", ["pending", "approved"])
                .execute().data or [])
        return (
            any(r["state"] == "pending" for r in rows),
            any(r["state"] == "approved" and cs["state"] == "activation_pending"
                for r in rows for cs in r.get("company_state") or []),
        )

    def list_my_company_applications(self, applicant_id: UUID) -> list[CompanyApplicationResponse]:
        rows = (
            self._db.table("company_requests")
            .select("*")
            .eq("applicant", str(applicant_id))
            .order("submitted_at", desc=True)
            .limit(50)
            .execute()
            .data
            or []
        )
        return [self._hydrate_application(r) for r in rows]

    def withdraw_company_application(
        self,
        application_id: UUID,
        applicant_id: UUID,
        trace_id: UUID,
    ) -> CompanyApplicationResponse:
        now = datetime.now(timezone.utc)
        res = (
            self._db.table("company_requests")
            .update(
                {
                    "state": "withdrawn",
                    "decided_by": str(applicant_id),
                    "decided_at": now.isoformat(),
                    "reason": "Withdrawn by applicant",
                }
            )
            .eq("id", str(application_id))
            .eq("applicant", str(applicant_id))
            .eq("state", "pending")
            .execute()
            .data
            or []
        )
        if not res:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending applications owned by the caller can be withdrawn",
            )
        self.record_audit_event(
            business_id=None,
            actor=applicant_id,
            actor_kind="user",
            action="company.application.withdrawn",
            object_kind="company_request",
            object_id=application_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._hydrate_application(res[0])

    def list_platform_applications(
        self,
        state_filter: str | None = None,
        limit: int = 100,
    ) -> list[CompanyApplicationResponse]:
        q = self._db.table("company_requests").select("*").order("submitted_at", desc=True).limit(limit)
        if state_filter:
            q = q.eq("state", state_filter)
        rows = q.execute().data or []
        return [self._hydrate_application(r) for r in rows]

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
        existing = (
            self._db.table("company_requests")
            .select("*")
            .eq("id", str(application_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
        row = existing[0]
        if str(row["applicant"]) == str(ceo_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CEO cannot decide own application")

        if decision == "reject":
            clean_reason = (reason or "").strip()
            if not clean_reason:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Rejection reason is required",
                )
            if row["state"] == "rejected":
                return self._hydrate_application(row), False
            if row["state"] != "pending":
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application is already finalized")
            now = datetime.now(timezone.utc)
            updated = (
                self._db.table("company_requests")
                .update(
                    {
                        "state": "rejected",
                        "decided_by": str(ceo_id),
                        "decided_at": now.isoformat(),
                        "reason": clean_reason,
                    }
                )
                .eq("id", str(application_id))
                .eq("state", "pending")
                .execute()
                .data
                or []
            )
            if not updated:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application state conflict")
            self.record_audit_event(
                business_id=None,
                actor=ceo_id,
                actor_kind="ceo",
                action="platform.application.rejected",
                object_kind="company_request",
                object_id=application_id,
                trace_id=trace_id,
                result="allowed",
                reason_code=clean_reason[:120],
            )
            return self._hydrate_application(updated[0]), False

        # Approve (idempotent if already approved)
        if row["state"] == "approved":
            return self._hydrate_application(row), False
        if row["state"] != "pending":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application is already finalized")
        if not token_hash or not expires_at:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Activation digest required")

        business_id = new_uuid()
        slug = make_business_slug(str(row["requested_name"]), str(business_id))
        rpc_res = self._db.rpc(
            "approve_company_application",
            {
                "p_request_id": str(application_id),
                "p_ceo_id": str(ceo_id),
                "p_business_id": str(business_id),
                "p_slug": slug,
                "p_digest": token_hash,
                "p_expires_at": expires_at.isoformat(),
            },
        ).execute()
        data = rpc_res.data or []
        if not data:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application approval could not complete")
        newly_approved = not bool(data[0].get("already_approved", False))
        refreshed = (
            self._db.table("company_requests")
            .select("*")
            .eq("id", str(application_id))
            .limit(1)
            .execute()
            .data[0]
        )
        self.record_audit_event(
            business_id=UUID(str(data[0]["business_id"])),
            actor=ceo_id,
            actor_kind="ceo",
            action="platform.application.approved",
            object_kind="company_request",
            object_id=application_id,
            trace_id=trace_id,
            result="allowed",
            reason_code=(reason or "approved")[:120],
        )
        return self._hydrate_application(refreshed), newly_approved

    def accept_company_activation(
        self,
        actor_id: UUID,
        token_hash: str,
        trace_id: UUID,
    ) -> WorkspaceMembership:
        res = self._db.rpc(
            "accept_company_activation",
            {"p_actor": str(actor_id), "p_digest": token_hash},
        ).execute()
        rows = res.data or []
        if not rows:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This activation link is invalid, expired, revoked, or already used.",
            )
        biz_id = UUID(str(rows[0]["activated_business"]))
        self.record_audit_event(
            business_id=biz_id,
            actor=actor_id,
            actor_kind="user",
            action="company.activation.accepted",
            object_kind="business",
            object_id=biz_id,
            trace_id=trace_id,
            result="allowed",
        )
        memberships = self.list_user_memberships(actor_id)
        for m in memberships:
            if m.business_id == biz_id:
                return m
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activated workspace membership unavailable")

    def reissue_company_activation(
        self,
        business_id: UUID,
        ceo_id: UUID,
        token_hash: str,
        expires_at: datetime,
        trace_id: UUID,
    ) -> tuple[str, str, datetime]:
        cs_rows = (
            self._db.table("company_state")
            .select("business_id,founding_user,state")
            .eq("business_id", str(business_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not cs_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
        if cs_rows[0].get("state") != "activation_pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only activation_pending companies can reissue activation links",
            )
        self._db.rpc(
            "reissue_company_activation",
            {
                "p_business_id": str(business_id),
                "p_digest": token_hash,
                "p_expires_at": expires_at.isoformat(),
            },
        ).execute()
        biz = self.get_business(business_id)
        founder = self.get_user(UUID(str(cs_rows[0]["founding_user"])))
        self.record_audit_event(
            business_id=business_id,
            actor=ceo_id,
            actor_kind="ceo",
            action="platform.company.activation.reissued",
            object_kind="business",
            object_id=business_id,
            trace_id=trace_id,
            result="allowed",
        )
        return (founder.email if founder else "", biz.name if biz else "Workspace", expires_at)

    def revoke_company_activation(
        self,
        business_id: UUID,
        ceo_id: UUID,
        trace_id: UUID,
    ) -> ActivationActionResponse:
        now = datetime.now(timezone.utc)
        res = (
            self._db.table("activation_links")
            .update({"closed_at": now.isoformat(), "outcome": "revoked"})
            .eq("business_id", str(business_id))
            .is_("closed_at", "null")
            .execute()
            .data
            or []
        )
        if not res:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No open activation link found")
        self.record_audit_event(
            business_id=business_id,
            actor=ceo_id,
            actor_kind="ceo",
            action="platform.company.activation.revoked",
            object_kind="business",
            object_id=business_id,
            trace_id=trace_id,
            result="allowed",
        )
        return ActivationActionResponse(
            business_id=business_id,
            status="revoked",
            message="Open activation link revoked.",
        )

    def _active_admin_count(self, business_id: UUID, exclude_user_id: UUID | None = None) -> int:
        members = self.list_business_members(business_id)
        return sum(
            1
            for m in members
            if m.status == "active"
            and m.access_kind == "admin"
            and not m.held
            and (exclude_user_id is None or m.user_id != exclude_user_id)
        )

    def _get_member_or_404(self, business_id: UUID, target_user_id: UUID) -> BusinessMemberResponse:
        for m in self.list_business_members(business_id):
            if m.user_id == target_user_id:
                return m
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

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
        if target_user_id == actor_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot modify your own admin grants")
        member = self._get_member_or_404(business_id, target_user_id)
        if member.status != "active" or member.role == "client":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Target must be an active staff member")
        if member.is_founder:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Founder admin capabilities are immutable")
        requested = sorted(set(capabilities))
        if not actor_is_founder and not set(requested).issubset(set(actor_capabilities)):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot grant capabilities you do not hold")
        if not self._db.rpc("replace_admin_grants", {
            "p_business": str(business_id), "p_actor": str(actor_id), "p_target": str(target_user_id),
            "p_caps": requested, "p_trace": str(trace_id),
        }).execute().data:
            raise HTTPException(409, "Admin access changed. Refresh and try again.")
        return self._get_member_or_404(business_id, target_user_id)

    def revoke_admin_access(
        self,
        business_id: UUID,
        target_user_id: UUID,
        actor_id: UUID,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        if target_user_id == actor_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot revoke your own admin access")
        member = self._get_member_or_404(business_id, target_user_id)
        if member.is_founder:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Company founder cannot be stripped of admin access")
        if self._active_admin_count(business_id, exclude_user_id=target_user_id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Company must retain at least one active non-held administrator",
            )
        if not self._db.rpc("replace_admin_grants", {
            "p_business": str(business_id), "p_actor": str(actor_id), "p_target": str(target_user_id),
            "p_caps": None, "p_trace": str(trace_id),
        }).execute().data:
            raise HTTPException(409, "Admin access changed. Refresh and try again.")
        return self._get_member_or_404(business_id, target_user_id)

    def update_employee_specialty(
        self,
        business_id: UUID,
        target_user_id: UUID,
        job: EmployeeSpecialty,
        actor_id: UUID,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        member = self._get_member_or_404(business_id, target_user_id)
        if member.access_kind != "employee":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Specialty applies only to standard employees (never escalates or downgrades admins/clients)",
            )
        try:
            self._db.table("member_access").upsert(
                {
                    "business_id": str(business_id),
                    "user_id": str(target_user_id),
                    "base_role": member.role,
                    "access_kind": "employee",
                    "job": job,
                    "held": member.held,
                },
                on_conflict="business_id,user_id",
            ).execute()
        except APIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to update specialty") from exc

        self.record_audit_event(
            business_id=business_id,
            actor=actor_id,
            actor_kind="user",
            action="company.employee.specialty_updated",
            object_kind="member_access",
            object_id=target_user_id,
            trace_id=trace_id,
            result="allowed",
            metadata={"job": job},
        )
        return self._get_member_or_404(business_id, target_user_id)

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
        if target_user_id == actor_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot hold or unhold your own account")
        member = self._get_member_or_404(business_id, target_user_id)
        if member.is_founder and not actor_is_founder:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Delegated admins cannot hold the company founder")
        if held and member.access_kind == "admin" and self._active_admin_count(business_id, exclude_user_id=target_user_id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Company must retain at least one active non-held administrator",
            )
        try:
            self._db.table("member_access").upsert(
                {
                    "business_id": str(business_id),
                    "user_id": str(target_user_id),
                    "base_role": member.role,
                    "access_kind": member.access_kind,
                    "job": member.job,
                    "held": held,
                },
                on_conflict="business_id,user_id",
            ).execute()
        except APIError as exc:
            if getattr(exc, "code", None) == "23514":
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Administrator continuity constraint triggered") from exc
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to update member hold state") from exc

        self.record_audit_event(
            business_id=business_id,
            actor=actor_id,
            actor_kind="user",
            action="company.member.held" if held else "company.member.unheld",
            object_kind="member_access",
            object_id=target_user_id,
            trace_id=trace_id,
            result="allowed",
            reason_code=reason.strip()[:120],
        )
        return self._get_member_or_404(business_id, target_user_id)

    def _hydrate_connection_request(self, row: dict[str, Any]) -> ConnectionRequestResponse:
        biz = self.get_business(UUID(str(row["business_id"])))
        applicant_id = UUID(str(row["applicant"]))
        applicant_user = self.get_user(applicant_id)
        return ConnectionRequestResponse(
            id=UUID(str(row["id"])),
            business_id=UUID(str(row["business_id"])),
            business_name=biz.name if biz else None,
            applicant=applicant_id,
            applicant_email=applicant_user.email if applicant_user else None,
            applicant_name=applicant_user.full_name if applicant_user else None,
            kind=row["kind"],
            requested_job=row.get("requested_job"),
            message=row.get("message"),
            state=row["state"],
            submitted_at=_parse_iso_dt(row.get("submitted_at")),
            decided_by=UUID(str(row["decided_by"])) if row.get("decided_by") else None,
            decided_at=_parse_iso_dt(row["decided_at"]) if row.get("decided_at") else None,
            client_id=UUID(str(row["client_id"])) if row.get("client_id") else None,
            reason=row.get("reason"),
        )

    def submit_connection_request(
        self,
        applicant_id: UUID,
        payload: ConnectionRequestCreate,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        slug = payload.company_slug.strip().lower()
        biz_rows = self._db.table("businesses").select("id,slug").eq("slug", slug).limit(1).execute().data or []
        if not biz_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active company not found for supplied slug")
        biz_id = UUID(str(biz_rows[0]["id"]))
        if self.get_company_lifecycle_state(biz_id) != "active":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active company not found for supplied slug")
        existing_mem = (
            self._db.table("business_members")
            .select("id")
            .eq("business_id", str(biz_id))
            .eq("user_id", str(applicant_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing_mem:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You are already a member of this company")
        req_id = new_uuid()
        try:
            inserted = (
                self._db.table("connection_requests")
                .insert(
                    {
                        "id": str(req_id),
                        "business_id": str(biz_id),
                        "applicant": str(applicant_id),
                        "kind": payload.kind,
                        "requested_job": (payload.specialty or "general") if payload.kind == "employee" else None,
                        "message": payload.message.strip() if payload.message else None,
                        "state": "pending",
                    }
                )
                .execute()
                .data
                or []
            )
        except APIError as exc:
            if getattr(exc, "code", None) == "23505":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A pending connection request already exists for this company",
                ) from exc
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to submit connection request") from exc
        self.record_audit_event(
            business_id=biz_id,
            actor=applicant_id,
            actor_kind="user",
            action="company.connection_request.submitted",
            object_kind="connection_request",
            object_id=req_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._hydrate_connection_request(inserted[0])

    def list_my_connection_requests(self, applicant_id: UUID) -> list[ConnectionRequestResponse]:
        rows = (
            self._db.table("connection_requests")
            .select("*")
            .eq("applicant", str(applicant_id))
            .order("submitted_at", desc=True)
            .execute()
            .data
            or []
        )
        return [self._hydrate_connection_request(r) for r in rows]

    def withdraw_connection_request(
        self,
        request_id: UUID,
        applicant_id: UUID,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        rows = (
            self._db.table("connection_requests")
            .update({"state": "withdrawn"})
            .eq("id", str(request_id))
            .eq("applicant", str(applicant_id))
            .eq("state", "pending")
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending connection requests owned by the caller can be withdrawn",
            )
        rec = self._hydrate_connection_request(rows[0])
        self.record_audit_event(
            business_id=rec.business_id,
            actor=applicant_id,
            actor_kind="user",
            action="company.connection_request.withdrawn",
            object_kind="connection_request",
            object_id=request_id,
            trace_id=trace_id,
            result="allowed",
        )
        return rec

    def list_business_connection_requests(
        self,
        business_id: UUID,
        state_filter: str | None = None,
    ) -> list[ConnectionRequestResponse]:
        q = self._db.table("connection_requests").select("*").eq("business_id", str(business_id))
        if state_filter:
            q = q.eq("state", state_filter)
        rows = q.order("submitted_at", desc=True).limit(200).execute().data or []
        return [self._hydrate_connection_request(r) for r in rows]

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
        rows = (
            self._db.table("connection_requests")
            .select("*")
            .eq("id", str(request_id))
            .eq("business_id", str(business_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection request not found")
        rec = rows[0]
        applicant_id = UUID(str(rec["applicant"]))
        if applicant_id == actor_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot decide your own connection request")
        if rec["state"] != "pending":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Connection request already finalized")
        now = datetime.now(timezone.utc)
        if decision == "reject":
            clean_reason = (reason or "").strip()
            if not clean_reason:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection reason is required")
            updated = (
                self._db.table("connection_requests")
                .update(
                    {
                        "state": "rejected",
                        "decided_by": str(actor_id),
                        "decided_at": now.isoformat(),
                        "reason": clean_reason,
                    }
                )
                .eq("id", str(request_id))
                .eq("state", "pending")
                .execute()
                .data
                or []
            )
            if not updated:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Connection request already finalized")
            self.record_audit_event(
                business_id=business_id,
                actor=actor_id,
                actor_kind="user",
                action="company.connection_request.rejected",
                object_kind="connection_request",
                object_id=request_id,
                trace_id=trace_id,
                result="allowed",
                reason_code=clean_reason[:120],
            )
            return self._hydrate_connection_request(updated[0])

        if rec["kind"] == "client":
            if client_id is None:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="client_id is required")
            client_rows = (
                self._db.table("clients")
                .select("id,portal_user_id,deleted_at,status")
                .eq("id", str(client_id))
                .eq("business_id", str(business_id))
                .limit(1)
                .execute()
                .data
                or []
            )
            if not client_rows or client_rows[0].get("deleted_at") is not None or client_rows[0].get("status") == "archived":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target client not found")
            if client_rows[0].get("portal_user_id") is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Target client already has a portal user")
        try:
            updated = self._db.rpc("approve_connection", {
                "p_business": str(business_id), "p_request": str(request_id), "p_actor": str(actor_id),
                "p_client": str(client_id) if client_id else None, "p_job": specialty,
                "p_reason": (reason or "Approved by Company Admin").strip(), "p_trace": str(trace_id),
            }).execute().data or []
            if not updated:
                raise HTTPException(status_code=409, detail="Connection request or access has changed")
        except APIError as exc:
            if getattr(exc, "code", None) in {"23505", "23514"}:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Applicant membership or client link conflict") from exc
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to approve connection request") from exc

        return self._hydrate_connection_request(updated[0])

    def _build_employee_profile_from_member(
        self,
        member: BusinessMemberResponse,
        clients_by_id: dict[str, str],
        asg_rows: list[dict[str, Any]],
        task_rows: list[dict[str, Any]],
        event_rows: list[dict[str, Any]],
    ) -> EmployeeProfileResponse:
        uid = str(member.user_id)
        assigned_clients = [
            {"id": str(a["client_id"]), "name": clients_by_id.get(str(a["client_id"]), "Client"), "status": "active"}
            for a in asg_rows
            if str(a.get("user_id")) == uid and str(a.get("client_id")) in clients_by_id
        ]
        user_tasks = [t for t in task_rows if str(t.get("assignee")) == uid]
        open_workload = sum(
            1 for t in user_tasks if t.get("state") in {"pending", "assigned", "in_progress", "submitted", "changes_requested", "approved"}
        )
        completed_tasks = sum(1 for t in user_tasks if t.get("state") == "completed")
        proj_ids = {t.get("project_id") for t in user_tasks if t.get("project_id")}
        recent = [
            {
                "id": str(ev.get("id")),
                "action": ev.get("action"),
                "object_kind": ev.get("object_kind"),
                "created_at": ev.get("occurred_at"),
            }
            for ev in event_rows
            if str(ev.get("actor")) == uid
        ][:15]
        return EmployeeProfileResponse(
            user_id=member.user_id,
            business_id=member.business_id,
            email=member.email,
            full_name=member.full_name,
            job=member.job,
            account_status=member.status,
            held=member.held,
            access_kind=member.access_kind,
            capabilities=member.capabilities,
            assigned_clients=assigned_clients,
            assigned_projects_count=len(proj_ids),
            assigned_tasks_count=len(user_tasks),
            open_workload=open_workload,
            completed_tasks=completed_tasks,
            recent_activity=recent,
        )

    def list_employee_profiles(self, business_id: UUID) -> list[EmployeeProfileResponse]:
        members = [m for m in self.list_business_members(business_id) if m.role != "client"]
        client_rows = (
            self._db.table("clients")
            .select("id,name")
            .eq("business_id", str(business_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .execute()
            .data
            or []
        )
        clients_by_id = {str(r["id"]): str(r["name"]) for r in client_rows}
        asg_rows = (
            self._db.table("client_assignments")
            .select("client_id,user_id")
            .eq("business_id", str(business_id))
            .execute()
            .data
            or []
        )
        task_rows = [t for t in self._safe_optional_select("tasks", "id,project_id,assignee,state,business_id") if str(t.get("business_id")) == str(business_id)]
        event_rows = [ev for ev in self._safe_optional_select("events", "id,business_id,actor,action,object_kind,occurred_at") if str(ev.get("business_id")) == str(business_id)]
        profiles = [
            self._build_employee_profile_from_member(m, clients_by_id, asg_rows, task_rows, event_rows)
            for m in members
        ]
        profiles.sort(key=lambda p: p.full_name.lower())
        return profiles

    def get_employee_profile(self, business_id: UUID, target_user_id: UUID) -> EmployeeProfileResponse | None:
        for prof in self.list_employee_profiles(business_id):
            if prof.user_id == target_user_id:
                return prof
        return None

    def get_client_portal_overview(self, ctx: WorkspaceContext) -> ClientPortalOverviewResponse:
        if ctx.role != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client portal access required")
        biz = self.get_business(ctx.business_id)
        if not biz:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
        client_rows = (
            self._db.table("clients")
            .select("id,name,company_name,status")
            .eq("business_id", str(ctx.business_id))
            .eq("portal_user_id", str(ctx.user_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .limit(1)
            .execute()
            .data
            or []
        )
        if not client_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active portal client profile linked")
        c = client_rows[0]
        cid = str(c["id"])

        int_rows = (
            self._db.table("interactions")
            .select("id,title,channel,content,occurred_at")
            .eq("business_id", str(ctx.business_id))
            .eq("client_id", cid)
            .eq("is_shared_with_client", True)
            .order("occurred_at", desc=True)
            .limit(30)
            .execute()
            .data
            or []
        )
        com_rows = (
            self._db.table("commitments")
            .select("id,title,status,due_date")
            .eq("business_id", str(ctx.business_id))
            .eq("client_id", cid)
            .eq("is_shared_with_client", True)
            .order("due_date", nullsfirst=False)
            .limit(30)
            .execute()
            .data
            or []
        )
        doc_rows = (
            self._db.table("documents")
            .select("id,file_name,file_type,verified_at,extracted_text")
            .eq("business_id", str(ctx.business_id))
            .eq("client_id", cid)
            .eq("is_shared_with_client", True)
            .eq("extraction_status", "verified")
            .order("verified_at", desc=True)
            .limit(30)
            .execute()
            .data
            or []
        )
        proj_rows = [
            {
                "id": str(p["id"]),
                "name": p.get("title") or p.get("name"),
                "status": p.get("state") or p.get("status"),
                "published_summary": p.get("published_summary"),
            }
            for p in (self._db.table("projects")
                      .select("id,business_id,client_id,title,state,published_at,published_summary")
                      .eq("business_id", str(ctx.business_id)).eq("client_id", cid)
                      .execute().data or [])
            if str(p.get("business_id")) == str(ctx.business_id)
            and str(p.get("client_id")) == cid
            and p.get("published_at") is not None
            and p.get("state") in {"active", "closed"}
        ]

        return ClientPortalOverviewResponse(
            business_id=biz.id,
            business_name=biz.name,
            business_slug=biz.slug,
            client=ClientPortalClientSummary(
                id=UUID(cid),
                name=str(c["name"]),
                company_name=c.get("company_name"),
                status=str(c["status"]),
            ),
            shared_interactions=[
                ClientPortalInteractionSummary(
                    id=UUID(str(r["id"])),
                    title=r.get("title"),
                    channel=str(r.get("channel") or "portal"),
                    content=str(r["content"]),
                    occurred_at=_parse_iso_dt(r.get("occurred_at")),
                )
                for r in int_rows
            ],
            shared_commitments=[
                ClientPortalCommitmentSummary(
                    id=UUID(str(r["id"])),
                    title=str(r["title"]),
                    status=str(r["status"]),
                    due_date=_parse_iso_dt(r["due_date"]) if r.get("due_date") else None,
                )
                for r in com_rows
            ],
            shared_documents=[
                ClientPortalDocumentSummary(
                    id=UUID(str(r["id"])),
                    file_name=str(r["file_name"]),
                    file_type=str(r["file_type"]),
                    verified_at=_parse_iso_dt(r["verified_at"]) if r.get("verified_at") else None,
                    extracted_text=r.get("extracted_text"),
                )
                for r in doc_rows
            ],
            shared_projects=proj_rows,
        )

    def submit_client_portal_feedback(
        self,
        ctx: WorkspaceContext,
        payload: ClientPortalFeedbackRequest,
    ) -> ClientPortalInteractionSummary:
        if ctx.role != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client portal access required")
        client_rows = (
            self._db.table("clients")
            .select("id")
            .eq("business_id", str(ctx.business_id))
            .eq("portal_user_id", str(ctx.user_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .limit(1)
            .execute()
            .data
            or []
        )
        if not client_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active portal client profile linked")
        cid = str(client_rows[0]["id"])
        now = datetime.now(timezone.utc)
        rec_id = new_uuid()
        inserted = (
            self._db.table("interactions")
            .insert(
                {
                    "id": str(rec_id),
                    "business_id": str(ctx.business_id),
                    "client_id": cid,
                    "created_by": str(ctx.user_id),
                    "source_type": "portal",
                    "channel": payload.category,
                    "title": payload.title.strip(),
                    "content": payload.content.strip(),
                    "occurred_at": now.isoformat(),
                    "is_shared_with_client": True,
                }
            )
            .execute()
            .data
            or []
        )
        row = inserted[0]
        return ClientPortalInteractionSummary(
            id=UUID(str(row["id"])),
            title=row.get("title"),
            channel=str(row.get("channel") or payload.category),
            content=str(row["content"]),
            occurred_at=_parse_iso_dt(row.get("occurred_at")),
        )

    def _pg_project_leaf_stats(self, business_id: UUID, project_id: UUID) -> tuple[int, int, int, set[str]]:
        task_rows = (
            self._db.table("tasks")
            .select("id,parent_id,state")
            .eq("business_id", str(business_id))
            .eq("project_id", str(project_id))
            .execute()
            .data
            or []
        )
        valid = [t for t in task_rows if t.get("state") not in {"rejected", "cancelled"}]
        parent_ids = {str(t["parent_id"]) for t in valid if t.get("parent_id")}
        leafs = [t for t in valid if str(t["id"]) not in parent_ids]
        total = len(leafs)
        completed = sum(1 for t in leafs if t.get("state") == "completed")
        pct = int((completed * 100) / total) if total > 0 else 0
        return total, completed, pct, parent_ids

    def _pg_hydrate_project(self, p: dict[str, Any], clients_by_id: dict[str, str] | None = None) -> ProjectResponse:
        bid = UUID(str(p["business_id"]))
        pid = UUID(str(p["id"]))
        cid = str(p["client_id"])
        total, completed, pct, _ = self._pg_project_leaf_stats(bid, pid)
        cname = clients_by_id.get(cid) if clients_by_id else None
        if cname is None:
            c_rows = (
                self._db.table("clients")
                .select("name")
                .eq("id", cid)
                .eq("business_id", str(bid))
                .limit(1)
                .execute()
                .data
                or []
            )
            cname = c_rows[0]["name"] if c_rows else None
        return ProjectResponse(
            id=pid,
            business_id=bid,
            client_id=UUID(cid),
            client_name=cname,
            title=str(p["title"]),
            description=p.get("description"),
            state=p["state"],
            proposed_by=UUID(str(p["proposed_by"])),
            decided_by=UUID(str(p["decided_by"])) if p.get("decided_by") else None,
            decided_at=_parse_iso_dt(p["decided_at"]) if p.get("decided_at") else None,
            decision_reason=p.get("decision_reason"),
            due_at=_parse_iso_dt(p["due_at"]) if p.get("due_at") else None,
            published_at=_parse_iso_dt(p["published_at"]) if p.get("published_at") else None,
            published_summary=p.get("published_summary"),
            version=int(p.get("version") or 1),
            leaf_tasks_total=total,
            leaf_tasks_completed=completed,
            progress_percent=pct,
        )

    def _pg_hydrate_task(self, t: dict[str, Any], parent_ids: set[str]) -> TaskResponse:
        tid = str(t["id"])
        st = t["state"]
        review_outcome: DecisionOutcome | None = (
            "approved" if st in {"approved", "completed"} else ("changes_requested" if st == "changes_requested" else None)
        )
        return TaskResponse(
            id=UUID(tid),
            business_id=UUID(str(t["business_id"])),
            project_id=UUID(str(t["project_id"])),
            parent_id=UUID(str(t["parent_id"])) if t.get("parent_id") else None,
            milestone_id=UUID(str(t["milestone_id"])) if t.get("milestone_id") else None,
            author=UUID(str(t["author"])),
            assignee=UUID(str(t["assignee"])) if t.get("assignee") else None,
            title=str(t["title"]),
            description=t.get("description"),
            due_at=_parse_iso_dt(t["due_at"]) if t.get("due_at") else None,
            state=st,
            version=int(t.get("version") or 1),
            revision=int(t.get("revision") or 0),
            review_outcome=review_outcome,
            completed_at=_parse_iso_dt(t["completed_at"]) if t.get("completed_at") else None,
            published_at=_parse_iso_dt(t["published_at"]) if t.get("published_at") else None,
            is_leaf=(tid not in parent_ids),
        )

    def _pg_record_task_event(self, t: dict[str, Any], actor: UUID, action: str, trace_id: UUID) -> None:
        bid = UUID(str(t["business_id"]))
        pid = UUID(str(t["project_id"]))
        tid = UUID(str(t["id"]))
        ev = self.record_audit_event(
            business_id=bid,
            actor=actor,
            actor_kind="user",
            action=action,
            object_kind="task",
            object_id=tid,
            trace_id=trace_id,
            result="allowed",
        )
        _, _, _, parent_ids = self._pg_project_leaf_stats(bid, pid)
        try:
            self._db.table("task_events").insert(
                {
                    "business_id": str(bid),
                    "project_id": str(pid),
                    "task_id": str(tid),
                    "event_id": ev.id,
                    "version": int(t.get("version") or 1),
                    "state": t["state"],
                    "revision": int(t.get("revision") or 0),
                    "due_at": t.get("due_at"),
                    "assignee": str(t["assignee"]) if t.get("assignee") else None,
                    "is_leaf": str(tid) not in parent_ids,
                }
            ).execute()
        except APIError as exc:
            raise HTTPException(status_code=503, detail="Task event was not recorded") from exc

    def _pg_is_active_project_staff(self, business_id: UUID, project_id: UUID, user_id: UUID) -> bool:
        rows = (
            self._db.table("project_staff")
            .select("user_id")
            .eq("business_id", str(business_id))
            .eq("project_id", str(project_id))
            .eq("user_id", str(user_id))
            .is_("ended_at", "null")
            .limit(1)
            .execute()
            .data
            or []
        )
        return bool(rows)

    def _pg_require_project_access(self, ctx: WorkspaceContext, project_id: UUID) -> dict[str, Any]:
        rows = (
            self._db.table("projects")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        p = rows[0]
        if ctx.is_founder or ctx.role == "owner":
            return p
        if ctx.access_kind == "admin":
            if any(c in ctx.capabilities for c in ("projects", "assign", "review", "publish", "reports")):
                return p
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin lacks project capability")
        if ctx.role == "employee":
            if self.get_client_for_context(ctx, UUID(str(p["client_id"]))) is None:
                raise HTTPException(status_code=403, detail="Client assignment required")
            if self._pg_is_active_project_staff(ctx.business_id, project_id, ctx.user_id) or (p["state"] == "proposed" and str(p["proposed_by"]) == str(ctx.user_id)):
                return p
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee is not assigned to this project")
        c_rows = (
            self._db.table("clients")
            .select("portal_user_id")
            .eq("id", str(p["client_id"]))
            .eq("business_id", str(ctx.business_id))
            .neq("status", "archived")
            .is_("deleted_at", "null")
            .limit(1)
            .execute()
            .data
            or []
        )
        if (
            not c_rows
            or str(c_rows[0].get("portal_user_id") or "") != str(ctx.user_id)
            or p.get("published_at") is None
            or p.get("state") not in {"active", "closed"}
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client access denied to project")
        return p

    def list_projects(self, ctx: WorkspaceContext) -> list[ProjectResponse]:
        all_projs = (
            self._db.table("projects")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .order("created_at", desc=True)
            .limit(200)
            .execute()
            .data
            or []
        )
        if ctx.is_founder or ctx.role == "owner":
            visible = all_projs
        elif ctx.access_kind == "admin":
            if any(c in ctx.capabilities for c in ("projects", "review", "publish")):
                visible = all_projs
            else:
                visible = []
        elif ctx.role == "employee":
            staff_rows = (
                self._db.table("project_staff")
                .select("project_id")
                .eq("business_id", str(ctx.business_id))
                .eq("user_id", str(ctx.user_id))
                .is_("ended_at", "null")
                .execute()
                .data
                or []
            )
            staff_pids = {str(r["project_id"]) for r in staff_rows}
            assigned_clients = {str(c.id) for c in self.list_clients_for_context(ctx)}
            visible = [
                p for p in all_projs
                if str(p["client_id"]) in assigned_clients and (
                    str(p["id"]) in staff_pids or (p["state"] == "proposed" and str(p["proposed_by"]) == str(ctx.user_id))
                )
            ]
        else:
            c_rows = (
                self._db.table("clients")
                .select("id")
                .eq("business_id", str(ctx.business_id))
                .eq("portal_user_id", str(ctx.user_id))
                .is_("deleted_at", "null")
                .neq("status", "archived")
                .execute()
                .data
                or []
            )
            linked_ids = {str(r["id"]) for r in c_rows}
            visible = [
                p for p in all_projs
                if str(p["client_id"]) in linked_ids
                and p.get("published_at") is not None
                and p.get("state") in {"active", "closed"}
            ]
        clients_rows = (
            self._db.table("clients")
            .select("id,name")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        clients_by_id = {str(r["id"]): str(r["name"]) for r in clients_rows}
        projects = [self._pg_hydrate_project(p, clients_by_id) for p in visible]
        return [self._client_project(p) for p in projects] if ctx.role == "client" else projects

    @staticmethod
    def _client_project(project: ProjectResponse) -> ProjectResponse:
        return project.model_copy(update={
            "description": project.published_summary, "decision_reason": None,
            "decided_by": None, "decided_at": None, "proposed_by": None,
        })

    def create_project(
        self, ctx: WorkspaceContext, payload: ProjectCreateRequest, trace_id: UUID
    ) -> ProjectResponse:
        c_rows = (
            self._db.table("clients")
            .select("id")
            .eq("id", str(payload.client_id))
            .eq("business_id", str(ctx.business_id))
            .is_("deleted_at", "null")
            .neq("status", "archived")
            .limit(1)
            .execute()
            .data
            or []
        )
        if not c_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target client not found")
        is_admin = ctx.is_founder or ctx.role == "owner" or (ctx.access_kind == "admin" and "projects" in ctx.capabilities)
        if ctx.access_kind == "employee":
            asg = (
                self._db.table("client_assignments")
                .select("id")
                .eq("business_id", str(ctx.business_id))
                .eq("client_id", str(payload.client_id))
                .eq("user_id", str(ctx.user_id))
                .limit(1)
                .execute()
                .data
                or []
            )
            if not asg:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee must be assigned to the client before proposing a project")

        now = datetime.now(timezone.utc)
        pid = new_uuid()
        row_data: dict[str, Any] = {
            "id": str(pid),
            "business_id": str(ctx.business_id),
            "client_id": str(payload.client_id),
            "title": payload.title.strip(),
            "description": payload.description.strip() if payload.description else None,
            "state": "active" if is_admin else "proposed",
            "proposed_by": str(ctx.user_id),
            "decided_by": str(ctx.user_id) if is_admin else None,
            "decided_at": now.isoformat() if is_admin else None,
            "decision_reason": "Created by Company Admin" if is_admin else None,
            "due_at": payload.due_at.isoformat() if payload.due_at else None,
            "published_at": now.isoformat() if (is_admin and payload.publish_to_client) else None,
        }
        inserted = self._db.table("projects").insert(row_data).execute().data or []
        if is_admin:
            self._db.table("project_staff").upsert(
                {
                    "business_id": str(ctx.business_id),
                    "project_id": str(pid),
                    "user_id": str(ctx.user_id),
                    "staff_role": ctx.role,
                    "assigned_by": str(ctx.user_id),
                    "ended_at": None,
                },
                on_conflict="business_id,project_id,user_id",
            ).execute()
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.project.created" if is_admin else "company.project.proposed",
            object_kind="project",
            object_id=pid,
            trace_id=trace_id,
            result="allowed",
        )
        return self._pg_hydrate_project(inserted[0])

    def decide_project(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        decision: Literal["approve", "reject"],
        reason: str | None,
        trace_id: UUID,
    ) -> ProjectResponse:
        rows = (
            self._db.table("projects")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        p = rows[0]
        if p["state"] != "proposed":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project proposal already decided")
        now = datetime.now(timezone.utc)
        if decision == "reject":
            clean = (reason or "").strip()
            if not clean:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection reason is required")
            new_state, final_reason = "rejected", clean
        else:
            new_state, final_reason = "active", (reason or "Approved").strip()
        updated = (
            self._db.table("projects")
            .update(
                {
                    "state": new_state,
                    "decided_by": str(ctx.user_id),
                    "decided_at": now.isoformat(),
                    "decision_reason": final_reason,
                    "version": int(p.get("version") or 1) + 1,
                }
            )
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .eq("state", "proposed")
            .execute()
            .data
            or []
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project proposal already decided")
        if decision == "approve":
            mem_rows = (
                self._db.table("business_members")
                .select("role,status")
                .eq("business_id", str(ctx.business_id))
                .eq("user_id", str(p["proposed_by"]))
                .limit(1)
                .execute()
                .data
                or []
            )
            if mem_rows and mem_rows[0]["status"] == "active" and mem_rows[0]["role"] in {"owner", "employee"}:
                self._db.table("project_staff").upsert(
                    {
                        "business_id": str(ctx.business_id),
                        "project_id": str(project_id),
                        "user_id": str(p["proposed_by"]),
                        "staff_role": mem_rows[0]["role"],
                        "assigned_by": str(ctx.user_id),
                        "ended_at": None,
                    },
                    on_conflict="business_id,project_id,user_id",
                ).execute()
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action=f"company.project.{decision}d",
            object_kind="project",
            object_id=project_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._pg_hydrate_project(updated[0])

    def update_project(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        payload: ProjectUpdateRequest,
        trace_id: UUID,
    ) -> ProjectResponse:
        rows = (
            self._db.table("projects")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        p = rows[0]
        updates: dict[str, Any] = {"version": int(p.get("version") or 1) + 1}
        next_state = p["state"]
        if payload.title is not None:
            updates["title"] = payload.title.strip()
        if payload.description is not None:
            updates["description"] = payload.description.strip()
        if payload.due_at is not None:
            updates["due_at"] = payload.due_at.isoformat()
        if payload.state is not None:
            if p["state"] in {"proposed", "rejected"}:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Proposed or rejected projects require proposal decision")
            updates["state"] = payload.state
            next_state = payload.state
            if payload.state == "archived":
                updates["published_at"] = None
        if payload.published_summary is not None:
            updates["published_summary"] = payload.published_summary.strip()
        if payload.is_published_to_client is not None:
            if payload.is_published_to_client:
                if next_state not in {"active", "closed"}:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only active or closed projects may be published to clients")
                updates["published_at"] = p.get("published_at") or datetime.now(timezone.utc).isoformat()
            else:
                updates["published_at"] = None
        updated = (
            self._db.table("projects")
            .update(updates)
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .execute()
            .data
            or []
        )
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.project.updated",
            object_kind="project",
            object_id=project_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._pg_hydrate_project(updated[0])

    def get_project_detail(self, ctx: WorkspaceContext, project_id: UUID) -> ProjectDetailResponse:
        p = self._pg_require_project_access(ctx, project_id)
        _, _, _, parent_ids = self._pg_project_leaf_stats(ctx.business_id, project_id)
        ms_rows = (
            self._db.table("milestones")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .order("due_at")
            .execute()
            .data
            or []
        )
        task_rows = (
            self._db.table("tasks")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .order("created_at")
            .execute()
            .data
            or []
        )
        if ctx.role == "client":
            ms = [MilestoneResponse.model_validate(m) for m in ms_rows if m.get("published_at") is not None]
            tasks = [
                self._pg_hydrate_task(t, parent_ids)
                for t in task_rows
                if t.get("published_at") is not None and t.get("state") in {"approved", "completed"}
            ]
            staff: list[ProjectStaffResponse] = []
            subs: list[TaskSubmissionResponse] = []
            decs: list[TaskDecisionResponse] = []
        else:
            ms = [MilestoneResponse.model_validate(m) for m in ms_rows]
            tasks = [self._pg_hydrate_task(t, parent_ids) for t in task_rows]
            st_rows = (
                self._db.table("project_staff")
                .select("*")
                .eq("business_id", str(ctx.business_id))
                .eq("project_id", str(project_id))
                .is_("ended_at", "null")
                .execute()
                .data
                or []
            )
            users_map = {str(u["id"]): u for u in (self._db.table("users").select("id,email,full_name").execute().data or [])}
            staff = [
                ProjectStaffResponse(
                    business_id=UUID(str(s["business_id"])),
                    project_id=UUID(str(s["project_id"])),
                    user_id=UUID(str(s["user_id"])),
                    full_name=users_map.get(str(s["user_id"]), {}).get("full_name", "Staff"),
                    email=users_map.get(str(s["user_id"]), {}).get("email", ""),
                    staff_role=s["staff_role"],
                    assigned_at=_parse_iso_dt(s.get("assigned_at")),
                    ended_at=_parse_iso_dt(s["ended_at"]) if s.get("ended_at") else None,
                )
                for s in st_rows
            ]
            sub_rows = (
                self._db.table("submissions")
                .select("*")
                .eq("business_id", str(ctx.business_id))
                .eq("project_id", str(project_id))
                .execute()
                .data
                or []
            )
            subs = [TaskSubmissionResponse.model_validate(s) for s in sub_rows]
            dec_rows = (
                self._db.table("decisions")
                .select("*")
                .eq("business_id", str(ctx.business_id))
                .eq("project_id", str(project_id))
                .execute()
                .data
                or []
            )
            decs = [TaskDecisionResponse.model_validate(d) for d in dec_rows]
        fb_rows = (
            self._db.table("feedback")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .execute()
            .data
            or []
        )
        project = self._pg_hydrate_project(p)
        if ctx.role == "client":
            project = self._client_project(project)
            fb_rows = [f for f in fb_rows if str(f["user_id"]) == str(ctx.user_id)]
            tasks = [task.model_copy(update={
                "description": None, "author": None, "assignee": None, "parent_id": None,
                "milestone_id": None, "review_outcome": None,
            }) for task in tasks]
        return ProjectDetailResponse(
            project=project,
            staff=staff,
            milestones=ms,
            tasks=tasks,
            submissions=subs,
            decisions=decs,
            feedback=[ProjectFeedbackResponse.model_validate(f) for f in fb_rows],
        )

    def assign_project_staff(
        self, ctx: WorkspaceContext, project_id: UUID, target_user_id: UUID, trace_id: UUID
    ) -> ProjectStaffResponse:
        p_rows = (
            self._db.table("projects")
            .select("id")
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not p_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        mem_rows = (
            self._db.table("business_members")
            .select("role,status")
            .eq("business_id", str(ctx.business_id))
            .eq("user_id", str(target_user_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not mem_rows or mem_rows[0]["status"] != "active" or mem_rows[0]["role"] not in {"owner", "employee"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target must be an active company staff member")
        now = datetime.now(timezone.utc)
        self._db.table("project_staff").upsert(
            {
                "business_id": str(ctx.business_id),
                "project_id": str(project_id),
                "user_id": str(target_user_id),
                "staff_role": mem_rows[0]["role"],
                "assigned_by": str(ctx.user_id),
                "assigned_at": now.isoformat(),
                "ended_at": None,
            },
            on_conflict="business_id,project_id,user_id",
        ).execute()
        user = self.get_user(target_user_id)
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.project.staff_assigned",
            object_kind="project",
            object_id=project_id,
            trace_id=trace_id,
            result="allowed",
        )
        return ProjectStaffResponse(
            business_id=ctx.business_id,
            project_id=project_id,
            user_id=target_user_id,
            full_name=user.full_name if user else "Staff",
            email=user.email if user else "",
            staff_role=mem_rows[0]["role"],
            assigned_at=now,
            ended_at=None,
        )

    def remove_project_staff(
        self, ctx: WorkspaceContext, project_id: UUID, target_user_id: UUID, trace_id: UUID
    ) -> bool:
        rows = (
            self._db.table("project_staff")
            .update({"ended_at": datetime.now(timezone.utc).isoformat()})
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("user_id", str(target_user_id))
            .is_("ended_at", "null")
            .execute()
            .data
            or []
        )
        if not rows:
            return False
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.project.staff_removed",
            object_kind="project",
            object_id=project_id,
            trace_id=trace_id,
            result="allowed",
        )
        return True

    def create_milestone(
        self, ctx: WorkspaceContext, project_id: UUID, payload: MilestoneCreateRequest, trace_id: UUID
    ) -> MilestoneResponse:
        p_rows = (
            self._db.table("projects")
            .select("id,state")
            .eq("business_id", str(ctx.business_id))
            .eq("id", str(project_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not p_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        if p_rows[0]["state"] not in {"active", "closed"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project must be active to add milestones")
        mid = new_uuid()
        now = datetime.now(timezone.utc)
        inserted = (
            self._db.table("milestones")
            .insert(
                {
                    "id": str(mid),
                    "business_id": str(ctx.business_id),
                    "project_id": str(project_id),
                    "title": payload.title.strip(),
                    "due_at": payload.due_at.isoformat(),
                    "published_at": now.isoformat() if payload.publish_to_client else None,
                }
            )
            .execute()
            .data
            or []
        )
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.milestone.created",
            object_kind="milestone",
            object_id=mid,
            trace_id=trace_id,
            result="allowed",
        )
        return MilestoneResponse.model_validate(inserted[0])

    def create_task(
        self, ctx: WorkspaceContext, project_id: UUID, payload: TaskCreateRequest, trace_id: UUID
    ) -> TaskResponse:
        p = self._pg_require_project_access(ctx, project_id)
        if p["state"] != "active":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tasks can only be added to active projects")
        if payload.parent_id is not None:
            pr = (
                self._db.table("tasks")
                .select("id")
                .eq("business_id", str(ctx.business_id))
                .eq("project_id", str(project_id))
                .eq("id", str(payload.parent_id))
                .limit(1)
                .execute()
                .data
                or []
            )
            if not pr:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Parent task must belong to the same project")
        if payload.milestone_id is not None:
            mr = (
                self._db.table("milestones")
                .select("id")
                .eq("business_id", str(ctx.business_id))
                .eq("project_id", str(project_id))
                .eq("id", str(payload.milestone_id))
                .limit(1)
                .execute()
                .data
                or []
            )
            if not mr:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Milestone must belong to the same project")
        is_admin = ctx.is_founder or ctx.role == "owner" or (ctx.access_kind == "admin" and "projects" in ctx.capabilities)
        if is_admin:
            assignee = payload.assignee
            if assignee is not None and not self._pg_is_active_project_staff(ctx.business_id, project_id, assignee):
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task assignee must be enrolled on project staff")
            state = "assigned" if assignee else "pending"
        else:
            assignee, state = None, "proposed"
        tid = new_uuid()
        inserted = (
            self._db.table("tasks")
            .insert(
                {
                    "id": str(tid),
                    "business_id": str(ctx.business_id),
                    "project_id": str(project_id),
                    "publish_on_approval": is_admin and payload.publish_to_client,
                    "parent_id": str(payload.parent_id) if payload.parent_id else None,
                    "milestone_id": str(payload.milestone_id) if payload.milestone_id else None,
                    "author": str(ctx.user_id),
                    "assignee": str(assignee) if assignee else None,
                    "title": payload.title.strip(),
                    "description": payload.description.strip() if payload.description else None,
                    "due_at": payload.due_at.isoformat() if payload.due_at else None,
                    "state": state,
                }
            )
            .execute()
            .data
            or []
        )
        t = inserted[0]
        self._pg_record_task_event(t, ctx.user_id, f"company.task.{state}", trace_id)
        _, _, _, parent_ids = self._pg_project_leaf_stats(ctx.business_id, project_id)
        return self._pg_hydrate_task(t, parent_ids)

    def _pg_get_task_or_404(self, business_id: UUID, project_id: UUID, task_id: UUID) -> dict[str, Any]:
        rows = (
            self._db.table("tasks")
            .select("*")
            .eq("business_id", str(business_id))
            .eq("project_id", str(project_id))
            .eq("id", str(task_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found in project")
        return rows[0]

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
        if self._pg_require_project_access(ctx, project_id)["state"] != "active":
            raise HTTPException(status_code=409, detail="Project is not active")
        t = self._pg_get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] != "proposed":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task proposal is already decided")
        updates: dict[str, Any] = {"version": int(t.get("version") or 1) + 1}
        if decision == "reject":
            if not (reason or "").strip():
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection reason is required")
            updates["state"] = "rejected"
        elif assignee is not None:
            if not self._pg_is_active_project_staff(ctx.business_id, project_id, assignee):
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task assignee must belong to project staff")
            updates["assignee"] = str(assignee)
            updates["state"] = "assigned"
        else:
            updates["state"] = "pending"
        updated = (
            self._db.table("tasks")
            .update(updates)
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("id", str(task_id))
            .eq("state", "proposed")
            .execute()
            .data
            or []
        )
        self._pg_record_task_event(updated[0], ctx.user_id, f"company.task.proposal_{decision}d", trace_id)
        _, _, _, parent_ids = self._pg_project_leaf_stats(ctx.business_id, project_id)
        return self._pg_hydrate_task(updated[0], parent_ids)

    def assign_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, assignee: UUID, trace_id: UUID
    ) -> TaskResponse:
        if self._pg_require_project_access(ctx, project_id)["state"] != "active":
            raise HTTPException(status_code=409, detail="Project is not active")
        t = self._pg_get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] not in {"pending", "assigned", "changes_requested"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task cannot be reassigned in current state")
        if not self._pg_is_active_project_staff(ctx.business_id, project_id, assignee):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Assignee must be active project staff")
        updated = (
            self._db.table("tasks")
            .update({"assignee": str(assignee), "state": "assigned", "version": int(t.get("version") or 1) + 1})
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("id", str(task_id))
            .execute()
            .data
            or []
        )
        self._pg_record_task_event(updated[0], ctx.user_id, "company.task.assigned", trace_id)
        _, _, _, parent_ids = self._pg_project_leaf_stats(ctx.business_id, project_id)
        return self._pg_hydrate_task(updated[0], parent_ids)

    def _transition_task(self, ctx, project_id, task, trace_id, action, text):
        rows = self._db.rpc("transition_task", {
            "p_business": str(ctx.business_id), "p_project": str(project_id),
            "p_task": str(task["id"]), "p_actor": str(ctx.user_id), "p_version": task["version"],
            "p_action": action, "p_text": text, "p_trace": str(trace_id),
        }).execute().data
        if not rows:
            raise HTTPException(409, "The task or your access changed. Refresh before trying again.")
        _, _, _, parents = self._pg_project_leaf_stats(ctx.business_id, project_id)
        return self._pg_hydrate_task(rows[0], parents)

    def start_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, trace_id: UUID
    ) -> TaskResponse:
        if self._pg_require_project_access(ctx, project_id)["state"] != "active":
            raise HTTPException(status_code=409, detail="Project is not active")
        t = self._pg_get_task_or_404(ctx.business_id, project_id, task_id)
        if str(t.get("assignee") or "") != str(ctx.user_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned staff member may start this task")
        if t["state"] not in {"assigned", "changes_requested"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task must be assigned before starting")
        return self._transition_task(ctx, project_id, t, trace_id, "in_progress", None)

    def submit_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, work_summary: str, trace_id: UUID
    ) -> TaskResponse:
        if self._pg_require_project_access(ctx, project_id)["state"] != "active":
            raise HTTPException(status_code=409, detail="Project is not active")
        t = self._pg_get_task_or_404(ctx.business_id, project_id, task_id)
        if str(t.get("assignee") or "") != str(ctx.user_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned staff member may submit this task")
        if t["state"] not in {"assigned", "in_progress", "changes_requested"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task is not in a submittable state")
        return self._transition_task(ctx, project_id, t, trace_id, "submitted", work_summary.strip())

    def review_task(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        task_id: UUID,
        outcome: DecisionOutcome,
        reason: str | None,
        trace_id: UUID,
    ) -> TaskResponse:
        if self._pg_require_project_access(ctx, project_id)["state"] != "active":
            raise HTTPException(status_code=409, detail="Project is not active")
        t = self._pg_get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] != "submitted":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only submitted tasks can be reviewed")
        rev = int(t.get("revision") or 0)
        sub_rows = (
            self._db.table("submissions")
            .select("submitted_by")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("task_id", str(task_id))
            .eq("revision", rev)
            .limit(1)
            .execute()
            .data
            or []
        )
        if not sub_rows:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Matching submission revision missing")
        submitted_by = str(sub_rows[0]["submitted_by"])
        if submitted_by == str(ctx.user_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Submitter cannot review their own work")
        clean_reason = (reason or "").strip() or None
        if outcome == "changes_requested" and not clean_reason:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Reason is required when requesting changes")
        return self._transition_task(ctx, project_id, t, trace_id, outcome, clean_reason)

    def complete_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, trace_id: UUID
    ) -> TaskResponse:
        if self._pg_require_project_access(ctx, project_id)["state"] != "active":
            raise HTTPException(status_code=409, detail="Project is not active")
        t = self._pg_get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] != "approved":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task requires mandatory admin approval before completion")
        is_admin = ctx.is_founder or ctx.role == "owner" or (ctx.access_kind == "admin" and any(c in ctx.capabilities for c in ("projects", "review")))
        if not is_admin and str(t.get("assignee") or "") != str(ctx.user_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions to complete task")
        return self._transition_task(ctx, project_id, t, trace_id, "completed", None)

    def submit_project_feedback(
        self, ctx: WorkspaceContext, project_id: UUID, rating: int, comment: str | None, trace_id: UUID
    ) -> ProjectFeedbackResponse:
        p = self._pg_require_project_access(ctx, project_id)
        if ctx.role != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only portal clients can submit project ratings")
        identity = {
            "business_id": str(ctx.business_id),
            "project_id": str(project_id),
            "user_id": str(ctx.user_id),
            "client_id": str(p["client_id"]),
        }
        fields = {"rating": rating, "comment": comment.strip() if comment else None}
        # PostgREST merge-upserts also require UPDATE on every identity column.
        try:
            inserted = self._db.table("feedback").insert({**identity, **fields}).execute().data
        except APIError as exc:
            if exc.code != "23505":
                raise
            query = self._db.table("feedback").update(fields)
            for col, value in identity.items():
                query = query.eq(col, value)
            inserted = query.execute().data
        if not inserted:
            raise HTTPException(409, "Feedback changed. Refresh the project and try again.")
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.project.feedback_submitted",
            object_kind="project",
            object_id=project_id,
            trace_id=trace_id,
            result="allowed",
        )
        return ProjectFeedbackResponse.model_validate(inserted[0])

    def _pg_emit_notifications(
        self,
        *,
        business_id: UUID,
        recipient_ids: list[UUID],
        event_id: int,
        ntype: str,
        title: str,
        message: str,
        topic: str = "message_email",
    ) -> None:
        now = datetime.now(timezone.utc)
        for uid in dict.fromkeys(recipient_ids):
            try:
                pref_rows = (
                    self._db.table("notification_preferences")
                    .select("email_enabled,in_app_enabled,digest_mode")
                    .eq("user_id", str(uid))
                    .limit(1)
                    .execute()
                    .data
                    or []
                )
                pref = pref_rows[0] if pref_rows else {}
                if pref.get("email_enabled", True) and pref.get("digest_mode") != "off":
                    self._db.table("outbox").insert(
                        {
                            "event_id": event_id,
                            "topic": topic,
                            "recipient": str(uid),
                            "dedupe_key": str(new_uuid()),
                            "state": "queued",
                            "run_after": (now + timedelta(days=int(pref.get("digest_mode") == "daily"))).isoformat(),
                        }
                    ).execute()
                if not pref.get("in_app_enabled", True):
                    continue
                nid = new_uuid()
                self._db.table("notifications").insert(
                    {
                        "id": str(nid),
                        "business_id": str(business_id),
                        "user_id": str(uid),
                        "type": ntype,
                        "title": title,
                        "body": message,
                        "is_read": False,
                    }
                ).execute()
                self._db.table("notification_sources").insert(
                    {
                        "business_id": str(business_id),
                        "recipient": str(uid),
                        "event_id": event_id,
                        "notification_id": str(nid),
                    }
                ).execute()
            except APIError as exc:
                import logging
                logging.getLogger(__name__).error("Notification write failed (%s)", exc.code)

    def _pg_require_channel_access(self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID) -> dict[str, Any]:
        self._pg_require_project_access(ctx, project_id)
        rows = (
            self._db.table("channels")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("id", str(channel_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found in project")
        ch = rows[0]
        if ctx.role == "client" and ch["audience"] != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client portal cannot access internal channels")
        return ch

    def list_project_channels(self, ctx: WorkspaceContext, project_id: UUID) -> list[ChannelResponse]:
        self._pg_require_project_access(ctx, project_id)
        q = (
            self._db.table("channels")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
        )
        if ctx.role == "client":
            q = q.eq("audience", "client")
        ch_rows = q.execute().data or []
        rp_rows = (
            self._db.table("read_positions")
            .select("channel_id,last_seq")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("user_id", str(ctx.user_id))
            .execute()
            .data
            or []
        )
        rp_map = {str(r["channel_id"]): int(r["last_seq"]) for r in rp_rows}
        items: list[ChannelResponse] = []
        for ch in ch_rows:
            cid = str(ch["id"])
            msgs = (
                self._db.table("messages")
                .select("seq,author")
                .eq("business_id", str(ctx.business_id))
                .eq("project_id", str(project_id))
                .eq("channel_id", cid)
                .execute()
                .data
                or []
            )
            last_seq = max((int(m["seq"]) for m in msgs), default=0)
            read_seq = rp_map.get(cid, 0)
            unread = sum(1 for m in msgs if int(m["seq"]) > read_seq and str(m["author"]) != str(ctx.user_id))
            items.append(
                ChannelResponse(
                    id=UUID(cid),
                    business_id=ctx.business_id,
                    project_id=project_id,
                    audience=ch["audience"],
                    subject=ch["subject"],
                    unread_count=unread,
                    last_seq=last_seq,
                )
            )
        return items

    def create_project_channel(
        self, ctx: WorkspaceContext, project_id: UUID, payload: ChannelCreateRequest, trace_id: UUID
    ) -> ChannelResponse:
        self._pg_require_project_access(ctx, project_id)
        if ctx.role == "client" and payload.audience != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Clients can only create client-facing channels")
        cid = new_uuid()
        inserted = (
            self._db.table("channels")
            .insert(
                {
                    "id": str(cid),
                    "business_id": str(ctx.business_id),
                    "project_id": str(project_id),
                    "audience": payload.audience,
                    "subject": payload.subject.strip(),
                }
            )
            .execute()
            .data
            or []
        )
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.channel.created",
            object_kind="channel",
            object_id=cid,
            trace_id=trace_id,
            result="allowed",
        )
        row = inserted[0]
        return ChannelResponse(
            id=UUID(str(row["id"])),
            business_id=ctx.business_id,
            project_id=project_id,
            audience=row["audience"],
            subject=row["subject"],
            unread_count=0,
            last_seq=0,
        )

    def _pg_hydrate_messages(self, business_id: UUID, project_id: UUID, channel_id: UUID, rows: list[dict[str, Any]]) -> list[MessageResponse]:
        users_map = {str(u["id"]): u.get("full_name") for u in (self._db.table("users").select("id,full_name").execute().data or [])}
        att_rows = (
            self._db.table("attachments")
            .select("*")
            .eq("business_id", str(business_id))
            .eq("project_id", str(project_id))
            .eq("channel_id", str(channel_id))
            .neq("state", "removed")
            .execute()
            .data
            or []
        )
        atts_by_seq: dict[int, list[AttachmentResponse]] = {}
        for a in att_rows:
            atts_by_seq.setdefault(int(a["seq"]), []).append(AttachmentResponse.model_validate(a))
        return [
            MessageResponse(
                business_id=UUID(str(m["business_id"])),
                project_id=UUID(str(m["project_id"])),
                channel_id=UUID(str(m["channel_id"])),
                audience=m["audience"],
                seq=int(m["seq"]),
                author=UUID(str(m["author"])),
                author_name=users_map.get(str(m["author"])),
                body=str(m["body"]),
                sent_at=_parse_iso_dt(m.get("sent_at")),
                request_key=UUID(str(m["request_key"])),
                attachments=atts_by_seq.get(int(m["seq"]), []),
            )
            for m in rows
        ]

    def list_channel_messages(
        self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID, query_text: str | None = None
    ) -> list[MessageResponse]:
        self._pg_require_channel_access(ctx, project_id, channel_id)
        rows = (
            self._db.table("messages")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("channel_id", str(channel_id))
            .order("seq")
            .execute()
            .data
            or []
        )
        q = (query_text or "").strip().lower()
        if q:
            rows = [r for r in rows if q in str(r["body"]).lower()]
        return self._pg_hydrate_messages(ctx.business_id, project_id, channel_id, rows)

    def send_channel_message(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        payload: MessageCreateRequest,
        trace_id: UUID,
    ) -> MessageResponse:
        ch = self._pg_require_channel_access(ctx, project_id, channel_id)
        existing = (
            self._db.table("messages")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("author", str(ctx.user_id))
            .eq("request_key", str(payload.request_key))
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing:
            if str(existing[0]["channel_id"]) != str(channel_id):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Request key already used on another channel")
            return self._pg_hydrate_messages(ctx.business_id, project_id, channel_id, existing)[0]

        inserted = (
            self._db.table("messages")
            .insert(
                {
                    "business_id": str(ctx.business_id),
                    "project_id": str(project_id),
                    "channel_id": str(channel_id),
                    "audience": ch["audience"],
                    "author": str(ctx.user_id),
                    "body": payload.body.strip(),
                    "request_key": str(payload.request_key),
                }
            )
            .execute()
            .data
            or []
        )
        ev = self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.message.sent",
            object_kind="channel",
            object_id=channel_id,
            trace_id=trace_id,
            result="allowed",
        )
        staff_rows = (
            self._db.table("project_staff")
            .select("user_id")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .is_("ended_at", "null")
            .execute()
            .data
            or []
        )
        recipients = [UUID(str(r["user_id"])) for r in staff_rows if str(r["user_id"]) != str(ctx.user_id)]
        if ch["audience"] == "client":
            proj = self._pg_require_project_access(ctx, project_id)
            cl_rows = (
                self._db.table("clients")
                .select("portal_user_id")
                .eq("id", str(proj["client_id"]))
                .limit(1)
                .execute()
                .data
                or []
            )
            if cl_rows and cl_rows[0].get("portal_user_id") and str(cl_rows[0]["portal_user_id"]) != str(ctx.user_id):
                recipients.append(UUID(str(cl_rows[0]["portal_user_id"])))
        self._pg_emit_notifications(
            business_id=ctx.business_id,
            recipient_ids=recipients,
            event_id=ev.id,
            ntype="info",
            title="New project message",
            message="Open your project inbox to view the message.",
        )
        return self._pg_hydrate_messages(ctx.business_id, project_id, channel_id, inserted)[0]

    def update_read_position(
        self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID, last_seq: int
    ) -> ReadPositionResponse:
        self._pg_require_channel_access(ctx, project_id, channel_id)
        now = datetime.now(timezone.utc)
        try:
            self._db.table("read_positions").upsert(
                {
                    "business_id": str(ctx.business_id),
                    "project_id": str(project_id),
                    "channel_id": str(channel_id),
                    "user_id": str(ctx.user_id),
                    "last_seq": last_seq,
                    "read_at": now.isoformat(),
                },
                on_conflict="business_id,project_id,channel_id,user_id",
            ).execute()
        except APIError as exc:
            if getattr(exc, "code", None) == "23503":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target message sequence not found") from exc
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to update read position") from exc
        return ReadPositionResponse(
            business_id=ctx.business_id,
            project_id=project_id,
            channel_id=channel_id,
            user_id=ctx.user_id,
            last_seq=last_seq,
            read_at=now,
        )

    def create_change_request(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        payload: ChangeRequestCreateRequest,
        trace_id: UUID,
    ) -> ChangeRequestResponse:
        ch = self._pg_require_channel_access(ctx, project_id, channel_id)
        if ch["audience"] != "client":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Change requests can only be created on client channels")
        msg = self.send_channel_message(
            ctx,
            project_id,
            channel_id,
            MessageCreateRequest(body=payload.body, request_key=payload.request_key),
            trace_id,
        )
        inserted = (
            self._db.table("change_requests")
            .insert(
                {
                    "business_id": str(ctx.business_id),
                    "project_id": str(project_id),
                    "channel_id": str(channel_id),
                    "seq": msg.seq,
                    "kind": payload.kind,
                    "state": "received",
                }
            )
            .execute()
            .data
            or []
        )
        row = inserted[0]
        return ChangeRequestResponse(
            business_id=ctx.business_id,
            project_id=project_id,
            channel_id=channel_id,
            seq=msg.seq,
            audience="client",
            kind=row["kind"],
            state=row["state"],
            resulting_task=None,
            version=int(row.get("version") or 1),
            body=msg.body,
        )

    def update_change_request(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        seq: int,
        payload: ChangeRequestUpdateRequest,
        trace_id: UUID,
    ) -> ChangeRequestResponse:
        if payload.resulting_task is not None:
            self._pg_get_task_or_404(ctx.business_id, project_id, payload.resulting_task)
        rows = (
            self._db.table("change_requests")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("channel_id", str(channel_id))
            .eq("seq", seq)
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
        cur = rows[0]
        updated = (
            self._db.table("change_requests")
            .update(
                {
                    "state": payload.state,
                    "resulting_task": str(payload.resulting_task) if payload.resulting_task else cur.get("resulting_task"),
                    "version": int(cur.get("version") or 1) + 1,
                }
            )
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("channel_id", str(channel_id))
            .eq("seq", seq)
            .execute()
            .data
            or []
        )
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action=f"company.change_request.{payload.state}",
            object_kind="change_request",
            object_id=channel_id,
            trace_id=trace_id,
            result="allowed",
        )
        return ChangeRequestResponse.model_validate(updated[0])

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
        self._pg_require_channel_access(ctx, project_id, channel_id)
        att_id = new_uuid()
        object_key = f"{ctx.business_id}/{project_id}/{channel_id}/{att_id}"
        digest = sha256(content).hexdigest()
        mime_map = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "txt": "text/plain",
        }
        try:
            self._db.storage.from_("client-documents").upload(object_key, bytes(content), {"content-type": mime_map[media_type]})
        except Exception:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Attachment storage unavailable") from None
        try:
            inserted = (
                self._db.table("attachments")
                .insert(
                    {
                        "id": str(att_id),
                        "business_id": str(ctx.business_id),
                        "project_id": str(project_id),
                        "channel_id": str(channel_id),
                        "seq": seq,
                        "object_key": object_key,
                        "sha256": digest,
                        "file_name": file_name,
                        "bytes": len(content),
                        "media_type": media_type,
                        "state": "clean",
                    }
                )
                .execute()
                .data
                or []
            )
        except APIError as exc:
            try:
                self._db.storage.from_("client-documents").remove([object_key])
            except Exception:
                pass
            if getattr(exc, "code", None) == "23503":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target message sequence not found") from exc
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to register attachment") from exc
        self.record_audit_event(
            business_id=ctx.business_id,
            actor=ctx.user_id,
            actor_kind="user",
            action="company.attachment.uploaded",
            object_kind="attachment",
            object_id=att_id,
            trace_id=trace_id,
            result="allowed",
        )
        return AttachmentResponse.model_validate(inserted[0])

    def download_channel_attachment(
        self, ctx: WorkspaceContext, project_id: UUID, attachment_id: UUID
    ) -> tuple[AttachmentResponse, bytes]:
        rows = (
            self._db.table("attachments")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("project_id", str(project_id))
            .eq("id", str(attachment_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
        att = rows[0]
        self._pg_require_channel_access(ctx, project_id, UUID(str(att["channel_id"])))
        if att.get("state") != "clean":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Attachment is blocked or not clean")
        try:
            raw = self._db.storage.from_("client-documents").download(att["object_key"])
        except Exception:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Attachment storage unavailable") from None
        raw_bytes = bytes(raw)
        if len(raw_bytes) != int(att["bytes"]) or sha256(raw_bytes).hexdigest() != str(att["sha256"]):
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Attachment integrity check failed")
        return AttachmentResponse.model_validate(att), raw_bytes

    def list_notifications(self, ctx: WorkspaceContext) -> NotificationListResponse:
        rows = (
            self._db.table("notifications")
            .select("*")
            .eq("business_id", str(ctx.business_id))
            .eq("user_id", str(ctx.user_id))
            .order("created_at", desc=True)
            .limit(50)
            .execute()
            .data
            or []
        )
        items = [NotificationResponse.model_validate(r) for r in rows]
        unread = sum(1 for item in items if not item.is_read)
        return NotificationListResponse(unread_count=unread, items=items)

    def mark_notification_read(self, ctx: WorkspaceContext, notification_id: UUID) -> NotificationResponse:
        rows = (
            self._db.table("notifications")
            .update({"is_read": True})
            .eq("id", str(notification_id))
            .eq("business_id", str(ctx.business_id))
            .eq("user_id", str(ctx.user_id))
            .execute()
            .data
            or []
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
        return NotificationResponse.model_validate(rows[0])

    def mark_all_notifications_read(self, ctx: WorkspaceContext) -> int:
        rows = (
            self._db.table("notifications")
            .update({"is_read": True})
            .eq("business_id", str(ctx.business_id))
            .eq("user_id", str(ctx.user_id))
            .eq("is_read", False)
            .execute()
            .data
            or []
        )
        return len(rows)

    def get_notification_preferences(self, ctx: WorkspaceContext) -> NotificationPreferencesResponse:
        rows = self._db.table("notification_preferences").select("*").eq("user_id", str(ctx.user_id)).execute().data or []
        matched = [r for r in rows if str(r.get("user_id")) == str(ctx.user_id)]
        if not matched:
            return NotificationPreferencesResponse(
                user_id=ctx.user_id,
                email_enabled=True,
                in_app_enabled=True,
                digest_mode="immediate",
                updated_at=datetime.now(timezone.utc),
            )
        return NotificationPreferencesResponse.model_validate(matched[0])

    def update_notification_preferences(
        self, ctx: WorkspaceContext, payload: NotificationPreferencesRequest
    ) -> NotificationPreferencesResponse:
        now = datetime.now(timezone.utc)
        self._db.table("notification_preferences").upsert(
            {
                "user_id": str(ctx.user_id),
                "email_enabled": payload.email_enabled,
                "in_app_enabled": payload.in_app_enabled,
                "digest_mode": payload.digest_mode,
                "updated_at": now.isoformat(),
            },
            on_conflict="user_id",
        ).execute()
        return NotificationPreferencesResponse(
            user_id=ctx.user_id,
            email_enabled=payload.email_enabled,
            in_app_enabled=payload.in_app_enabled,
            digest_mode=payload.digest_mode,
            updated_at=now,
        )

    def get_company_report(self, ctx: WorkspaceContext) -> CompanyReportResponse:
        now = datetime.now(timezone.utc)
        projs = (
            self._db.table("projects")
            .select("id,state,published_at")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        tasks = (
            self._db.table("tasks")
            .select("id,assignee,state,due_at,completed_at")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        decs = (
            self._db.table("decisions")
            .select("task_id,revision,submitted_by,outcome")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        fbs = (
            self._db.table("feedback")
            .select("rating")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        overall = compute_task_and_review_rates(tasks, decs, now)
        sat_avg = (
            round(sum(int(f["rating"]) for f in fbs) / len(fbs), 2) if fbs else None
        )
        members = [m for m in self.list_business_members(ctx.business_id) if m.role != "client"]
        staff_metrics: list[StaffPerformanceMetric] = []
        for m in members:
            uid = str(m.user_id)
            u_tasks = [t for t in tasks if str(t.get("assignee") or "") == uid]
            u_tids = {str(t["id"]) for t in u_tasks}
            u_decs = [d for d in decs if str(d.get("submitted_by")) == uid or str(d.get("task_id")) in u_tids]
            calc = compute_task_and_review_rates(u_tasks, u_decs, now)
            staff_metrics.append(
                StaffPerformanceMetric(
                    user_id=m.user_id,
                    full_name=m.full_name,
                    job=m.job,
                    open_tasks=calc["open_tasks"],
                    overdue_tasks=calc["tasks_overdue"],
                    undated_open_tasks=calc["tasks_undated_open"],
                    completed_tasks=calc["tasks_completed"],
                    on_time_rate=calc["on_time_rate"],
                    first_pass_approval_rate=calc["first_pass_approval_rate"],
                )
            )
        return CompanyReportResponse(
            business_id=ctx.business_id,
            generated_at=now,
            projects_total=len(projs),
            projects_active=sum(1 for p in projs if p.get("state") == "active"),
            projects_published=sum(1 for p in projs if p.get("published_at") is not None),
            tasks_total=overall["tasks_total"],
            tasks_completed=overall["tasks_completed"],
            tasks_overdue=overall["tasks_overdue"],
            tasks_undated_open=overall["tasks_undated_open"],
            on_time_rate=overall["on_time_rate"],
            first_pass_approval_rate=overall["first_pass_approval_rate"],
            review_rejection_rate=overall["review_rejection_rate"],
            client_satisfaction_avg=sat_avg,
            client_feedback_count=len(fbs),
            staff_metrics=staff_metrics,
        )

    def get_employee_self_report(self, ctx: WorkspaceContext) -> EmployeeSelfReportResponse:
        now = datetime.now(timezone.utc)
        u_tasks = (
            self._db.table("tasks")
            .select("id,assignee,state,due_at,completed_at")
            .eq("business_id", str(ctx.business_id))
            .eq("assignee", str(ctx.user_id))
            .execute()
            .data
            or []
        )
        u_tids = {str(t["id"]) for t in u_tasks}
        decs = (
            self._db.table("decisions")
            .select("task_id,revision,submitted_by,outcome")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        u_decs = [
            d for d in decs
            if str(d.get("submitted_by")) == str(ctx.user_id) or str(d.get("task_id")) in u_tids
        ]
        calc = compute_task_and_review_rates(u_tasks, u_decs, now)
        ps = (
            self._db.table("project_staff")
            .select("project_id")
            .eq("business_id", str(ctx.business_id))
            .eq("user_id", str(ctx.user_id))
            .is_("ended_at", "null")
            .execute()
            .data
            or []
        )
        return EmployeeSelfReportResponse(
            user_id=ctx.user_id,
            business_id=ctx.business_id,
            generated_at=now,
            assigned_projects_count=len(ps),
            open_tasks=calc["open_tasks"],
            overdue_tasks=calc["tasks_overdue"],
            undated_open_tasks=calc["tasks_undated_open"],
            completed_tasks=calc["tasks_completed"],
            on_time_rate=calc["on_time_rate"],
            first_pass_approval_rate=calc["first_pass_approval_rate"],
        )

    def get_client_published_report(self, ctx: WorkspaceContext) -> ClientPublishedReportResponse:
        now = datetime.now(timezone.utc)
        c_rows = (
            self._db.table("clients")
            .select("id")
            .eq("business_id", str(ctx.business_id))
            .eq("portal_user_id", str(ctx.user_id))
            .is_("deleted_at", "null")
            .limit(1)
            .execute()
            .data
            or []
        )
        if not c_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active portal client profile linked")
        cid = UUID(str(c_rows[0]["id"]))
        projs = (
            self._db.table("projects")
            .select("id,title,state,published_at")
            .eq("business_id", str(ctx.business_id))
            .eq("client_id", str(cid))
            .in_("state", ["active", "closed"])
            .execute()
            .data
            or []
        )
        pub_projs = [p for p in projs if p.get("published_at") is not None]
        pub_pids = {str(p["id"]) for p in pub_projs}
        ms_rows = (
            self._db.table("milestones")
            .select("project_id,published_at,achieved_at")
            .eq("business_id", str(ctx.business_id))
            .execute()
            .data
            or []
        )
        pub_ms = [m for m in ms_rows if str(m.get("project_id")) in pub_pids and m.get("published_at") is not None]
        fb_rows = (
            self._db.table("feedback")
            .select("project_id")
            .eq("business_id", str(ctx.business_id))
            .eq("user_id", str(ctx.user_id))
            .execute()
            .data
            or []
        )
        return ClientPublishedReportResponse(
            business_id=ctx.business_id,
            client_id=cid,
            generated_at=now,
            published_projects=[
                {
                    "id": str(p["id"]),
                    "title": p["title"],
                    "state": p["state"],
                    "progress_percent": self._pg_project_leaf_stats(ctx.business_id, UUID(str(p["id"])))[2],
                }
                for p in pub_projs
            ],
            published_milestones_total=len(pub_ms),
            published_milestones_achieved=sum(1 for m in pub_ms if m.get("achieved_at") is not None),
            submitted_ratings_count=len(fb_rows),
        )
