from hashlib import sha256
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from hindsight_client_api.models import (
    ListMemoryUnitsResponse,
    MemoryUnitListItem,
    RecallResponse,
    RecallResult,
    ReflectBasedOn,
    ReflectFact,
    ReflectResponse,
    RetainResponse,
)
import jwt

from app.database.repository import (
    AuthGateway,
    AuthSignInResult,
    AuthSignUpResult,
    WorkspaceRepository,
    make_business_slug,
    make_hindsight_bank_id,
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
from app.schemas.reports import (
    ClientPublishedReportResponse,
    CompanyReportResponse,
    EmployeeSelfReportResponse,
    StaffPerformanceMetric,
)
from app.services.analytics_calc import compute_task_and_review_rates
from app.services.hindsight_service import HindsightGateway

TEST_JWT_SECRET = "test-super-secret-supabase-jwt-key-32-chars-minimum"


def mint_test_jwt(
    user_id: UUID,
    email: str,
    full_name: str = "Test User",
    secret: str = TEST_JWT_SECRET,
    audience: str = "authenticated",
    expires_delta: timedelta = timedelta(hours=1),
    mfa: bool = False,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email.lower(),
        "aud": audience,
        "iss": "https://example.supabase.co/auth/v1",
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "user_metadata": {"full_name": full_name},
    }
    if mfa:
        payload.update(aal="aal2", amr=[{"method":"totp", "timestamp":int(now.timestamp())}])
    return jwt.encode(payload, secret, algorithm="HS256")


class InMemoryAuthGateway(AuthGateway):
    """Deterministic auth gateway fake for testing JWT and auth flows offline."""

    def __init__(self) -> None:
        self.users_by_email: dict[str, tuple[UUID, str, str]] = {}
        self.recovery_emails: list[str] = []

    def sign_up(self, email: str, password: str, full_name: str) -> AuthSignUpResult:
        normalized = email.lower()
        if normalized in self.users_by_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User already registered",
            )
        user_id = uuid4()
        self.users_by_email[normalized] = (user_id, password, full_name)
        token = mint_test_jwt(user_id, normalized, full_name)
        return AuthSignUpResult(
            user_id=user_id,
            email=normalized,
            full_name=full_name,
            access_token=token,
            refresh_token="refresh-token",
            requires_email_confirmation=False,
        )

    def seed_user(self, email: str, password: str, full_name: str) -> UUID:
        normalized = email.lower()
        user_id = uuid4()
        self.users_by_email[normalized] = (user_id, password, full_name)
        return user_id

    def sign_in_with_password(self, email: str, password: str) -> AuthSignInResult:
        normalized = email.lower()
        record = self.users_by_email.get(normalized)
        if not record or record[1] != password:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        user_id, _, full_name = record
        token = mint_test_jwt(user_id, normalized, full_name)
        return AuthSignInResult(
            user_id=user_id,
            email=normalized,
            full_name=full_name,
            access_token=token,
            refresh_token="refresh-token",
        )

    def send_password_recovery(self, email: str, redirect_to: str | None = None) -> None:
        self.recovery_emails.append(email.lower())

    def sign_out(self, access_token: str) -> None:
        return None


