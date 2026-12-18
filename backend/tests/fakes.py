from datetime import datetime, timedelta, timezone
from typing import Any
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
from app.services.hindsight_service import HindsightGateway

TEST_JWT_SECRET = "test-super-secret-supabase-jwt-key-32-chars-minimum"


def mint_test_jwt(
    user_id: UUID,
    email: str,
    full_name: str = "Test User",
    secret: str = TEST_JWT_SECRET,
    audience: str = "authenticated",
    expires_delta: timedelta = timedelta(hours=1),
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
        result: list[WorkspaceMembership] = []
        for (biz_id, uid), row in self.members.items():
            if uid == user_id and row["status"] == "active":
                biz = self.businesses[biz_id]
                result.append(
                    WorkspaceMembership(
                        business_id=biz.id,
                        business_name=biz.name,
                        business_slug=biz.slug,
                        hindsight_bank_id=biz.hindsight_bank_id,
                        bank_status=biz.bank_status,
                        role=row["role"],
                        status=row["status"],
                    )
                )
        return result

    def get_business(self, business_id: UUID) -> BusinessResponse | None:
        return self.businesses.get(business_id)

    def list_business_members(self, business_id: UUID) -> list[BusinessMemberResponse]:
        items: list[BusinessMemberResponse] = []
        for (bid, uid), row in self.members.items():
            if bid != business_id:
                continue
            user = self.users[uid]
            items.append(
                BusinessMemberResponse(
                    id=row["id"],
                    business_id=bid,
                    user_id=uid,
                    email=user.email,
                    full_name=user.full_name,
                    role=row["role"],
                    status=row["status"],
                    created_at=row["created_at"],
                )
            )
        return items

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
            target = self.clients.get(client_id)
            if not target or target.business_id != business_id or target.deleted_at is not None or target.status == "archived":
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target client not found in this business",
                )

        inv_id = uuid4()
        expires_at = datetime.now(timezone.utc) + timedelta(days=7)
        record = {
            "id": inv_id,
            "business_id": business_id,
            "email": email.lower(),
            "role": role,
            "client_id": client_id,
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

        inv["status"] = "accepted"
        biz = self.businesses[business_id]
        return WorkspaceMembership(
            business_id=biz.id,
            business_name=biz.name,
            business_slug=biz.slug,
            hindsight_bank_id=biz.hindsight_bank_id,
            role=inv["role"],
            status="active",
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

    def list_clients_for_context(self, ctx: WorkspaceContext) -> list[ClientResponse]:
        biz_clients = [
            c for c in self.clients.values()
            if c.business_id == ctx.business_id and c.deleted_at is None and c.status != "archived"
        ]
        if ctx.role == "owner":
            return biz_clients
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
        if ctx.role == "owner":
            return client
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
        if ctx.role == "employee":
            assigned_ids = {
                cid for (cid, uid), a in self.assignments.items()
                if uid == ctx.user_id and a.business_id == ctx.business_id
            }
            scoped_clients = [c for c in biz_clients if c.id in assigned_ids]
            audits = [a for a in self.memory_audits if a.business_id == ctx.business_id and a.client_id in assigned_ids]
        else:
            scoped_clients = biz_clients
            audits = [a for a in self.memory_audits if a.business_id == ctx.business_id]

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