class InMemoryWorkspaceRepository(WorkspaceRepository):
    """In-memory multi-tenant repository mirroring PostgreSQL/RLS constraints."""

    def __init__(self) -> None:
        self.users: dict[UUID, UserProfile] = {}
        self.businesses: dict[UUID, BusinessResponse] = {}
        self.members: dict[tuple[UUID, UUID], dict] = {}
        self.invitations: dict[str, dict] = {}
        self.clients: dict[UUID, ClientResponse] = {}
        self.assignments: dict[tuple[UUID, UUID], AssignmentResponse] = {}
        self.memory_audits: list[MemoryAuditRecord] = []
        self.interactions: list[dict[str, Any]] = []
        self.commitments: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []
        self.platform_principal: dict[str, Any] | None = None
        self.account_states: dict[UUID, dict[str, Any]] = {}
        self.company_states: dict[UUID, dict[str, Any]] = {}
        self.company_requests: dict[UUID, dict[str, Any]] = {}
        self.activation_links: list[dict[str, Any]] = []
        self.projects: dict[UUID, dict[str, Any]] = {}
        self.tasks: dict[UUID, dict[str, Any]] = {}
        self.events: list[PlatformEventResponse] = []
        self._event_seq: int = 0
        self.member_access: dict[tuple[UUID, UUID], dict[str, Any]] = {}
        self.admin_grants: dict[tuple[UUID, UUID], set[AdminCapability]] = {}
        self.connection_requests: dict[UUID, dict[str, Any]] = {}
        self.project_staff: dict[tuple[UUID, UUID], dict[str, Any]] = {}
        self.milestones: dict[UUID, dict[str, Any]] = {}
        self.task_submissions: list[dict[str, Any]] = []
        self.task_decisions: list[dict[str, Any]] = []
        self.project_feedback: dict[tuple[UUID, UUID], dict[str, Any]] = {}
        self.task_events: list[dict[str, Any]] = []
        self.channels: dict[UUID, dict[str, Any]] = {}
        self.messages: list[dict[str, Any]] = []
        self._msg_seq: int = 0
        self.read_positions: dict[tuple[UUID, UUID], dict[str, Any]] = {}
        self.change_requests: dict[tuple[UUID, int], dict[str, Any]] = {}
        self.attachments: dict[UUID, dict[str, Any]] = {}
        self.storage_objects: dict[str, bytes] = {}
        self.notifications: list[dict[str, Any]] = []
        self.notification_sources: list[dict[str, Any]] = []
        self.outbox: list[dict[str, Any]] = []
        self.notification_preferences: dict[UUID, dict[str, Any]] = {}

    def upsert_user(self, user_id: UUID, email: str, full_name: str) -> UserProfile:
        profile = UserProfile(id=user_id, email=email.lower(), full_name=full_name)
        self.users[user_id] = profile
        return profile

    def get_user(self, user_id: UUID) -> UserProfile | None:
        return self.users.get(user_id)

    def create_business_with_owner(
        self,
        owner_id: UUID,
        owner_email: str,
        owner_name: str,
        business_name: str,
        industry: str | None = None,
    ) -> tuple[BusinessResponse, WorkspaceMembership]:
        self.upsert_user(owner_id, owner_email, owner_name)
        now = datetime.now(timezone.utc)
        business_id = uuid4()
        biz = BusinessResponse(
            id=business_id,
            name=business_name.strip(),
            slug=make_business_slug(business_name, str(business_id)),
            industry=industry,
            hindsight_bank_id=make_hindsight_bank_id(business_id),
            retention_days=365,
            created_by=owner_id,
            created_at=now,
            updated_at=now,
        )
        self.businesses[business_id] = biz
        self.members[(business_id, owner_id)] = {
            "id": uuid4(),
            "business_id": business_id,
            "user_id": owner_id,
            "role": "owner",
            "status": "active",
            "created_at": now,
        }
        self.member_access[(business_id, owner_id)] = {
            "business_id": business_id,
            "user_id": owner_id,
            "base_role": "owner",
            "access_kind": "admin",
            "job": None,
            "held": False,
        }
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

    def _resolve_member_access(
        self, business_id: UUID, user_id: UUID
    ) -> tuple[bool, AccessKind, EmployeeSpecialty | None, bool, list[AdminCapability]]:
        biz = self.businesses.get(business_id)
        mem = self.members.get((business_id, user_id))
        ma = self.member_access.get((business_id, user_id))
        base_role = mem["role"] if mem else "employee"
        is_founder = bool(biz and biz.created_by == user_id and base_role == "owner")
        if ma is None:
            access_kind: AccessKind = (
                "admin" if base_role == "owner" else ("client" if base_role == "client" else "employee")
            )
            job: EmployeeSpecialty | None = "general" if access_kind == "employee" else None
            held = bool(mem and mem["status"] != "active")
        else:
            access_kind = ma["access_kind"]
            job = ma.get("job")
            held = bool(ma.get("held", False))
        if is_founder or base_role == "owner":
            caps = list(ALL_ADMIN_CAPABILITIES)
        elif access_kind == "admin":
            caps = sorted(self.admin_grants.get((business_id, user_id), set()))  # type: ignore[assignment]
        else:
            caps = []
        return is_founder, access_kind, job, held, caps

    def _to_member_response(self, business_id: UUID, user_id: UUID) -> BusinessMemberResponse:
        row = self.members[(business_id, user_id)]
        user = self.users[user_id]
        is_founder, access_kind, job, held, caps = self._resolve_member_access(business_id, user_id)
        return BusinessMemberResponse(
            id=row["id"],
            business_id=business_id,
            user_id=user_id,
            email=user.email,
            full_name=user.full_name,
            role=row["role"],
            status=row["status"],
            is_founder=is_founder,
            access_kind=access_kind,
            job=job,
            held=held,
            capabilities=caps,
            created_at=row["created_at"],
        )

    def list_user_memberships(self, user_id: UUID) -> list[WorkspaceMembership]:
        result: list[WorkspaceMembership] = []
        for (biz_id, uid), row in self.members.items():
            if uid == user_id and row["status"] == "active":
                if self.get_company_lifecycle_state(biz_id) != "active":
                    continue
                biz = self.businesses[biz_id]
                is_founder, access_kind, job, held, caps = self._resolve_member_access(biz_id, uid)
                result.append(
                    WorkspaceMembership(
                        business_id=biz.id,
                        business_name=biz.name,
                        business_slug=biz.slug,
                        hindsight_bank_id=biz.hindsight_bank_id,
                        bank_status=biz.bank_status,
                        role=row["role"],
                        status=row["status"],
                        is_founder=is_founder,
                        access_kind=access_kind,
                        job=job,
                        held=held,
                        capabilities=caps,
                    )
                )
        return result

    def get_business(self, business_id: UUID) -> BusinessResponse | None:
        return self.businesses.get(business_id)

    def list_business_members(self, business_id: UUID) -> list[BusinessMemberResponse]:
        items: list[BusinessMemberResponse] = []
        for (bid, uid) in self.members:
            if bid != business_id:
                continue
            items.append(self._to_member_response(bid, uid))
        return items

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
            target = self.clients.get(client_id)
            if not target or target.business_id != business_id or target.deleted_at is not None or target.status == "archived":
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target client not found in this business",
                )

        inv_id = uuid4()
        expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        invited_access_kind: Literal["standard", "admin"] = "admin" if grant_admin else "standard"
        invited_caps = sorted(set(capabilities or [])) if grant_admin else []
        invited_job = None if (role == "client" or grant_admin) else (specialty or "general")
        record = {
            "id": inv_id,
            "business_id": business_id,
            "email": email.lower(),
            "role": role,
            "client_id": client_id,
            "invited_access_kind": invited_access_kind,
            "invited_job": invited_job,
            "invited_capabilities": invited_caps,
            "invited_by": invited_by,
            "token_hash": token_hash,
            "status": "pending",
            "expires_at": expires_at,
        }
        self.invitations[token_hash] = record
        return InvitationResponse(
            id=inv_id,
            business_id=business_id,
            email=email.lower(),
            role=role,  # type: ignore[arg-type]
            client_id=client_id,
            invited_access_kind=invited_access_kind,
            invited_job=invited_job,
            invited_capabilities=invited_caps,  # type: ignore[arg-type]
            status="pending",
            expires_at=expires_at,
        )

    def check_invitation_limits(self, business_id: UUID, email: str) -> None:
        pass

    def accept_invitation(
        self,
        user_id: UUID,
        user_email: str,
        user_name: str,
        token_hash: str,
    ) -> WorkspaceMembership:
        inv = self.invitations.get(token_hash)
        if not inv or inv["status"] != "pending":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invitation is invalid or no longer pending",
            )
        if inv["email"].lower() != user_email.lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invitation email does not match authenticated user",
            )
        if inv["expires_at"] < datetime.now(timezone.utc):
            inv["status"] = "expired"
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Invitation has expired",
            )

        self.upsert_user(user_id, user_email, user_name)
        now = datetime.now(timezone.utc)
        business_id = inv["business_id"]
        if (business_id, user_id) in self.members:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User is already a member of this business",
            )
        self.members[(business_id, user_id)] = {
            "id": uuid4(),
            "business_id": business_id,
            "user_id": user_id,
            "role": inv["role"],
            "invited_by": inv.get("invited_by"),
            "status": "active",
            "created_at": now,
        }
        if inv["role"] == "client" and inv["client_id"]:
            c = self.clients[inv["client_id"]]
            self.clients[c.id] = c.model_copy(update={"portal_user_id": user_id})
            access_kind: AccessKind = "client"
            job: EmployeeSpecialty | None = None
        elif inv.get("invited_access_kind") == "admin":
            access_kind = "admin"
            job = None
            caps = set(inv.get("invited_capabilities") or [])
            if caps:
                self.admin_grants[(business_id, user_id)] = caps
        else:
            access_kind = "employee"
            job = inv.get("invited_job") or "general"

        self.member_access[(business_id, user_id)] = {
            "business_id": business_id,
            "user_id": user_id,
            "base_role": inv["role"],
            "access_kind": access_kind,
            "job": job,
            "held": False,
        }

        inv["status"] = "accepted"
        for m in self.list_user_memberships(user_id):
            if m.business_id == business_id:
                return m
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to resolve accepted workspace membership",
        )

    def list_invitations(
        self,
        business_id: UUID,
        status_filter: str | None = None,
    ) -> list[InvitationResponse]:
        items: list[InvitationResponse] = []
        for inv in self.invitations.values():
            if inv["business_id"] != business_id:
                continue
            if status_filter is not None and inv["status"] != status_filter:
                continue
            items.append(
                InvitationResponse(
                    id=inv["id"],
                    business_id=inv["business_id"],
                    email=inv["email"],
                    role=inv["role"],
                    client_id=inv["client_id"],
                    invited_access_kind=inv.get("invited_access_kind", "standard"),
                    invited_job=inv.get("invited_job"),
                    invited_capabilities=list(inv.get("invited_capabilities") or []),
                    status=inv["status"],
                    expires_at=inv["expires_at"],
                )
            )
        return list(reversed(items))

    def revoke_invitation(
        self,
        business_id: UUID,
        invitation_id: UUID,
    ) -> InvitationResponse:
        target = None
        for inv in self.invitations.values():
            if inv["id"] == invitation_id and inv["business_id"] == business_id:
                target = inv
                break
        if target is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invitation not found",
            )
        if target["status"] != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot revoke invitation with status '{target['status']}'",
            )
        target["status"] = "revoked"
        return InvitationResponse(
            id=target["id"],
            business_id=target["business_id"],
            email=target["email"],
            role=target["role"],
            client_id=target["client_id"],
            invited_access_kind=target.get("invited_access_kind", "standard"),
            invited_job=target.get("invited_job"),
            invited_capabilities=list(target.get("invited_capabilities") or []),
            status="revoked",
            expires_at=target["expires_at"],
        )

    def create_client(
        self,
        business_id: UUID,
        created_by: UUID,
        payload: ClientCreateRequest,
        auto_assign_creator: bool = False,
    ) -> ClientResponse:
        now = datetime.now(timezone.utc)
        cid = uuid4()
        client = ClientResponse(
            id=cid,
            business_id=business_id,
            name=payload.name.strip(),
            email=payload.email,
            phone=payload.phone,
            company_name=payload.company_name,
            industry=payload.industry,
            status="active",
            portal_user_id=None,
            notes=payload.notes,
            created_by=created_by,
            created_at=now,
            updated_at=now,
        )
        self.clients[cid] = client
        if auto_assign_creator:
            self.assignments[(cid, created_by)] = AssignmentResponse(
                id=uuid4(),
                business_id=business_id,
                client_id=cid,
                user_id=created_by,
                assigned_by=created_by,
                created_at=now,
            )
        return client

    def _ctx_has_all_clients(self, ctx: WorkspaceContext) -> bool:
        return ctx.is_founder or ctx.role == "owner" or (
            ctx.access_kind == "admin" and "clients" in ctx.capabilities
        )

    def list_clients_for_context(self, ctx: WorkspaceContext) -> list[ClientResponse]:
        biz_clients = [
            c for c in self.clients.values()
            if c.business_id == ctx.business_id and c.deleted_at is None and c.status != "archived"
        ]
        if self._ctx_has_all_clients(ctx):
            return biz_clients
        if ctx.access_kind == "admin":
            return []
        if ctx.role == "employee":
            return [c for c in biz_clients if (c.id, ctx.user_id) in self.assignments]
        return [
            redact_client_for_role(c, ctx.role)
            for c in biz_clients
            if c.portal_user_id == ctx.user_id
        ]

    def get_client_for_context(
        self, ctx: WorkspaceContext, client_id: UUID
    ) -> ClientResponse | None:
        client = self.clients.get(client_id)
        if (
            not client
            or client.business_id != ctx.business_id
            or client.deleted_at is not None
            or client.status == "archived"
        ):
            return None
        if self._ctx_has_all_clients(ctx):
            return client
        if ctx.access_kind == "admin":
            return None
        if ctx.role == "employee":
            return client if (client_id, ctx.user_id) in self.assignments else None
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
        client = self.clients.get(client_id)
        if not client or client.business_id != business_id or client.deleted_at is not None or client.status == "archived":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Client not found in this business",
            )
        member = self.members.get((business_id, employee_user_id))
        if not member or member["status"] != "active" or member["role"] not in {"employee", "owner"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target user must be an active employee or owner in this business",
            )
        assignment = AssignmentResponse(
            id=uuid4(),
            business_id=business_id,
            client_id=client_id,
            user_id=employee_user_id,
            assigned_by=assigned_by,
            created_at=datetime.now(timezone.utc),
        )
        self.assignments[(client_id, employee_user_id)] = assignment
        return assignment

    def remove_employee_assignment(
        self,
        business_id: UUID,
        client_id: UUID,
        employee_user_id: UUID,
    ) -> bool:
        assignment = self.assignments.get((client_id, employee_user_id))
        if not assignment or assignment.business_id != business_id:
            return False
        del self.assignments[(client_id, employee_user_id)]
        return True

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
        record = MemoryAuditRecord(
            id=uuid4(),
            business_id=business_id,
            client_id=client_id,
            actor_user_id=actor_user_id,
            operation=operation,
            hindsight_bank_id=hindsight_bank_id,
            hindsight_memory_id=hindsight_memory_id,
            hindsight_operation_id=hindsight_operation_id,
            status=status,
            request_summary=request_summary,
            error_message=error_message,
            created_at=datetime.now(timezone.utc),
        )
        if operation == "create_bank" and status in {"success", "failed"}:
            self.businesses[business_id].bank_status = "ready" if status == "success" else "failed"
        self.memory_audits.insert(0, record)
        return record

    def list_memory_audit(
        self,
        ctx: WorkspaceContext,
        client_id: UUID | None = None,
        limit: int = 50,
    ) -> list[MemoryAuditRecord]:
        if ctx.role == "client":
            return []
        rows = [a for a in self.memory_audits if a.business_id == ctx.business_id]
        if client_id is not None:
            rows = [a for a in rows if a.client_id == client_id]
        elif self._ctx_has_all_clients(ctx) or (ctx.access_kind == "admin" and "ai" in ctx.capabilities):
            pass
        elif ctx.access_kind == "admin":
            return []
        elif ctx.role == "employee":
            assigned_ids = {
                cid for (cid, uid), asg in self.assignments.items()
                if uid == ctx.user_id and asg.business_id == ctx.business_id
            }
            rows = [a for a in rows if a.client_id in assigned_ids]
        return rows[:limit]

    def archive_client(
        self,
        business_id: UUID,
        client_id: UUID,
    ) -> ClientArchiveResponse | None:
        client = self.clients.get(client_id)
        if not client or client.business_id != business_id or client.deleted_at is not None:
            return None
        now = datetime.now(timezone.utc)
        self.clients[client_id] = client.model_copy(
            update={"status": "archived", "deleted_at": now, "updated_at": now}
        )
        for inv in self.invitations.values():
            if inv["business_id"] == business_id and inv["client_id"] == client_id and inv["status"] == "pending":
                inv["status"] = "revoked"
        for key in [k for k, v in self.assignments.items() if k[0] == client_id and v.business_id == business_id]:
            del self.assignments[key]
        if client.portal_user_id is not None:
            mem = self.members.get((business_id, client.portal_user_id))
            if mem and mem["role"] == "client" and mem["status"] == "active":
                mem["status"] = "suspended"
        return ClientArchiveResponse(
            id=client_id,
            business_id=business_id,
            status="archived",
            deleted_at=now,
        )

    def get_dashboard_overview(
        self,
        ctx: WorkspaceContext,
    ) -> DashboardOverviewResponse:
        if ctx.role not in {"owner", "employee"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff access required")
        biz = self.businesses[ctx.business_id]
        biz_clients = [c for c in self.clients.values() if c.business_id == ctx.business_id]
        if self._ctx_has_all_clients(ctx):
            scoped_clients = biz_clients
            audits = [a for a in self.memory_audits if a.business_id == ctx.business_id]
        elif ctx.access_kind == "admin":
            scoped_clients = []
            audits = (
                [a for a in self.memory_audits if a.business_id == ctx.business_id]
                if "ai" in ctx.capabilities
                else []
            )
        else:
            assigned_ids = {
                cid for (cid, uid), a in self.assignments.items()
                if uid == ctx.user_id and a.business_id == ctx.business_id
            }
            scoped_clients = [c for c in biz_clients if c.id in assigned_ids]
            audits = [a for a in self.memory_audits if a.business_id == ctx.business_id and a.client_id in assigned_ids]

        active_client_ids = {
            c.id for c in scoped_clients if c.deleted_at is None and c.status != "archived"
        }
        active = sum(1 for c in scoped_clients if c.deleted_at is None and c.status == "active")
        inactive = sum(1 for c in scoped_clients if c.deleted_at is None and c.status == "inactive")
        archived = sum(1 for c in scoped_clients if c.deleted_at is not None or c.status == "archived")
        interactions = [
            i for i in self.interactions
            if UUID(str(i["business_id"])) == ctx.business_id
            and UUID(str(i["client_id"])) in active_client_ids
        ]
        interactions.sort(key=lambda i: i["occurred_at"], reverse=True)
        open_statuses = {"pending", "in_progress", "awaiting_approval", "approved"}
        commitments = [
            c for c in self.commitments
            if UUID(str(c["business_id"])) == ctx.business_id
            and UUID(str(c["client_id"])) in active_client_ids
            and c["status"] in open_statuses
        ]
        commitments.sort(key=lambda c: (c.get("due_date") is None, c.get("due_date") or datetime.max.replace(tzinfo=timezone.utc)))
        awaiting_count = sum(1 for c in commitments if c["status"] == "awaiting_approval")
        retained = sum(1 for a in audits if a.operation == "retain" and a.status == "success")
        recalled = sum(1 for a in audits if a.operation == "recall" and a.status == "success")
        reflected = sum(1 for a in audits if a.operation == "reflect" and a.status == "success")
        failed = sum(1 for a in audits if a.status == "failed")
        return DashboardOverviewResponse(
            business_id=biz.id,
            role=ctx.role,  # type: ignore[arg-type]
            hindsight_bank_id=biz.hindsight_bank_id,
            bank_status=biz.bank_status,
            clients=DashboardClientStats(
                total=active + inactive,
                active=active,
                inactive=inactive,
                archived=archived,
            ),
            recent_interactions_count=len(interactions),
            recent_interactions=[
                DashboardInteractionSummary.model_validate(i) for i in interactions[:10]
            ],
            pending_commitments_count=len(commitments),
            awaiting_approval_count=awaiting_count,
            upcoming_commitments=[
                DashboardCommitmentSummary.model_validate(c) for c in commitments[:10]
            ],
            memory=DashboardMemorySummary(
                total_events=len(audits),
                retained=retained,
                recalled=recalled,
                reflected=reflected,
                failed=failed,
                recent=[a.model_dump(mode="json") for a in audits[:10]],
            ),
        )

    def is_platform_ceo(self, user_id: UUID) -> tuple[bool, datetime | None]:
        if not self.platform_principal:
            return False, None
        if self.platform_principal["user_id"] != user_id:
            return False, None
        return True, self.platform_principal["bound_at"]

    def get_company_lifecycle_state(
        self, business_id: UUID
    ) -> Literal["activation_pending", "active", "suspended"]:
        st = self.company_states.get(business_id)
        if not st:
            return "active"
        return st.get("state", "active")

    def bind_platform_ceo(
        self,
        user_id: UUID,
        bound_by: str = "operator_cli",
        rotate: bool = False,
    ) -> datetime:
        if user_id not in self.users:
            raise ValueError("Target user must exist before binding as Platform CEO")
        state, _ = self.get_account_state(user_id)
        if state != "active":
            raise ValueError("Suspended user cannot be bound as Platform CEO")
        if self.platform_principal and self.platform_principal["user_id"] != user_id and not rotate:
            raise ValueError("Platform CEO singleton is already bound")
        now = datetime.now(timezone.utc)
        self.platform_principal = {
            "user_id": user_id,
            "bound_at": now,
            "bound_by": bound_by,
        }
        return now

    def get_account_state(self, user_id: UUID) -> tuple[Literal["active", "suspended"], datetime | None]:
        rec = self.account_states.get(user_id)
        if not rec:
            return "active", None
        return rec["state"], rec.get("token_valid_after")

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
        user = self.users.get(user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        now = datetime.now(timezone.utc)
        prev = self.account_states.get(user_id, {})
        self.account_states[user_id] = {
            "state": state,
            "token_valid_after": revoke_before or (now if state == "suspended" else prev.get("token_valid_after")),
            "reason": reason.strip(),
            "changed_by": actor_id,
            "changed_at": now,
        }
        return PlatformUserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_platform_ceo=is_ceo,
            account_state=state,
            membership_count=sum(1 for (bid, uid) in self.members if uid == user_id),
            state_changed_at=now,
            state_reason=reason.strip(),
            created_at=now,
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
        self._event_seq += 1
        ev = PlatformEventResponse(
            id=self._event_seq,
            occurred_at=datetime.now(timezone.utc),
            business_id=business_id,
            actor=actor,
            actor_kind=actor_kind,
            action=action,
            object_kind=object_kind,
            object_id=object_id,
            trace_id=trace_id,
            result=result,
            reason_code=reason_code,
            metadata=metadata or {},
        )
        self.events.append(ev)
        return ev

    def list_platform_companies(
        self,
        state_filter: str | None = None,
        limit: int = 100,
    ) -> list[PlatformCompanySummary]:
        out: list[PlatformCompanySummary] = []
        for biz in list(self.businesses.values())[:limit]:
            st = self.company_states.get(biz.id, {})
            lifecycle: Literal["activation_pending", "active", "suspended"] = st.get("state", "active")
            if state_filter and lifecycle != state_filter:
                continue
            out.append(
                PlatformCompanySummary(
                    id=biz.id,
                    name=biz.name,
                    slug=biz.slug,
                    industry=biz.industry,
                    hindsight_bank_id=biz.hindsight_bank_id,
                    bank_status=biz.bank_status,
                    lifecycle_state=lifecycle,
                    origin=st.get("origin", "legacy"),
                    member_count=sum(1 for (bid, _) in self.members if bid == biz.id),
                    client_count=sum(
                        1 for c in self.clients.values() if c.business_id == biz.id and c.deleted_at is None
                    ),
                    created_by=biz.created_by,
                    created_at=biz.created_at,
                )
            )
        return out

    def update_platform_company_state(
        self,
        business_id: UUID,
        state: Literal["active", "suspended"],
        actor_id: UUID,
        reason: str,
        trace_id: UUID,
    ) -> PlatformCompanySummary:
        if business_id not in self.businesses:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
        cur = self.company_states.get(business_id, {"origin": "legacy"})
        cur["state"] = state
        cur["changed_at"] = datetime.now(timezone.utc)
        self.company_states[business_id] = cur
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
        return next(c for c in self.list_platform_companies(limit=500) if c.id == business_id)

    def list_platform_users(self, limit: int = 100) -> list[PlatformUserSummary]:
        out: list[PlatformUserSummary] = []
        now = datetime.now(timezone.utc)
        for u in list(self.users.values())[:limit]:
            is_ceo, _ = self.is_platform_ceo(u.id)
            st = self.account_states.get(u.id, {})
            out.append(
                PlatformUserSummary(
                    id=u.id,
                    email=u.email,
                    full_name=u.full_name,
                    is_platform_ceo=is_ceo,
                    account_state="suspended" if st.get("state") == "suspended" else "active",
                    membership_count=sum(1 for (_, uid) in self.members if uid == u.id),
                    state_changed_at=st.get("changed_at"),
                    state_reason=st.get("reason"),
                    created_at=now,
                )
            )
        return out

    def list_platform_projects(self, limit: int = 100) -> list[PlatformProjectSummary]:
        out: list[PlatformProjectSummary] = []
        for p in list(self.projects.values())[:limit]:
            biz = self.businesses.get(p["business_id"])
            out.append(
                PlatformProjectSummary(
                    id=p["id"],
                    business_id=p["business_id"],
                    business_name=biz.name if biz else None,
                    client_id=p["client_id"],
                    title=p["title"],
                    state=p["state"],
                    due_at=p.get("due_at"),
                )
            )
        return out

    def list_platform_events(
        self,
        limit: int = 100,
        result_filter: str | None = None,
    ) -> list[PlatformEventResponse]:
        items = list(reversed(self.events))
        if result_filter:
            items = [e for e in items if e.result == result_filter]
        return items[:limit]

    def _build_platform_risks(
        self,
        companies: list[PlatformCompanySummary],
        pending_apps: int,
        overdue_work: int,
        ceo_mfa_enforced: bool,
    ) -> tuple[list[PlatformRiskItem], int, int]:
        risks: list[PlatformRiskItem] = []
        suspended_cos = sum(1 for c in companies if c.lifecycle_state == "suspended")
        banks_unready = sum(1 for c in companies if c.bank_status != "ready")
        failed_mem = sum(1 for a in self.memory_audits if a.status == "failed")
        if suspended_cos:
            risks.append(
                PlatformRiskItem(
                    code="suspended_companies",
                    severity="medium",
                    title="Companies on Hold",
                    detail=f"{suspended_cos} company workspace(s) suspended.",
                    count=suspended_cos,
                )
            )
        if overdue_work:
            risks.append(
                PlatformRiskItem(
                    code="overdue_work",
                    severity="high",
                    title="Overdue Scheduled Work",
                    detail=f"{overdue_work} open task(s) past due date.",
                    count=overdue_work,
                )
            )
        if not ceo_mfa_enforced:
            risks.append(
                PlatformRiskItem(
                    code="ceo_mfa_optional",
                    severity="low",
                    title="CEO AAL2 MFA Enforcement Disabled by Config",
                    detail="Enable CEO_REQUIRE_MFA=true after enrolling TOTP on the CEO account.",
                    count=1,
                )
            )
        return risks, failed_mem, banks_unready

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
        pending_apps = sum(1 for r in self.company_requests.values() if r.get("state") == "pending")
        now = datetime.now(timezone.utc)
        pending_work = sum(
            1
            for t in self.tasks.values()
            if t.get("state") in {"proposed", "pending", "assigned", "in_progress", "submitted", "changes_requested"}
        )
        completed_work = sum(1 for t in self.tasks.values() if t.get("state") == "completed")
        overdue_work = sum(
            1
            for t in self.tasks.values()
            if t.get("due_at") and t.get("state") not in {"completed", "cancelled", "rejected"} and t["due_at"] < now
        )
        risks, failed_mem, banks_unready = self._build_platform_risks(
            companies, pending_apps, overdue_work, ceo_mfa_enforced
        )
        events = self.list_platform_events(limit=25)
        return PlatformOverviewResponse(
            total_companies=len(companies),
            active_companies=sum(1 for c in companies if c.lifecycle_state == "active"),
            suspended_companies=sum(1 for c in companies if c.lifecycle_state == "suspended"),
            activation_pending_companies=sum(1 for c in companies if c.lifecycle_state == "activation_pending"),
            pending_applications=pending_apps,
            company_admins=sum(1 for m in self.members.values() if m["role"] == "owner" and m["status"] == "active"),
            employees=sum(1 for m in self.members.values() if m["role"] == "employee" and m["status"] == "active"),
            clients=sum(1 for c in self.clients.values() if c.deleted_at is None),
            active_projects=sum(1 for p in self.projects.values() if p.get("state") == "active"),
            pending_work=pending_work,
            completed_work=completed_work,
            overdue_work=overdue_work,
            recent_activity=events[:10],
            operational_risks=risks,
            ai_insights=PlatformAiInsightsSummary(
                groq_configured=groq_configured,
                hindsight_configured=hindsight_configured,
                supabase_memory_configured=supabase_configured,
                total_memory_events=len(self.memory_audits),
                failed_memory_events=failed_mem,
                banks_pending_or_failed=banks_unready,
                note="Configuration status reflects backend settings; live provider calls require verification.",
            ),
            system_health=PlatformSystemHealth(
                environment=environment,
                supabase_configured=supabase_configured,
                groq_configured=groq_configured,
                hindsight_configured=hindsight_configured,
                brevo_configured=brevo_configured,
                ceo_mfa_enforced=ceo_mfa_enforced,
            ),
            audit_history=events,
        )

    def get_platform_analytics(self) -> PlatformAnalyticsResponse:
        companies = self.list_platform_companies(limit=500)
        def _tally(vals):
            out: dict[str, int] = {}
            for v in vals:
                out[v] = out.get(v, 0) + 1
            return out
        return PlatformAnalyticsResponse(
            companies_by_state=_tally(c.lifecycle_state for c in companies),
            members_by_role=_tally(m["role"] for m in self.members.values()),
            applications_by_state=_tally(r["state"] for r in self.company_requests.values()),
            projects_by_state=_tally(p["state"] for p in self.projects.values()),
            tasks_by_state=_tally(t["state"] for t in self.tasks.values()),
            audit_events_by_result=_tally(e.result for e in self.events),
            definitions={
                "companies_by_state": "Businesses grouped by company_state lifecycle status.",
                "members_by_role": "Workspace members grouped by base role.",
                "audit_events_by_result": "Audit events grouped by allowed/denied/failed outcome.",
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
        overview = self.get_platform_overview(
            supabase_configured=supabase_configured,
            groq_configured=groq_configured,
            hindsight_configured=hindsight_configured,
            brevo_configured=brevo_configured,
            ceo_mfa_enforced=ceo_mfa_enforced,
            environment=environment,
        )
        return PlatformInsightsResponse(
            risks=overview.operational_risks,
            ai_summary=overview.ai_insights,
            system_health=overview.system_health,
        )

    def _hydrate_application(self, r: dict[str, Any]) -> CompanyApplicationResponse:
        user = self.users.get(r["applicant"])
        biz_id = r.get("business_id")
        lifecycle = self.get_company_lifecycle_state(biz_id) if biz_id else None
        open_link = next(
            (ln for ln in self.activation_links if ln["business_id"] == biz_id and ln["closed_at"] is None),
            None,
        )
        return CompanyApplicationResponse(
            id=r["id"],
            applicant=r["applicant"],
            applicant_email=user.email if user else None,
            applicant_name=user.full_name if user else None,
            requested_name=r["requested_name"],
            industry=r.get("industry"),
            contact_email=r.get("contact_email"),
            contact_phone=r.get("contact_phone"),
            description=r.get("description"),
            request_key=r["request_key"],
            submitted_at=r["submitted_at"],
            state=r["state"],
            decided_by=r.get("decided_by"),
            decided_at=r.get("decided_at"),
            reason=r.get("reason"),
            business_id=biz_id,
            company_lifecycle_state=lifecycle,
            activation_expires_at=open_link["expires_at"] if open_link else None,
        )

    def submit_company_application(
        self,
        applicant_id: UUID,
        payload: CompanyApplicationCreateRequest,
    ) -> CompanyApplicationResponse:
        for req in self.company_requests.values():
            if req["applicant"] == applicant_id and req["request_key"] == payload.request_key:
                return self._hydrate_application(req)
        for req in self.company_requests.values():
            if req["applicant"] == applicant_id and req["state"] == "pending":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="You already have a pending company application",
                )
        req_id = uuid4()
        rec = {
            "id": req_id,
            "applicant": applicant_id,
            "requested_name": payload.company_name.strip(),
            "industry": payload.industry.strip() if payload.industry else None,
            "contact_email": str(payload.contact_email).lower() if payload.contact_email else None,
            "contact_phone": payload.contact_phone.strip() if payload.contact_phone else None,
            "description": payload.description.strip() if payload.description else None,
            "request_key": payload.request_key,
            "submitted_at": datetime.now(timezone.utc),
            "state": "pending",
            "decided_by": None,
            "decided_at": None,
            "reason": None,
            "business_id": None,
        }
        self.company_requests[req_id] = rec
        return self._hydrate_application(rec)

    def list_my_company_applications(self, applicant_id: UUID) -> list[CompanyApplicationResponse]:
        items = [r for r in self.company_requests.values() if r["applicant"] == applicant_id]
        items.sort(key=lambda r: r["submitted_at"], reverse=True)
        return [self._hydrate_application(r) for r in items]

    def withdraw_company_application(
        self,
        application_id: UUID,
        applicant_id: UUID,
        trace_id: UUID,
    ) -> CompanyApplicationResponse:
        rec = self.company_requests.get(application_id)
        if not rec or rec["applicant"] != applicant_id or rec["state"] != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending applications owned by the caller can be withdrawn",
            )
        rec["state"] = "withdrawn"
        rec["decided_by"] = applicant_id
        rec["decided_at"] = datetime.now(timezone.utc)
        rec["reason"] = "Withdrawn by applicant"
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
        return self._hydrate_application(rec)

    def list_platform_applications(
        self,
        state_filter: str | None = None,
        limit: int = 100,
    ) -> list[CompanyApplicationResponse]:
        items = list(self.company_requests.values())
        if state_filter:
            items = [r for r in items if r["state"] == state_filter]
        items.sort(key=lambda r: r["submitted_at"], reverse=True)
        return [self._hydrate_application(r) for r in items[:limit]]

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
        rec = self.company_requests.get(application_id)
        if not rec:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
        if rec["applicant"] == ceo_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CEO cannot decide own application")

        if decision == "reject":
            clean_reason = (reason or "").strip()
            if not clean_reason:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection reason is required")
            if rec["state"] == "rejected":
                return self._hydrate_application(rec), False
            if rec["state"] != "pending":
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application is already finalized")
            rec["state"] = "rejected"
            rec["decided_by"] = ceo_id
            rec["decided_at"] = datetime.now(timezone.utc)
            rec["reason"] = clean_reason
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
            return self._hydrate_application(rec), False

        if rec["state"] == "approved":
            return self._hydrate_application(rec), False
        if rec["state"] != "pending":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Application is already finalized")
        if not token_hash or not expires_at:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Activation digest required")

        applicant = self.users[rec["applicant"]]
        biz, _ = self.create_business_with_owner(
            owner_id=applicant.id,
            owner_email=applicant.email,
            owner_name=applicant.full_name,
            business_name=rec["requested_name"],
            industry=rec.get("industry"),
        )
        rec["state"] = "approved"
        rec["decided_by"] = ceo_id
        rec["decided_at"] = datetime.now(timezone.utc)
        rec["reason"] = (reason or "Approved by Platform CEO").strip()
        rec["business_id"] = biz.id
        self.company_states[biz.id] = {
            "origin": "approved",
            "request_id": application_id,
            "founding_user": applicant.id,
            "state": "activation_pending",
            "changed_at": datetime.now(timezone.utc),
        }
        self.activation_links.append(
            {
                "id": uuid4(),
                "business_id": biz.id,
                "digest": token_hash,
                "issued_at": datetime.now(timezone.utc),
                "expires_at": expires_at,
                "closed_at": None,
                "outcome": None,
            }
        )
        self.record_audit_event(
            business_id=biz.id,
            actor=ceo_id,
            actor_kind="ceo",
            action="platform.application.approved",
            object_kind="company_request",
            object_id=application_id,
            trace_id=trace_id,
            result="allowed",
            reason_code=rec["reason"][:120],
        )
        return self._hydrate_application(rec), True

    def accept_company_activation(
        self,
        actor_id: UUID,
        token_hash: str,
        trace_id: UUID,
    ) -> WorkspaceMembership:
        now = datetime.now(timezone.utc)
        link = next(
            (ln for ln in self.activation_links if ln["digest"] == token_hash and ln["closed_at"] is None),
            None,
        )
        if not link:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This activation link is invalid, expired, revoked, or already used.",
            )
        if link["expires_at"] <= now:
            link["closed_at"] = now
            link["outcome"] = "expired"
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This activation link is invalid, expired, revoked, or already used.",
            )
        cs = self.company_states.get(link["business_id"])
        state, _ = self.get_account_state(actor_id)
        if not cs or cs["founding_user"] != actor_id or cs["state"] != "activation_pending" or state != "active":
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This activation link is invalid, expired, revoked, or already used.",
            )
        link["closed_at"] = now
        link["outcome"] = "accepted"
        cs["state"] = "active"
        cs["changed_at"] = now
        biz_id = link["business_id"]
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
        for m in self.list_user_memberships(actor_id):
            if m.business_id == biz_id:
                return m
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activated membership unavailable")

    def reissue_company_activation(
        self,
        business_id: UUID,
        ceo_id: UUID,
        token_hash: str,
        expires_at: datetime,
        trace_id: UUID,
    ) -> tuple[str, str, datetime]:
        cs = self.company_states.get(business_id)
        if not cs or cs.get("state") != "activation_pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only activation_pending companies can reissue activation links",
            )
        now = datetime.now(timezone.utc)
        for ln in self.activation_links:
            if ln["business_id"] == business_id and ln["closed_at"] is None:
                ln["closed_at"] = now
                ln["outcome"] = "revoked"
        self.activation_links.append(
            {
                "id": uuid4(),
                "business_id": business_id,
                "digest": token_hash,
                "issued_at": now,
                "expires_at": expires_at,
                "closed_at": None,
                "outcome": None,
            }
        )
        biz = self.businesses[business_id]
        founder = self.users[cs["founding_user"]]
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
        return (founder.email, biz.name, expires_at)

    def revoke_company_activation(
        self,
        business_id: UUID,
        ceo_id: UUID,
        trace_id: UUID,
    ) -> ActivationActionResponse:
        now = datetime.now(timezone.utc)
        revoked = False
        for ln in self.activation_links:
            if ln["business_id"] == business_id and ln["closed_at"] is None:
                ln["closed_at"] = now
                ln["outcome"] = "revoked"
                revoked = True
        if not revoked:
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
        count = 0
        for (bid, uid), row in self.members.items():
            if bid != business_id or row["status"] != "active":
                continue
            if exclude_user_id is not None and uid == exclude_user_id:
                continue
            _, access_kind, _, held, _ = self._resolve_member_access(bid, uid)
            if access_kind == "admin" and not held:
                count += 1
        return count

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
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot modify your own admin grants",
            )
        mem = self.members.get((business_id, target_user_id))
        if not mem:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
        if mem["status"] != "active" or mem["role"] == "client":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Target must be an active staff member",
            )
        is_founder, _, _, held, _ = self._resolve_member_access(business_id, target_user_id)
        if is_founder:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Founder admin capabilities are immutable",
            )
        requested = sorted(set(capabilities))
        if not actor_is_founder and not set(requested).issubset(set(actor_capabilities)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot grant capabilities you do not hold",
            )
        self.member_access[(business_id, target_user_id)] = {
            "business_id": business_id,
            "user_id": target_user_id,
            "base_role": mem["role"],
            "access_kind": "admin",
            "job": None,
            "held": held,
        }
        self.admin_grants[(business_id, target_user_id)] = set(requested)  # type: ignore[arg-type]
        self.record_audit_event(
            business_id=business_id,
            actor=actor_id,
            actor_kind="user",
            action="company.admin.grants_updated",
            object_kind="member_access",
            object_id=target_user_id,
            trace_id=trace_id,
            result="allowed",
            metadata={"capabilities": requested},
        )
        return self._to_member_response(business_id, target_user_id)

    def revoke_admin_access(
        self,
        business_id: UUID,
        target_user_id: UUID,
        actor_id: UUID,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        if target_user_id == actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot revoke your own admin access",
            )
        mem = self.members.get((business_id, target_user_id))
        if not mem:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
        is_founder, _, _, held, _ = self._resolve_member_access(business_id, target_user_id)
        if is_founder:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Company founder cannot be stripped of admin access",
            )
        if self._active_admin_count(business_id, exclude_user_id=target_user_id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Company must retain at least one active non-held administrator",
            )
        self.admin_grants.pop((business_id, target_user_id), None)
        self.member_access[(business_id, target_user_id)] = {
            "business_id": business_id,
            "user_id": target_user_id,
            "base_role": mem["role"],
            "access_kind": "employee",
            "job": "general",
            "held": held,
        }
        self.record_audit_event(
            business_id=business_id,
            actor=actor_id,
            actor_kind="user",
            action="company.admin.revoked",
            object_kind="member_access",
            object_id=target_user_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._to_member_response(business_id, target_user_id)

    def update_employee_specialty(
        self,
        business_id: UUID,
        target_user_id: UUID,
        job: EmployeeSpecialty,
        actor_id: UUID,
        trace_id: UUID,
    ) -> BusinessMemberResponse:
        mem = self.members.get((business_id, target_user_id))
        if not mem:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
        _, access_kind, _, held, _ = self._resolve_member_access(business_id, target_user_id)
        if access_kind != "employee":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Specialty applies only to standard employees (never escalates or downgrades admins/clients)",
            )
        self.member_access[(business_id, target_user_id)] = {
            "business_id": business_id,
            "user_id": target_user_id,
            "base_role": mem["role"],
            "access_kind": "employee",
            "job": job,
            "held": held,
        }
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
        return self._to_member_response(business_id, target_user_id)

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
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot hold or unhold your own account",
            )
        mem = self.members.get((business_id, target_user_id))
        if not mem:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
        is_founder, access_kind, job, _, _ = self._resolve_member_access(business_id, target_user_id)
        if is_founder and not actor_is_founder:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Delegated admins cannot hold the company founder",
            )
        if held and access_kind == "admin":
            if self._active_admin_count(business_id, exclude_user_id=target_user_id) == 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Company must retain at least one active non-held administrator",
                )
        self.member_access[(business_id, target_user_id)] = {
            "business_id": business_id,
            "user_id": target_user_id,
            "base_role": mem["role"],
            "access_kind": access_kind,
            "job": job,
            "held": held,
        }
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
        return self._to_member_response(business_id, target_user_id)

    def _hydrate_connection_request(self, rec: dict[str, Any]) -> ConnectionRequestResponse:
        biz = self.businesses.get(rec["business_id"])
        user = self.users.get(rec["applicant"])
        return ConnectionRequestResponse(
            id=rec["id"],
            business_id=rec["business_id"],
            business_name=biz.name if biz else None,
            applicant=rec["applicant"],
            applicant_email=user.email if user else None,
            applicant_name=user.full_name if user else None,
            kind=rec["kind"],
            requested_job=rec.get("requested_job"),
            message=rec.get("message"),
            state=rec["state"],
            submitted_at=rec["submitted_at"],
            decided_by=rec.get("decided_by"),
            decided_at=rec.get("decided_at"),
            client_id=rec.get("client_id"),
            reason=rec.get("reason"),
        )

    def submit_connection_request(
        self,
        applicant_id: UUID,
        payload: ConnectionRequestCreate,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        slug = payload.company_slug.strip().lower()
        target_biz = next((b for b in self.businesses.values() if b.slug.lower() == slug), None)
        if not target_biz or self.get_company_lifecycle_state(target_biz.id) != "active":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Active company not found for supplied slug",
            )
        if (target_biz.id, applicant_id) in self.members:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You are already a member of this company",
            )
        for req in self.connection_requests.values():
            if req["business_id"] == target_biz.id and req["applicant"] == applicant_id and req["state"] == "pending":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A pending connection request already exists for this company",
                )
        req_id = uuid4()
        now = datetime.now(timezone.utc)
        rec = {
            "id": req_id,
            "business_id": target_biz.id,
            "applicant": applicant_id,
            "kind": payload.kind,
            "requested_job": (payload.specialty or "general") if payload.kind == "employee" else None,
            "message": payload.message.strip() if payload.message else None,
            "state": "pending",
            "submitted_at": now,
            "decided_by": None,
            "decided_at": None,
            "client_id": None,
            "reason": None,
        }
        self.connection_requests[req_id] = rec
        self.record_audit_event(
            business_id=target_biz.id,
            actor=applicant_id,
            actor_kind="user",
            action="company.connection_request.submitted",
            object_kind="connection_request",
            object_id=req_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._hydrate_connection_request(rec)

    def list_my_connection_requests(self, applicant_id: UUID) -> list[ConnectionRequestResponse]:
        items = [r for r in self.connection_requests.values() if r["applicant"] == applicant_id]
        items.sort(key=lambda r: r["submitted_at"], reverse=True)
        return [self._hydrate_connection_request(r) for r in items]

    def withdraw_connection_request(
        self,
        request_id: UUID,
        applicant_id: UUID,
        trace_id: UUID,
    ) -> ConnectionRequestResponse:
        rec = self.connection_requests.get(request_id)
        if not rec or rec["applicant"] != applicant_id or rec["state"] != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending connection requests owned by the caller can be withdrawn",
            )
        rec["state"] = "withdrawn"
        self.record_audit_event(
            business_id=rec["business_id"],
            actor=applicant_id,
            actor_kind="user",
            action="company.connection_request.withdrawn",
            object_kind="connection_request",
            object_id=request_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._hydrate_connection_request(rec)

    def list_business_connection_requests(
        self,
        business_id: UUID,
        state_filter: str | None = None,
    ) -> list[ConnectionRequestResponse]:
        items = [r for r in self.connection_requests.values() if r["business_id"] == business_id]
        if state_filter:
            items = [r for r in items if r["state"] == state_filter]
        items.sort(key=lambda r: r["submitted_at"], reverse=True)
        return [self._hydrate_connection_request(r) for r in items]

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
        rec = self.connection_requests.get(request_id)
        if not rec or rec["business_id"] != business_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection request not found")
        if rec["applicant"] == actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot approve or reject your own connection request",
            )
        if rec["state"] != "pending":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Connection request already finalized")
        now = datetime.now(timezone.utc)
        if decision == "reject":
            clean_reason = (reason or "").strip()
            if not clean_reason:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Rejection reason is required",
                )
            rec["state"] = "rejected"
            rec["decided_by"] = actor_id
            rec["decided_at"] = now
            rec["reason"] = clean_reason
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
            return self._hydrate_connection_request(rec)

        applicant_id = rec["applicant"]
        if (business_id, applicant_id) in self.members:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Applicant is already a company member")
        if rec["kind"] == "client":
            if client_id is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="client_id is required when approving a client connection request",
                )
            client = self.clients.get(client_id)
            if not client or client.business_id != business_id or client.deleted_at is not None or client.status == "archived":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target client not found")
            if client.portal_user_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Target client is already linked to a portal user",
                )
            self.clients[client.id] = client.model_copy(update={"portal_user_id": applicant_id})
            self.members[(business_id, applicant_id)] = {
                "id": uuid4(),
                "business_id": business_id,
                "user_id": applicant_id,
                "role": "client",
                "invited_by": actor_id,
                "status": "active",
                "created_at": now,
            }
            self.member_access[(business_id, applicant_id)] = {
                "business_id": business_id,
                "user_id": applicant_id,
                "base_role": "client",
                "access_kind": "client",
                "job": None,
                "held": False,
            }
            rec["client_id"] = client_id
        else:
            chosen_job: EmployeeSpecialty = specialty or rec.get("requested_job") or "general"
            self.members[(business_id, applicant_id)] = {
                "id": uuid4(),
                "business_id": business_id,
                "user_id": applicant_id,
                "role": "employee",
                "invited_by": actor_id,
                "status": "active",
                "created_at": now,
            }
            self.member_access[(business_id, applicant_id)] = {
                "business_id": business_id,
                "user_id": applicant_id,
                "base_role": "employee",
                "access_kind": "employee",
                "job": chosen_job,
                "held": False,
            }

        rec["state"] = "approved"
        rec["decided_by"] = actor_id
        rec["decided_at"] = now
        rec["reason"] = (reason or "Approved by Company Admin").strip()
        self.record_audit_event(
            business_id=business_id,
            actor=actor_id,
            actor_kind="user",
            action="company.connection_request.approved",
            object_kind="connection_request",
            object_id=request_id,
            trace_id=trace_id,
            result="allowed",
        )
        return self._hydrate_connection_request(rec)

    def _build_employee_profile(self, business_id: UUID, uid: UUID) -> EmployeeProfileResponse:
        mem = self.members[(business_id, uid)]
        user = self.users[uid]
        _, access_kind, job, held, caps = self._resolve_member_access(business_id, uid)
        assigned_clients: list[dict[str, Any]] = []
        for (cid, a_uid), asg in self.assignments.items():
            if a_uid == uid and asg.business_id == business_id:
                c = self.clients.get(cid)
                if c and c.deleted_at is None and c.status != "archived":
                    assigned_clients.append({"id": str(c.id), "name": c.name, "status": c.status})
        user_tasks = [
            t for t in self.tasks.values()
            if t.get("business_id") == business_id and t.get("assignee") == uid
        ]
        open_workload = sum(
            1 for t in user_tasks if t.get("state") in {"pending", "assigned", "in_progress", "submitted", "changes_requested", "approved"}
        )
        completed_tasks = sum(1 for t in user_tasks if t.get("state") == "completed")
        proj_ids = {t.get("project_id") for t in user_tasks if t.get("project_id")}
        recent = [
            {
                "id": str(ev.id),
                "action": ev.action,
                "object_kind": ev.object_kind,
                "created_at": ev.occurred_at.isoformat(),
            }
            for ev in self.events
            if ev.business_id == business_id and ev.actor == uid
        ][:15]
        return EmployeeProfileResponse(
            user_id=uid,
            business_id=business_id,
            email=user.email,
            full_name=user.full_name,
            job=job,
            account_status=mem["status"],
            held=held,
            access_kind=access_kind,
            capabilities=caps,
            assigned_clients=assigned_clients,
            assigned_projects_count=len(proj_ids),
            assigned_tasks_count=len(user_tasks),
            open_workload=open_workload,
            completed_tasks=completed_tasks,
            recent_activity=recent,
        )

    def list_employee_profiles(self, business_id: UUID) -> list[EmployeeProfileResponse]:
        profiles: list[EmployeeProfileResponse] = []
        for (bid, uid), row in self.members.items():
            if bid != business_id or row["role"] == "client":
                continue
            profiles.append(self._build_employee_profile(bid, uid))
        profiles.sort(key=lambda p: p.full_name.lower())
        return profiles

    def get_employee_profile(self, business_id: UUID, target_user_id: UUID) -> EmployeeProfileResponse | None:
        row = self.members.get((business_id, target_user_id))
        if not row or row["role"] == "client":
            return None
        return self._build_employee_profile(business_id, target_user_id)

    def get_client_portal_overview(self, ctx: WorkspaceContext) -> ClientPortalOverviewResponse:
        if ctx.role != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client portal access required")
        biz = self.businesses.get(ctx.business_id)
        if not biz:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
        linked = next(
            (
                c
                for c in self.clients.values()
                if c.business_id == ctx.business_id
                and c.portal_user_id == ctx.user_id
                and c.deleted_at is None
                and c.status != "archived"
            ),
            None,
        )
        if not linked:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active portal client profile linked")

        shared_ints = [
            ClientPortalInteractionSummary(
                id=UUID(str(i["id"])),
                title=i.get("title"),
                channel=str(i.get("channel") or "portal"),
                content=str(i["content"]),
                occurred_at=i["occurred_at"],
            )
            for i in self.interactions
            if UUID(str(i["business_id"])) == ctx.business_id
            and UUID(str(i["client_id"])) == linked.id
            and bool(i.get("is_shared_with_client"))
        ]
        shared_ints.sort(key=lambda x: x.occurred_at, reverse=True)

        shared_coms = [
            ClientPortalCommitmentSummary(
                id=UUID(str(c["id"])),
                title=str(c["title"]),
                status=str(c["status"]),
                due_date=c.get("due_date"),
            )
            for c in self.commitments
            if UUID(str(c["business_id"])) == ctx.business_id
            and UUID(str(c["client_id"])) == linked.id
            and bool(c.get("is_shared_with_client"))
        ]

        shared_docs = [
            ClientPortalDocumentSummary(
                id=UUID(str(d["id"])),
                file_name=str(d["file_name"]),
                file_type=str(d["file_type"]),
                verified_at=d.get("verified_at"),
                extracted_text=d.get("extracted_text"),
            )
            for d in self.documents
            if UUID(str(d["business_id"])) == ctx.business_id
            and UUID(str(d["client_id"])) == linked.id
            and bool(d.get("is_shared_with_client"))
            and d.get("extraction_status") == "verified"
        ]

        shared_projs = [
            {
                "id": str(p["id"]),
                "name": p.get("title") or p.get("name"),
                "status": p.get("state") or p.get("status"),
                "published_summary": p.get("published_summary"),
            }
            for p in self.projects.values()
            if p.get("business_id") == ctx.business_id
            and p.get("client_id") == linked.id
            and (p.get("published_at") is not None or bool(p.get("is_published_to_client")))
            and p.get("state") in {None, "active", "closed"}
        ]

        return ClientPortalOverviewResponse(
            business_id=biz.id,
            business_name=biz.name,
            business_slug=biz.slug,
            client=ClientPortalClientSummary(
                id=linked.id,
                name=linked.name,
                company_name=linked.company_name,
                status=linked.status,
            ),
            shared_interactions=shared_ints[:30],
            shared_commitments=shared_coms[:30],
            shared_documents=shared_docs[:30],
            shared_projects=shared_projs,
        )

    def submit_client_portal_feedback(
        self,
        ctx: WorkspaceContext,
        payload: ClientPortalFeedbackRequest,
    ) -> ClientPortalInteractionSummary:
        if ctx.role != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client portal access required")
        linked = next(
            (
                c
                for c in self.clients.values()
                if c.business_id == ctx.business_id
                and c.portal_user_id == ctx.user_id
                and c.deleted_at is None
                and c.status != "archived"
            ),
            None,
        )
        if not linked:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active portal client profile linked")
        now = datetime.now(timezone.utc)
        rec_id = uuid4()
        self.interactions.append(
            {
                "id": rec_id,
                "business_id": ctx.business_id,
                "client_id": linked.id,
                "created_by": ctx.user_id,
                "source_type": "portal",
                "channel": payload.category,
                "title": payload.title.strip(),
                "content": payload.content.strip(),
                "occurred_at": now,
                "is_shared_with_client": True,
            }
        )
        return ClientPortalInteractionSummary(
            id=rec_id,
            title=payload.title.strip(),
            channel=payload.category,
            content=payload.content.strip(),
            occurred_at=now,
        )

    def _project_leaf_stats(self, business_id: UUID, project_id: UUID) -> tuple[int, int, int, set[UUID]]:
        proj_tasks = [
            t for t in self.tasks.values()
            if t["business_id"] == business_id and t["project_id"] == project_id and t["state"] not in {"rejected", "cancelled"}
        ]
        parent_ids = {t["parent_id"] for t in proj_tasks if t.get("parent_id") is not None}
        leaf_tasks = [t for t in proj_tasks if t["id"] not in parent_ids]
        total = len(leaf_tasks)
        completed = sum(1 for t in leaf_tasks if t["state"] == "completed")
        pct = int((completed * 100) / total) if total > 0 else 0
        return total, completed, pct, parent_ids

    def _hydrate_project(self, p: dict[str, Any]) -> ProjectResponse:
        total, completed, pct, _ = self._project_leaf_stats(p["business_id"], p["id"])
        client = self.clients.get(p["client_id"])
        return ProjectResponse(
            id=p["id"],
            business_id=p["business_id"],
            client_id=p["client_id"],
            client_name=client.name if client else None,
            title=p["title"],
            description=p.get("description"),
            state=p["state"],
            proposed_by=p["proposed_by"],
            decided_by=p.get("decided_by"),
            decided_at=p.get("decided_at"),
            decision_reason=p.get("decision_reason"),
            due_at=p.get("due_at"),
            published_at=p.get("published_at"),
            published_summary=p.get("published_summary"),
            version=p["version"],
            leaf_tasks_total=total,
            leaf_tasks_completed=completed,
            progress_percent=pct,
        )

    def _hydrate_task(self, t: dict[str, Any], parent_ids: set[UUID]) -> TaskResponse:
        st = t["state"]
        review_outcome: DecisionOutcome | None = (
            "approved"
            if st in {"approved", "completed"}
            else ("changes_requested" if st == "changes_requested" else None)
        )
        return TaskResponse(
            id=t["id"],
            business_id=t["business_id"],
            project_id=t["project_id"],
            parent_id=t.get("parent_id"),
            milestone_id=t.get("milestone_id"),
            author=t["author"],
            assignee=t.get("assignee"),
            title=t["title"],
            description=t.get("description"),
            due_at=t.get("due_at"),
            state=st,
            version=t["version"],
            revision=t["revision"],
            review_outcome=review_outcome,
            completed_at=t.get("completed_at"),
            published_at=t.get("published_at"),
            is_leaf=(t["id"] not in parent_ids),
        )

    def _record_task_event(self, t: dict[str, Any], actor: UUID, action: str, trace_id: UUID) -> None:
        ev = self.record_audit_event(
            business_id=t["business_id"],
            actor=actor,
            actor_kind="user",
            action=action,
            object_kind="task",
            object_id=t["id"],
            trace_id=trace_id,
            result="allowed",
        )
        _, _, _, parent_ids = self._project_leaf_stats(t["business_id"], t["project_id"])
        self.task_events.append(
            {
                "business_id": t["business_id"],
                "project_id": t["project_id"],
                "task_id": t["id"],
                "event_id": ev.id,
                "occurred_at": ev.occurred_at,
                "version": t["version"],
                "state": t["state"],
                "revision": t["revision"],
                "due_at": t.get("due_at"),
                "assignee": t.get("assignee"),
                "is_leaf": t["id"] not in parent_ids,
            }
        )

    def _is_active_project_staff(self, business_id: UUID, project_id: UUID, user_id: UUID) -> bool:
        st = self.project_staff.get((project_id, user_id))
        return bool(st and st["business_id"] == business_id and st.get("ended_at") is None)

    def _require_project_access(self, ctx: WorkspaceContext, project_id: UUID) -> dict[str, Any]:
        p = self.projects.get(project_id)
        if not p or p["business_id"] != ctx.business_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        if ctx.is_founder or ctx.role == "owner":
            return p
        if ctx.access_kind == "admin":
            if any(c in ctx.capabilities for c in ("projects", "assign", "review", "publish", "reports")):
                return p
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin lacks project capability")
        if ctx.role == "employee":
            if self._is_active_project_staff(ctx.business_id, project_id, ctx.user_id) or p["proposed_by"] == ctx.user_id:
                return p
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee is not assigned to this project")
        # Client portal
        client = self.clients.get(p["client_id"])
        if not client or client.portal_user_id != ctx.user_id or p.get("published_at") is None or p["state"] not in {"active", "closed"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client access denied to project")
        return p

    def list_projects(self, ctx: WorkspaceContext) -> list[ProjectResponse]:
        biz_projs = [p for p in self.projects.values() if p["business_id"] == ctx.business_id]
        if ctx.is_founder or ctx.role == "owner":
            visible = biz_projs
        elif ctx.access_kind == "admin":
            if "projects" in ctx.capabilities or "review" in ctx.capabilities or "publish" in ctx.capabilities:
                visible = biz_projs
            else:
                visible = []
        elif ctx.role == "employee":
            visible = [
                p for p in biz_projs
                if self._is_active_project_staff(ctx.business_id, p["id"], ctx.user_id)
                or p["proposed_by"] == ctx.user_id
            ]
        else:
            linked_ids = {
                c.id for c in self.clients.values()
                if c.business_id == ctx.business_id and c.portal_user_id == ctx.user_id and c.deleted_at is None
            }
            visible = [
                p for p in biz_projs
                if p["client_id"] in linked_ids and p.get("published_at") is not None and p["state"] in {"active", "closed"}
            ]
        return [self._hydrate_project(p) for p in visible]

    def create_project(
        self, ctx: WorkspaceContext, payload: ProjectCreateRequest, trace_id: UUID
    ) -> ProjectResponse:
        client = self.clients.get(payload.client_id)
        if not client or client.business_id != ctx.business_id or client.deleted_at is not None or client.status == "archived":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target client not found")
        is_admin = ctx.is_founder or ctx.role == "owner" or (ctx.access_kind == "admin" and "projects" in ctx.capabilities)
        if ctx.access_kind == "employee" and (payload.client_id, ctx.user_id) not in self.assignments:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee must be assigned to the client before proposing a project")
        now = datetime.now(timezone.utc)
        pid = uuid4()
        if is_admin:
            proj_rec = {
                "id": pid,
                "business_id": ctx.business_id,
                "client_id": payload.client_id,
                "title": payload.title.strip(),
                "description": payload.description.strip() if payload.description else None,
                "state": "active",
                "proposed_by": ctx.user_id,
                "decided_by": ctx.user_id,
                "decided_at": now,
                "decision_reason": "Created by Company Admin",
                "due_at": payload.due_at,
                "published_at": now if payload.publish_to_client else None,
                "published_summary": None,
                "version": 1,
            }
            self.projects[pid] = proj_rec
            mem = self.members[(ctx.business_id, ctx.user_id)]
            self.project_staff[(pid, ctx.user_id)] = {
                "business_id": ctx.business_id,
                "project_id": pid,
                "user_id": ctx.user_id,
                "staff_role": mem["role"],
                "assigned_by": ctx.user_id,
                "assigned_at": now,
                "ended_at": None,
            }
        else:
            proj_rec = {
                "id": pid,
                "business_id": ctx.business_id,
                "client_id": payload.client_id,
                "title": payload.title.strip(),
                "description": payload.description.strip() if payload.description else None,
                "state": "proposed",
                "proposed_by": ctx.user_id,
                "decided_by": None,
                "decided_at": None,
                "decision_reason": None,
                "due_at": payload.due_at,
                "published_at": None,
                "published_summary": None,
                "version": 1,
            }
            self.projects[pid] = proj_rec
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
        return self._hydrate_project(proj_rec)

    def decide_project(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        decision: Literal["approve", "reject"],
        reason: str | None,
        trace_id: UUID,
    ) -> ProjectResponse:
        p = self.projects.get(project_id)
        if not p or p["business_id"] != ctx.business_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        if p["state"] != "proposed":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project proposal already decided")
        now = datetime.now(timezone.utc)
        if decision == "reject":
            clean = (reason or "").strip()
            if not clean:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection reason is required")
            p["state"] = "rejected"
            p["decided_by"] = ctx.user_id
            p["decided_at"] = now
            p["decision_reason"] = clean
            p["version"] += 1
        else:
            p["state"] = "active"
            p["decided_by"] = ctx.user_id
            p["decided_at"] = now
            p["decision_reason"] = (reason or "Approved").strip()
            p["version"] += 1
            prop_mem = self.members.get((ctx.business_id, p["proposed_by"]))
            if prop_mem and prop_mem["status"] == "active" and prop_mem["role"] in {"owner", "employee"}:
                self.project_staff[(project_id, p["proposed_by"])] = {
                    "business_id": ctx.business_id,
                    "project_id": project_id,
                    "user_id": p["proposed_by"],
                    "staff_role": prop_mem["role"],
                    "assigned_by": ctx.user_id,
                    "assigned_at": now,
                    "ended_at": None,
                }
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
        return self._hydrate_project(p)

    def update_project(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        payload: ProjectUpdateRequest,
        trace_id: UUID,
    ) -> ProjectResponse:
        p = self.projects.get(project_id)
        if not p or p["business_id"] != ctx.business_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        if payload.title is not None:
            p["title"] = payload.title.strip()
        if payload.description is not None:
            p["description"] = payload.description.strip()
        if payload.due_at is not None:
            p["due_at"] = payload.due_at
        if payload.state is not None:
            if p["state"] in {"proposed", "rejected"}:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Proposed or rejected projects require proposal decision")
            p["state"] = payload.state
            if payload.state == "archived":
                p["published_at"] = None
        if payload.published_summary is not None:
            p["published_summary"] = payload.published_summary.strip()
        if payload.is_published_to_client is not None:
            if payload.is_published_to_client:
                if p["state"] not in {"active", "closed"}:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only active or closed projects may be published to clients")
                p["published_at"] = p.get("published_at") or datetime.now(timezone.utc)
            else:
                p["published_at"] = None
        p["version"] += 1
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
        return self._hydrate_project(p)

    def get_project_detail(self, ctx: WorkspaceContext, project_id: UUID) -> ProjectDetailResponse:
        p = self._require_project_access(ctx, project_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        ms = [
            MilestoneResponse.model_validate(m)
            for m in self.milestones.values()
            if m["business_id"] == ctx.business_id and m["project_id"] == project_id
        ]
        all_tasks = [
            t for t in self.tasks.values()
            if t["business_id"] == ctx.business_id and t["project_id"] == project_id
        ]
        if ctx.role == "client":
            ms = [m for m in ms if m.published_at is not None]
            tasks = [
                self._hydrate_task(t, parent_ids)
                for t in all_tasks
                if t.get("published_at") is not None and t["state"] in {"approved", "completed"}
            ]
            staff: list[ProjectStaffResponse] = []
            subs: list[TaskSubmissionResponse] = []
            decs: list[TaskDecisionResponse] = []
        else:
            tasks = [self._hydrate_task(t, parent_ids) for t in all_tasks]
            staff = [
                ProjectStaffResponse(
                    business_id=s["business_id"],
                    project_id=s["project_id"],
                    user_id=s["user_id"],
                    full_name=self.users[s["user_id"]].full_name,
                    email=self.users[s["user_id"]].email,
                    staff_role=s["staff_role"],
                    assigned_at=s["assigned_at"],
                    ended_at=s.get("ended_at"),
                )
                for (_, uid), s in self.project_staff.items()
                if s["business_id"] == ctx.business_id and s["project_id"] == project_id and s.get("ended_at") is None
            ]
            subs = [
                TaskSubmissionResponse.model_validate(s)
                for s in self.task_submissions
                if s["business_id"] == ctx.business_id and s["project_id"] == project_id
            ]
            decs = [
                TaskDecisionResponse.model_validate(d)
                for d in self.task_decisions
                if d["business_id"] == ctx.business_id and d["project_id"] == project_id
            ]
        fbs = [
            ProjectFeedbackResponse.model_validate(f)
            for (pid, _), f in self.project_feedback.items()
            if pid == project_id and f["business_id"] == ctx.business_id
        ]
        return ProjectDetailResponse(
            project=self._hydrate_project(p),
            staff=staff,
            milestones=ms,
            tasks=tasks,
            submissions=subs,
            decisions=decs,
            feedback=fbs,
        )

    def assign_project_staff(
        self, ctx: WorkspaceContext, project_id: UUID, target_user_id: UUID, trace_id: UUID
    ) -> ProjectStaffResponse:
        p = self.projects.get(project_id)
        if not p or p["business_id"] != ctx.business_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        mem = self.members.get((ctx.business_id, target_user_id))
        if not mem or mem["status"] != "active" or mem["role"] not in {"owner", "employee"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target must be an active company staff member")
        now = datetime.now(timezone.utc)
        rec = {
            "business_id": ctx.business_id,
            "project_id": project_id,
            "user_id": target_user_id,
            "staff_role": mem["role"],
            "assigned_by": ctx.user_id,
            "assigned_at": now,
            "ended_at": None,
        }
        self.project_staff[(project_id, target_user_id)] = rec
        user = self.users[target_user_id]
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
            full_name=user.full_name,
            email=user.email,
            staff_role=mem["role"],
            assigned_at=now,
            ended_at=None,
        )

    def remove_project_staff(
        self, ctx: WorkspaceContext, project_id: UUID, target_user_id: UUID, trace_id: UUID
    ) -> bool:
        st = self.project_staff.get((project_id, target_user_id))
        if not st or st["business_id"] != ctx.business_id or st.get("ended_at") is not None:
            return False
        st["ended_at"] = datetime.now(timezone.utc)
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
        p = self.projects.get(project_id)
        if not p or p["business_id"] != ctx.business_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        if p["state"] not in {"active", "closed"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project must be active to add milestones")
        mid = uuid4()
        now = datetime.now(timezone.utc)
        rec = {
            "id": mid,
            "business_id": ctx.business_id,
            "project_id": project_id,
            "title": payload.title.strip(),
            "due_at": payload.due_at,
            "published_at": now if payload.publish_to_client else None,
            "achieved_at": None,
        }
        self.milestones[mid] = rec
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
        return MilestoneResponse.model_validate(rec)

    def create_task(
        self, ctx: WorkspaceContext, project_id: UUID, payload: TaskCreateRequest, trace_id: UUID
    ) -> TaskResponse:
        p = self._require_project_access(ctx, project_id)
        if p["state"] != "active":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tasks can only be added to active projects")
        if payload.parent_id is not None:
            parent = self.tasks.get(payload.parent_id)
            if not parent or parent["business_id"] != ctx.business_id or parent["project_id"] != project_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Parent task must belong to the same project")
        if payload.milestone_id is not None:
            ms = self.milestones.get(payload.milestone_id)
            if not ms or ms["business_id"] != ctx.business_id or ms["project_id"] != project_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Milestone must belong to the same project")

        is_admin = ctx.is_founder or ctx.role == "owner" or (ctx.access_kind == "admin" and "projects" in ctx.capabilities)
        if is_admin:
            assignee = payload.assignee
            if assignee is not None and not self._is_active_project_staff(ctx.business_id, project_id, assignee):
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task assignee must be enrolled on project staff")
            state = "assigned" if assignee else "pending"
        else:
            assignee = None
            state = "proposed"

        tid = uuid4()
        rec = {
            "id": tid,
            "business_id": ctx.business_id,
            "project_id": project_id,
            "parent_id": payload.parent_id,
            "milestone_id": payload.milestone_id,
            "author": ctx.user_id,
            "assignee": assignee,
            "title": payload.title.strip(),
            "description": payload.description.strip() if payload.description else None,
            "due_at": payload.due_at,
            "state": state,
            "version": 1,
            "revision": 0,
            "completed_at": None,
            "published_at": None,
        }
        self.tasks[tid] = rec
        self._record_task_event(rec, ctx.user_id, f"company.task.{state}", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(rec, parent_ids)

    def _get_task_or_404(self, business_id: UUID, project_id: UUID, task_id: UUID) -> dict[str, Any]:
        t = self.tasks.get(task_id)
        if not t or t["business_id"] != business_id or t["project_id"] != project_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found in project")
        return t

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
        t = self._get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] != "proposed":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task proposal is already decided")
        if decision == "reject":
            if not (reason or "").strip():
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection reason is required")
            t["state"] = "rejected"
        else:
            if assignee is not None:
                if not self._is_active_project_staff(ctx.business_id, project_id, assignee):
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task assignee must belong to project staff")
                t["assignee"] = assignee
                t["state"] = "assigned"
            else:
                t["state"] = "pending"
        t["version"] += 1
        self._record_task_event(t, ctx.user_id, f"company.task.proposal_{decision}d", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(t, parent_ids)

    def assign_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, assignee: UUID, trace_id: UUID
    ) -> TaskResponse:
        t = self._get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] not in {"pending", "assigned", "changes_requested"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task cannot be reassigned in current state")
        if not self._is_active_project_staff(ctx.business_id, project_id, assignee):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Assignee must be active project staff")
        t["assignee"] = assignee
        t["state"] = "assigned"
        t["version"] += 1
        self._record_task_event(t, ctx.user_id, "company.task.assigned", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(t, parent_ids)

    def start_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, trace_id: UUID
    ) -> TaskResponse:
        t = self._get_task_or_404(ctx.business_id, project_id, task_id)
        if t.get("assignee") != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned staff member may start this task")
        if t["state"] not in {"assigned", "changes_requested"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task must be assigned before starting")
        t["state"] = "in_progress"
        t["version"] += 1
        self._record_task_event(t, ctx.user_id, "company.task.started", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(t, parent_ids)

    def submit_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, work_summary: str, trace_id: UUID
    ) -> TaskResponse:
        t = self._get_task_or_404(ctx.business_id, project_id, task_id)
        if t.get("assignee") != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned staff member may submit this task")
        if t["state"] not in {"assigned", "in_progress", "changes_requested"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task is not in a submittable state")
        next_rev = t["revision"] + 1
        self.task_submissions.append(
            {
                "business_id": ctx.business_id,
                "project_id": project_id,
                "task_id": task_id,
                "revision": next_rev,
                "submitted_by": ctx.user_id,
                "submitted_at": datetime.now(timezone.utc),
                "work_summary": work_summary.strip(),
            }
        )
        t["revision"] = next_rev
        t["state"] = "submitted"
        t["version"] += 1
        self._record_task_event(t, ctx.user_id, "company.task.submitted", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(t, parent_ids)

    def review_task(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        task_id: UUID,
        outcome: DecisionOutcome,
        reason: str | None,
        trace_id: UUID,
    ) -> TaskResponse:
        t = self._get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] != "submitted":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only submitted tasks can be reviewed")
        sub = next(
            (
                s for s in self.task_submissions
                if s["business_id"] == ctx.business_id and s["project_id"] == project_id and s["task_id"] == task_id and s["revision"] == t["revision"]
            ),
            None,
        )
        if not sub:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Matching submission revision missing")
        if sub["submitted_by"] == ctx.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Submitter cannot review their own work")
        existing_dec = any(
            d["task_id"] == task_id and d["revision"] == t["revision"] for d in self.task_decisions
        )
        if existing_dec:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Revision has already been reviewed")
        clean_reason = (reason or "").strip() or None
        if outcome == "changes_requested" and not clean_reason:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Reason is required when requesting changes")
        self.task_decisions.append(
            {
                "business_id": ctx.business_id,
                "project_id": project_id,
                "task_id": task_id,
                "revision": t["revision"],
                "submitted_by": sub["submitted_by"],
                "reviewer": ctx.user_id,
                "reviewed_at": datetime.now(timezone.utc),
                "outcome": outcome,
                "reason": clean_reason,
            }
        )
        t["state"] = outcome
        t["version"] += 1
        self._record_task_event(t, ctx.user_id, f"company.task.{outcome}", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(t, parent_ids)

    def complete_task(
        self, ctx: WorkspaceContext, project_id: UUID, task_id: UUID, trace_id: UUID
    ) -> TaskResponse:
        t = self._get_task_or_404(ctx.business_id, project_id, task_id)
        if t["state"] != "approved":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Task requires mandatory admin approval before completion",
            )
        is_admin = ctx.is_founder or ctx.role == "owner" or (ctx.access_kind == "admin" and any(c in ctx.capabilities for c in ("projects", "review")))
        if not is_admin and t.get("assignee") != ctx.user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions to complete task")
        t["state"] = "completed"
        t["completed_at"] = datetime.now(timezone.utc)
        t["version"] += 1
        self._record_task_event(t, ctx.user_id, "company.task.completed", trace_id)
        _, _, _, parent_ids = self._project_leaf_stats(ctx.business_id, project_id)
        return self._hydrate_task(t, parent_ids)

    def submit_project_feedback(
        self, ctx: WorkspaceContext, project_id: UUID, rating: int, comment: str | None, trace_id: UUID
    ) -> ProjectFeedbackResponse:
        p = self._require_project_access(ctx, project_id)
        if ctx.role != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only portal clients can submit project ratings")
        rec = {
            "business_id": ctx.business_id,
            "project_id": project_id,
            "user_id": ctx.user_id,
            "client_id": p["client_id"],
            "rating": rating,
            "comment": comment.strip() if comment else None,
            "created_at": datetime.now(timezone.utc),
        }
        self.project_feedback[(project_id, ctx.user_id)] = rec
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
        return ProjectFeedbackResponse.model_validate(rec)

    def _emit_notifications(
        self,
        *,
        business_id: UUID,
        recipient_ids: list[UUID],
        event_id: int,
        ntype: str,
        title: str,
        message: str,
        topic: str = "in_app",
    ) -> None:
        now = datetime.now(timezone.utc)
        for uid in dict.fromkeys(recipient_ids):
            pref = self.notification_preferences.get(uid)
            if pref and not pref.get("in_app_enabled", True):
                continue
            nid = uuid4()
            self.notifications.append(
                {
                    "id": nid,
                    "business_id": business_id,
                    "user_id": uid,
                    "type": ntype,
                    "title": title,
                    "message": message,
                    "is_read": False,
                    "created_at": now,
                }
            )
            self.notification_sources.append(
                {
                    "business_id": business_id,
                    "recipient": uid,
                    "event_id": event_id,
                    "notification_id": nid,
                }
            )
            if not pref or pref.get("email_enabled", True):
                self.outbox.append(
                    {
                        "id": uuid4(),
                        "event_id": event_id,
                        "topic": topic,
                        "dedupe_key": uuid4(),
                        "state": "queued",
                        "attempts": 0,
                        "run_after": now,
                    }
                )

    def _require_channel_access(self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID) -> dict[str, Any]:
        self._require_project_access(ctx, project_id)
        ch = self.channels.get(channel_id)
        if not ch or ch["business_id"] != ctx.business_id or ch["project_id"] != project_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found in project")
        if ctx.role == "client" and ch["audience"] != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Client portal cannot access internal channels")
        return ch

    def list_project_channels(self, ctx: WorkspaceContext, project_id: UUID) -> list[ChannelResponse]:
        self._require_project_access(ctx, project_id)
        items: list[ChannelResponse] = []
        for ch in self.channels.values():
            if ch["business_id"] != ctx.business_id or ch["project_id"] != project_id:
                continue
            if ctx.role == "client" and ch["audience"] != "client":
                continue
            ch_msgs = [m for m in self.messages if m["channel_id"] == ch["id"]]
            last_seq = max((m["seq"] for m in ch_msgs), default=0)
            rp = self.read_positions.get((ch["id"], ctx.user_id))
            read_seq = rp["last_seq"] if rp else 0
            unread = sum(1 for m in ch_msgs if m["seq"] > read_seq and m["author"] != ctx.user_id)
            items.append(
                ChannelResponse(
                    id=ch["id"],
                    business_id=ch["business_id"],
                    project_id=ch["project_id"],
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
        self._require_project_access(ctx, project_id)
        if ctx.role == "client" and payload.audience != "client":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Clients can only create client-facing channels")
        cid = uuid4()
        rec = {
            "id": cid,
            "business_id": ctx.business_id,
            "project_id": project_id,
            "audience": payload.audience,
            "subject": payload.subject.strip(),
        }
        self.channels[cid] = rec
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
        return ChannelResponse(**rec, unread_count=0, last_seq=0)

    def _hydrate_message(self, m: dict[str, Any]) -> MessageResponse:
        user = self.users.get(m["author"])
        atts = [
            AttachmentResponse(
                id=a["id"],
                business_id=a["business_id"],
                project_id=a["project_id"],
                channel_id=a["channel_id"],
                seq=a["seq"],
                file_name=a["file_name"],
                bytes=a["bytes"],
                media_type=a["media_type"],
                sha256=a["sha256"],
                state=a["state"],
            )
            for a in self.attachments.values()
            if a["channel_id"] == m["channel_id"] and a["seq"] == m["seq"] and a["state"] != "removed"
        ]
        return MessageResponse(
            business_id=m["business_id"],
            project_id=m["project_id"],
            channel_id=m["channel_id"],
            audience=m["audience"],
            seq=m["seq"],
            author=m["author"],
            author_name=user.full_name if user else None,
            body=m["body"],
            sent_at=m["sent_at"],
            request_key=m["request_key"],
            attachments=atts,
        )

    def list_channel_messages(
        self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID, query_text: str | None = None
    ) -> list[MessageResponse]:
        self._require_channel_access(ctx, project_id, channel_id)
        q = (query_text or "").strip().lower()
        rows = [
            m for m in self.messages
            if m["business_id"] == ctx.business_id and m["project_id"] == project_id and m["channel_id"] == channel_id
        ]
        if q:
            rows = [m for m in rows if q in m["body"].lower()]
        rows.sort(key=lambda m: m["seq"])
        return [self._hydrate_message(m) for m in rows]

    def send_channel_message(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        payload: MessageCreateRequest,
        trace_id: UUID,
    ) -> MessageResponse:
        ch = self._require_channel_access(ctx, project_id, channel_id)
        for existing in self.messages:
            if (
                existing["business_id"] == ctx.business_id
                and existing["author"] == ctx.user_id
                and existing["request_key"] == payload.request_key
            ):
                if existing["channel_id"] != channel_id:
                    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Request key already used on another channel")
                return self._hydrate_message(existing)

        self._msg_seq += 1
        now = datetime.now(timezone.utc)
        rec = {
            "business_id": ctx.business_id,
            "project_id": project_id,
            "channel_id": channel_id,
            "audience": ch["audience"],
            "seq": self._msg_seq,
            "author": ctx.user_id,
            "body": payload.body.strip(),
            "sent_at": now,
            "request_key": payload.request_key,
        }
        self.messages.append(rec)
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
        recipients = [
            s["user_id"]
            for s in self.project_staff.values()
            if s["project_id"] == project_id and s.get("ended_at") is None and s["user_id"] != ctx.user_id
        ]
        if ch["audience"] == "client":
            proj = self.projects[project_id]
            cl = self.clients.get(proj["client_id"])
            if cl and cl.portal_user_id and cl.portal_user_id != ctx.user_id:
                recipients.append(cl.portal_user_id)
        self._emit_notifications(
            business_id=ctx.business_id,
            recipient_ids=recipients,
            event_id=ev.id,
            ntype="message",
            title=f"New message in {ch['subject']}",
            message=rec["body"][:160],
        )
        return self._hydrate_message(rec)

    def update_read_position(
        self, ctx: WorkspaceContext, project_id: UUID, channel_id: UUID, last_seq: int
    ) -> ReadPositionResponse:
        self._require_channel_access(ctx, project_id, channel_id)
        msg_exists = any(m["channel_id"] == channel_id and m["seq"] == last_seq for m in self.messages)
        if not msg_exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target message sequence not found")
        now = datetime.now(timezone.utc)
        rec = {
            "business_id": ctx.business_id,
            "project_id": project_id,
            "channel_id": channel_id,
            "user_id": ctx.user_id,
            "last_seq": last_seq,
            "read_at": now,
        }
        self.read_positions[(channel_id, ctx.user_id)] = rec
        return ReadPositionResponse(**rec)

    def create_change_request(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        payload: ChangeRequestCreateRequest,
        trace_id: UUID,
    ) -> ChangeRequestResponse:
        ch = self._require_channel_access(ctx, project_id, channel_id)
        if ch["audience"] != "client":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Change requests can only be created on client channels")
        msg = self.send_channel_message(
            ctx,
            project_id,
            channel_id,
            MessageCreateRequest(body=payload.body, request_key=payload.request_key),
            trace_id,
        )
        rec = {
            "business_id": ctx.business_id,
            "project_id": project_id,
            "channel_id": channel_id,
            "seq": msg.seq,
            "audience": "client",
            "kind": payload.kind,
            "state": "received",
            "resulting_task": None,
            "version": 1,
            "body": msg.body,
        }
        self.change_requests[(channel_id, msg.seq)] = rec
        return ChangeRequestResponse(**rec)

    def update_change_request(
        self,
        ctx: WorkspaceContext,
        project_id: UUID,
        channel_id: UUID,
        seq: int,
        payload: ChangeRequestUpdateRequest,
        trace_id: UUID,
    ) -> ChangeRequestResponse:
        rec = self.change_requests.get((channel_id, seq))
        if not rec or rec["business_id"] != ctx.business_id or rec["project_id"] != project_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found")
        if payload.resulting_task is not None:
            self._get_task_or_404(ctx.business_id, project_id, payload.resulting_task)
            rec["resulting_task"] = payload.resulting_task
        rec["state"] = payload.state
        rec["version"] += 1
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
        return ChangeRequestResponse(**rec)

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
        self._require_channel_access(ctx, project_id, channel_id)
        msg_exists = any(m["channel_id"] == channel_id and m["seq"] == seq for m in self.messages)
        if not msg_exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message sequence not found in channel")
        att_id = uuid4()
        object_key = f"{ctx.business_id}/{project_id}/{channel_id}/{att_id}"
        digest = sha256(content).hexdigest()
        self.storage_objects[object_key] = bytes(content)
        rec = {
            "id": att_id,
            "business_id": ctx.business_id,
            "project_id": project_id,
            "channel_id": channel_id,
            "seq": seq,
            "object_key": object_key,
            "sha256": digest,
            "file_name": file_name,
            "bytes": len(content),
            "media_type": media_type,
            "state": "clean",
        }
        self.attachments[att_id] = rec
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
        return AttachmentResponse(**rec)

    def download_channel_attachment(
        self, ctx: WorkspaceContext, project_id: UUID, attachment_id: UUID
    ) -> tuple[AttachmentResponse, bytes]:
        att = self.attachments.get(attachment_id)
        if not att or att["business_id"] != ctx.business_id or att["project_id"] != project_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
        self._require_channel_access(ctx, project_id, att["channel_id"])
        if att["state"] != "clean":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Attachment is blocked or not clean")
        raw = self.storage_objects.get(att["object_key"])
        if raw is None or len(raw) != att["bytes"] or sha256(raw).hexdigest() != att["sha256"]:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Attachment integrity check failed")
        return AttachmentResponse(**att), raw

    def list_notifications(self, ctx: WorkspaceContext) -> NotificationListResponse:
        scoped = [
            NotificationResponse(**n)
            for n in self.notifications
            if n["business_id"] == ctx.business_id and n["user_id"] == ctx.user_id
        ]
        scoped.sort(key=lambda n: n.created_at, reverse=True)
        unread = sum(1 for n in scoped if not n.is_read)
        return NotificationListResponse(unread_count=unread, items=scoped[:50])

    def mark_notification_read(self, ctx: WorkspaceContext, notification_id: UUID) -> NotificationResponse:
        for n in self.notifications:
            if n["id"] == notification_id and n["business_id"] == ctx.business_id and n["user_id"] == ctx.user_id:
                n["is_read"] = True
                return NotificationResponse(**n)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")

    def mark_all_notifications_read(self, ctx: WorkspaceContext) -> int:
        cnt = 0
        for n in self.notifications:
            if n["business_id"] == ctx.business_id and n["user_id"] == ctx.user_id and not n["is_read"]:
                n["is_read"] = True
                cnt += 1
        return cnt

    def get_notification_preferences(self, ctx: WorkspaceContext) -> NotificationPreferencesResponse:
        rec = self.notification_preferences.get(ctx.user_id)
        if not rec:
            return NotificationPreferencesResponse(
                user_id=ctx.user_id,
                email_enabled=True,
                in_app_enabled=True,
                digest_mode="immediate",
                updated_at=datetime.now(timezone.utc),
            )
        return NotificationPreferencesResponse(**rec)

    def update_notification_preferences(
        self, ctx: WorkspaceContext, payload: NotificationPreferencesRequest
    ) -> NotificationPreferencesResponse:
        rec = {
            "user_id": ctx.user_id,
            "email_enabled": payload.email_enabled,
            "in_app_enabled": payload.in_app_enabled,
            "digest_mode": payload.digest_mode,
            "updated_at": datetime.now(timezone.utc),
        }
        self.notification_preferences[ctx.user_id] = rec
        return NotificationPreferencesResponse(**rec)

    def get_company_report(self, ctx: WorkspaceContext) -> CompanyReportResponse:
        now = datetime.now(timezone.utc)
        biz_projs = [p for p in self.projects.values() if p["business_id"] == ctx.business_id]
        biz_tasks = [t for t in self.tasks.values() if t["business_id"] == ctx.business_id]
        biz_decs = [d for d in self.task_decisions if d["business_id"] == ctx.business_id]
        biz_fbs = [f for f in self.project_feedback.values() if f["business_id"] == ctx.business_id]
        overall = compute_task_and_review_rates(biz_tasks, biz_decs, now)
        sat_avg = (
            round(sum(f["rating"] for f in biz_fbs) / len(biz_fbs), 2) if biz_fbs else None
        )
        staff_metrics: list[StaffPerformanceMetric] = []
        for (bid, uid), m in self.members.items():
            if bid != ctx.business_id or m["role"] == "client":
                continue
            _, _, job, _, _ = self._resolve_member_access(bid, uid)
            u_tasks = [t for t in biz_tasks if t.get("assignee") == uid]
            u_task_ids = {t["id"] for t in u_tasks}
            u_decs = [d for d in biz_decs if d["submitted_by"] == uid or d["task_id"] in u_task_ids]
            calc = compute_task_and_review_rates(u_tasks, u_decs, now)
            staff_metrics.append(
                StaffPerformanceMetric(
                    user_id=uid,
                    full_name=self.users[uid].full_name,
                    job=job,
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
            projects_total=len(biz_projs),
            projects_active=sum(1 for p in biz_projs if p["state"] == "active"),
            projects_published=sum(1 for p in biz_projs if p.get("published_at") is not None),
            tasks_total=overall["tasks_total"],
            tasks_completed=overall["tasks_completed"],
            tasks_overdue=overall["tasks_overdue"],
            tasks_undated_open=overall["tasks_undated_open"],
            on_time_rate=overall["on_time_rate"],
            first_pass_approval_rate=overall["first_pass_approval_rate"],
            review_rejection_rate=overall["review_rejection_rate"],
            client_satisfaction_avg=sat_avg,
            client_feedback_count=len(biz_fbs),
            staff_metrics=staff_metrics,
        )

    def get_employee_self_report(self, ctx: WorkspaceContext) -> EmployeeSelfReportResponse:
        now = datetime.now(timezone.utc)
        u_tasks = [
            t for t in self.tasks.values()
            if t["business_id"] == ctx.business_id and t.get("assignee") == ctx.user_id
        ]
        u_task_ids = {t["id"] for t in u_tasks}
        u_decs = [
            d for d in self.task_decisions
            if d["business_id"] == ctx.business_id
            and (d["submitted_by"] == ctx.user_id or d["task_id"] in u_task_ids)
        ]
        calc = compute_task_and_review_rates(u_tasks, u_decs, now)
        proj_cnt = sum(
            1 for s in self.project_staff.values()
            if s["business_id"] == ctx.business_id and s["user_id"] == ctx.user_id and s.get("ended_at") is None
        )
        return EmployeeSelfReportResponse(
            user_id=ctx.user_id,
            business_id=ctx.business_id,
            generated_at=now,
            assigned_projects_count=proj_cnt,
            open_tasks=calc["open_tasks"],
            overdue_tasks=calc["tasks_overdue"],
            undated_open_tasks=calc["tasks_undated_open"],
            completed_tasks=calc["tasks_completed"],
            on_time_rate=calc["on_time_rate"],
            first_pass_approval_rate=calc["first_pass_approval_rate"],
        )

    def get_client_published_report(self, ctx: WorkspaceContext) -> ClientPublishedReportResponse:
        now = datetime.now(timezone.utc)
        linked = next(
            (
                c for c in self.clients.values()
                if c.business_id == ctx.business_id and c.portal_user_id == ctx.user_id and c.deleted_at is None
            ),
            None,
        )
        if not linked:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active portal client profile linked")
        pub_projs = [
            p for p in self.projects.values()
            if p["business_id"] == ctx.business_id
            and p["client_id"] == linked.id
            and p.get("published_at") is not None
            and p["state"] in {"active", "closed"}
        ]
        pub_pids = {p["id"] for p in pub_projs}
        pub_ms = [
            m for m in self.milestones.values()
            if m["business_id"] == ctx.business_id and m["project_id"] in pub_pids and m.get("published_at") is not None
        ]
        fb_cnt = sum(
            1 for f in self.project_feedback.values()
            if f["business_id"] == ctx.business_id and f["user_id"] == ctx.user_id
        )
        return ClientPublishedReportResponse(
            business_id=ctx.business_id,
            client_id=linked.id,
            generated_at=now,
            published_projects=[
                {
                    "id": str(p["id"]),
                    "title": p["title"],
                    "state": p["state"],
                    "progress_percent": self._project_leaf_stats(ctx.business_id, p["id"])[2],
                }
                for p in pub_projs
            ],
            published_milestones_total=len(pub_ms),
            published_milestones_achieved=sum(1 for m in pub_ms if m.get("achieved_at") is not None),
            submitted_ratings_count=fb_cnt,
        )


class FakeHindsightGateway(HindsightGateway):
    """In-memory Hindsight test double returning real hindsight-client Pydantic models."""

    def __init__(self) -> None:
        self.banks: dict[str, dict[str, Any]] = {}
        self.memories_by_bank: dict[str, list[dict[str, Any]]] = {}
        self.last_recall_calls: list[dict[str, Any]] = []
        self.last_reflect_calls: list[dict[str, Any]] = []
        self.should_fail: bool = False

    async def ensure_bank(
        self,
        bank_id: str,
        business_name: str,
        industry: str | None = None,
    ) -> dict[str, Any]:
        if self.should_fail:
            raise RuntimeError("Simulated Hindsight outage")
        self.banks[bank_id] = {"bank_id": bank_id, "name": business_name, "industry": industry}
        self.memories_by_bank.setdefault(bank_id, [])
        return self.banks[bank_id]

    async def check_bank(self, bank_id: str) -> dict[str, Any] | None:
        if self.should_fail:
            return None
        return self.banks.get(bank_id)

    async def retain(
        self,
        bank_id: str,
        content: str,
        tags: list[str],
        metadata: dict[str, str],
        timestamp: datetime | None = None,
        context: str | None = None,
        document_id: str | None = None,
    ) -> RetainResponse:
        if self.should_fail:
            raise RuntimeError("Simulated Hindsight retain error")
        self.memories_by_bank.setdefault(bank_id, [])
        mem_id = f"mem_{uuid4().hex[:12]}"
        op_id = f"op_{uuid4().hex[:10]}"
        ts = timestamp or datetime.now(timezone.utc)
        self.memories_by_bank[bank_id].append(
            {
                "id": mem_id,
                "text": content,
                "context": context,
                "occurred_start": ts,
                "mentioned_at": ts,
                "document_id": document_id,
                "tags": list(tags),
                "metadata": dict(metadata),
            }
        )
        return RetainResponse(
            success=True,
            bank_id=bank_id,
            items_count=1,
            var_async=False,
            operation_id=op_id,
        )

    def _filter_by_strict_tags(self, bank_id: str, tags: list[str]) -> list[dict[str, Any]]:
        required = set(tags)
        entries = self.memories_by_bank.get(bank_id, [])
        return [m for m in entries if required.issubset(set(m["tags"]))]

    async def recall(
        self,
        bank_id: str,
        query: str,
        tags: list[str],
        budget: str = "mid",
        max_tokens: int = 4096,
        include_source_facts: bool = True,
    ) -> RecallResponse:
        if self.should_fail:
            raise RuntimeError("Simulated Hindsight recall error")
        self.last_recall_calls.append(
            {"bank_id": bank_id, "query": query, "tags": list(tags), "budget": budget}
        )
        matched = self._filter_by_strict_tags(bank_id, tags)
        query_terms = [t.lower().strip("?.,!") for t in query.split() if len(t) > 2]
        scored: list[tuple[int, dict[str, Any]]] = []
        for m in matched:
            text_lower = m["text"].lower()
            hits = sum(1 for term in query_terms if term in text_lower)
            scored.append((hits, m))
        scored.sort(key=lambda pair: (pair[0], pair[1]["occurred_start"]), reverse=True)
        selected = [m for hits, m in scored if hits > 0] or [m for _, m in scored]

        results = [
            RecallResult(
                id=m["id"],
                text=m["text"],
                type="world",
                context=m["context"],
                occurred_start=m["occurred_start"].isoformat(),
                mentioned_at=m["mentioned_at"].isoformat(),
                document_id=m["document_id"],
                tags=m["tags"],
                metadata=m["metadata"],
            )
            for m in selected
        ]
        return RecallResponse(results=results)

    async def reflect(
        self,
        bank_id: str,
        query: str,
        tags: list[str],
        budget: str = "mid",
        max_tokens: int | None = 2048,
        context: str | None = None,
    ) -> ReflectResponse:
        if self.should_fail:
            raise RuntimeError("Simulated Hindsight reflect error")
        self.last_reflect_calls.append(
            {"bank_id": bank_id, "query": query, "tags": list(tags), "budget": budget}
        )
        matched = sorted(
            self._filter_by_strict_tags(bank_id, tags),
            key=lambda m: m["occurred_start"],
        )
        if not matched:
            return ReflectResponse(
                text="No relevant memories found for this client.",
                based_on=ReflectBasedOn(memories=[], mental_models=[], directives=[]),
            )

        facts = [
            ReflectFact(
                id=m["id"],
                text=m["text"],
                type="world",
                context=m["context"],
                occurred_start=m["occurred_start"].isoformat(),
                mentioned_at=m["mentioned_at"].isoformat(),
                document_id=m["document_id"],
                tags=m["tags"],
                metadata=m["metadata"],
            )
            for m in matched
        ]
        summary_lines = [
            f"[{m['occurred_start'].date().isoformat()}] {m['text']}" for m in matched
        ]
        answer = (
            f"Based on {len(matched)} chronological client memories: "
            + " -> ".join(summary_lines)
        )
        return ReflectResponse(
            text=answer,
            based_on=ReflectBasedOn(memories=facts, mental_models=[], directives=[]),
        )

    async def list_memories(
        self,
        bank_id: str,
        tags: list[str],
        limit: int = 50,
        offset: int = 0,
    ) -> ListMemoryUnitsResponse:
        matched = sorted(
            self._filter_by_strict_tags(bank_id, tags),
            key=lambda m: m["occurred_start"],
            reverse=True,
        )
        sliced = matched[offset : offset + limit]
        items = [
            MemoryUnitListItem(
                id=m["id"],
                text=m["text"],
                context=m["context"],
                var_date=m["occurred_start"].isoformat(),
                fact_type="world",
                document_id=m["document_id"],
                mentioned_at=m["mentioned_at"].isoformat(),
                occurred_start=m["occurred_start"].isoformat(),
                tags=m["tags"],
                metadata=m["metadata"],
            )
            for m in sliced
        ]
        return ListMemoryUnitsResponse(
            items=items,
            total=len(matched),
            limit=limit,
            offset=offset,
        )


def ensure_test_ceo_token(
    auth: InMemoryAuthGateway, repo: InMemoryWorkspaceRepository
) -> tuple[UUID, str]:
    """Ensure a singleton test CEO exists in repo without leaking into tenant memberships."""
    if repo.platform_principal:
        ceo_id = repo.platform_principal["user_id"]
        ceo_user = repo.users[ceo_id]
        return ceo_id, mint_test_jwt(ceo_id, ceo_user.email, ceo_user.full_name)
    ceo_id = auth.seed_user("platform-ceo@example.com", "CeoStrongPass123!", "Platform CEO")
    repo.upsert_user(ceo_id, "platform-ceo@example.com", "Platform CEO")
    repo.bind_platform_ceo(ceo_id, bound_by="test_fixture")
    return ceo_id, mint_test_jwt(ceo_id, "platform-ceo@example.com", "Platform CEO")


def register_and_approve_workspace(
    http: Any,
    auth: InMemoryAuthGateway,
    repo: InMemoryWorkspaceRepository,
    *,
    email: str,
    password: str,
    full_name: str,
    business_name: str,
    industry: str | None = None,
) -> dict[str, Any]:
    """Execute full Phase 3 company signup -> CEO approval -> founder activation flow for fixtures."""
    reg = http.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "business_name": business_name,
            "industry": industry,
        },
    )
    assert reg.status_code == 201, reg.text
    reg_data = reg.json()
    assert reg_data["workspace"] is None

    _, ceo_tok = ensure_test_ceo_token(auth, repo)
    dec = http.post(
        f"/api/v1/platform/applications/{reg_data['application_id']}/decision",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"decision": "approve", "reason": "Test fixture approval"},
    )
    assert dec.status_code == 200, dec.text
    act_token = dec.json()["activation_token"]

    act = http.post(
        "/api/v1/activations/accept",
        headers={"Authorization": f"Bearer {reg_data['access_token']}"},
        json={"token": act_token},
    )
    assert act.status_code == 200, act.text
    membership = act.json()
    reg_data["workspace"] = membership
    reg_data["memberships"] = [membership]
    return reg_data


def submit_and_approve_company(
    http: Any,
    auth: InMemoryAuthGateway,
    repo: InMemoryWorkspaceRepository,
    *,
    applicant_token: str,
    business_name: str,
    industry: str | None = None,
) -> dict[str, Any]:
    """Submit and approve an additional company for an existing signed-in user."""
    sub = http.post(
        "/api/v1/applications/companies",
        headers={"Authorization": f"Bearer {applicant_token}"},
        json={"company_name": business_name, "industry": industry},
    )
    assert sub.status_code == 201, sub.text
    _, ceo_tok = ensure_test_ceo_token(auth, repo)
    dec = http.post(
        f"/api/v1/platform/applications/{sub.json()['id']}/decision",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"decision": "approve", "reason": "Approved"},
    )
    assert dec.status_code == 200, dec.text
    act = http.post(
        "/api/v1/activations/accept",
        headers={"Authorization": f"Bearer {applicant_token}"},
        json={"token": dec.json()["activation_token"]},
    )
    assert act.status_code == 200, act.text
    membership = act.json()
    return {"id": membership["business_id"], **membership}
