from typing import Literal
import httpx
from app.core.config import Settings, get_settings
from app.services.invitation_mail import create_invited_account, pending_email_invite, send_invitation
from uuid import UUID, uuid4

from postgrest.exceptions import APIError
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import (
    get_current_user,
    get_verified_active_user,
    get_optional_hindsight_gateway,
    get_workspace_context,
    get_workspace_repo,
    require_capability,
)
from app.core.security import TokenUser, recent_mfa, generate_invite_token, hash_token
from app.database.repository import WorkspaceRepository
from app.services.hindsight_service import HindsightGateway, provision_bank_for_new_business
from app.schemas.auth import WorkspaceContext, WorkspaceMembership
from app.schemas.business import (
    AcceptInvitationRequest,
    AdminGrantUpdateRequest,
    AssignmentCreateRequest,
    AssignmentResponse,
    BusinessMemberResponse,
    BusinessResponse,
    ConnectionDecisionRequest,
    ConnectionRequestResponse,
    CreateBusinessRequest,
    EmployeeProfileResponse,
    InvitationCreateRequest,
    InvitationResponse,
    InvitedAccountRequest,
    MemberHoldUpdateRequest,
    MemberSpecialtyUpdateRequest,
)

router = APIRouter(prefix="/businesses", tags=["Businesses & Team"])


@router.post(
    "",
    response_model=BusinessResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Direct workspace creation disabled (requires CEO approval)",
)
async def create_business(
    payload: CreateBusinessRequest,
    current_user: TokenUser = Depends(get_current_user),
) -> BusinessResponse:
    """Reject direct workspace creation; all new companies require CEO approval."""
    _ = payload, current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Direct workspace creation is disabled; submit a company application for CEO approval via /api/v1/applications/companies",
    )


@router.post("/current/retry-bank", response_model=BusinessResponse)
async def retry_bank(
    ctx: WorkspaceContext = Depends(require_capability("settings")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    gateway: HindsightGateway | None = Depends(get_optional_hindsight_gateway),
) -> BusinessResponse:
    """Reconcile the existing workspace without creating another business."""
    business = repo.get_business(ctx.business_id)
    if business is None:
        raise HTTPException(404, "Workspace unavailable")
    if business.bank_status != "ready":
        if gateway is None:
            raise HTTPException(503, "Memory provider unavailable")
        business.bank_status = await provision_bank_for_new_business(
            repo, gateway, business.id, business.hindsight_bank_id, business.name,
            ctx.user_id, business.industry,
        )
    return business


@router.get("/current", response_model=BusinessResponse, summary="Get active business workspace")
async def get_current_business(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> BusinessResponse:
    """Return details for the authenticated user's active business workspace."""
    business = repo.get_business(ctx.business_id)
    if not business:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business


@router.get(
    "/current/members",
    response_model=list[BusinessMemberResponse],
    summary="List members of the active business (company admin with team capability)",
)
async def list_members(
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[BusinessMemberResponse]:
    """List active and suspended members in the business."""
    return repo.list_business_members(ctx.business_id)


@router.get(
    "/current/invitations",
    response_model=list[InvitationResponse],
    summary="List workspace invitations (company admin with team capability)",
)
async def list_invitations(
    status_filter: Literal["pending", "accepted", "revoked", "expired"] | None = Query(
        default=None, alias="status"
    ),
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[InvitationResponse]:
    """List invitations scoped to the business without exposing token hashes."""
    return repo.list_invitations(business_id=ctx.business_id, status_filter=status_filter)


@router.post(
    "/current/invitations/{invitation_id}/revoke",
    response_model=InvitationResponse,
    summary="Revoke a pending workspace invitation (company admin with team capability)",
)
async def revoke_invitation(
    invitation_id: UUID,
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> InvitationResponse:
    """Conditionally transition a pending invitation in this business to revoked."""
    return repo.revoke_invitation(business_id=ctx.business_id, invitation_id=invitation_id)


def _require_founder(ctx: WorkspaceContext, actor: TokenUser) -> None:
    if not recent_mfa(actor):
        raise HTTPException(403, "Verify your authenticator on the Team page before changing administrator access")
    if not ctx.is_founder or ctx.role != "owner":
        raise HTTPException(403, "Only the workspace founder can change admin grants")


def _check_member_target(ctx: WorkspaceContext, repo: WorkspaceRepository, user_id: UUID) -> None:
    if user_id == ctx.user_id:
        raise HTTPException(403, "Cannot change your own membership")
    target = next((m for m in repo.list_business_members(ctx.business_id) if m.user_id == user_id), None)
    if target is None:
        raise HTTPException(404, "Member not found")
    if target.is_founder or (target.access_kind == "admin" and not ctx.is_founder):
        raise HTTPException(403, "Cannot change administrator access")


@router.post(
    "/current/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite an employee, delegated admin, or portal client",
)
async def invite_member(
    payload: InvitationCreateRequest,
    actor: TokenUser = Depends(get_current_user),
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> InvitationResponse:
    """Create a hashed workspace invitation for an employee, delegated admin, or client."""
    if payload.grant_admin:
        _require_founder(ctx, actor)
    raw_token, token_digest = generate_invite_token()
    invitation = repo.create_invitation(
        business_id=ctx.business_id,
        email=str(payload.email),
        role=payload.role,
        invited_by=ctx.user_id,
        token_hash=token_digest,
        client_id=payload.client_id,
        grant_admin=payload.grant_admin,
        capabilities=payload.capabilities,
        specialty=payload.specialty,
    )
    return invitation.model_copy(update={"invite_token": raw_token})


@router.post("/current/invitations/email", response_model=InvitationResponse, status_code=201)
def email_invitation(
    payload: InvitationCreateRequest,
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
    actor: TokenUser = Depends(get_current_user),
):
    if payload.grant_admin:
        _require_founder(ctx, actor)
    if not settings.BREVO_API_KEY or not settings.INVITE_SENDER:
        raise HTTPException(503, "Invitation email is not configured yet.")
    if settings.APP_ENV == "staging" and str(payload.email).lower() not in {
        entry.strip().lower() for entry in settings.QA_EMAIL_ALLOWLIST.split(",") if entry.strip()
    }:
        raise HTTPException(403, "Recipient outside the staging email allowlist.")
    repo.check_invitation_limits(ctx.business_id, str(payload.email))
    token = "mail." + generate_invite_token()[0]
    invitation = repo.create_invitation(
        business_id=ctx.business_id,
        email=str(payload.email),
        role=payload.role,
        invited_by=ctx.user_id,
        token_hash=hash_token(token),
        client_id=payload.client_id,
        grant_admin=payload.grant_admin,
        capabilities=payload.capabilities,
        specialty=payload.specialty,
    )
    try:
        invited_label = "admin" if payload.grant_admin else invitation.role
        send_invitation(settings, invitation.email, ctx.business_name, invited_label, token)
    except httpx.HTTPError:
        repo.revoke_invitation(business_id=ctx.business_id, invitation_id=invitation.id)
        raise HTTPException(502, "Email could not be queued. Invitation revoked. Please retry.") from None
    return invitation.model_copy(update={"invite_token": None})


@router.post("/invitations/preview")
def preview_invitation(payload: AcceptInvitationRequest, settings: Settings = Depends(get_settings)):
    return pending_email_invite(settings, payload.token)


@router.post("/invitations/account", status_code=201)
def invited_account(payload: InvitedAccountRequest, settings: Settings = Depends(get_settings)):
    return create_invited_account(settings, payload.token, payload.password, payload.full_name.strip())


@router.post(
    "/invitations/accept",
    response_model=WorkspaceMembership,
    summary="Accept a workspace invitation token",
)
async def accept_invitation(
    payload: AcceptInvitationRequest,
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> WorkspaceMembership:
    """Validate and accept an invitation token matching the caller's email."""
    return repo.accept_invitation(
        user_id=current_user.user_id,
        user_email=current_user.email,
        user_name=current_user.full_name,
        token_hash=hash_token(payload.token),
    )


@router.post(
    "/current/assignments",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign an employee to a client",
)
async def assign_employee(
    payload: AssignmentCreateRequest,
    ctx: WorkspaceContext = Depends(require_capability("assign")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> AssignmentResponse:
    """Grant an employee access to a specific client in the same business."""
    return repo.assign_employee_to_client(
        business_id=ctx.business_id,
        client_id=payload.client_id,
        employee_user_id=payload.user_id,
        assigned_by=ctx.user_id,
    )


@router.delete(
    "/current/assignments/{client_id}/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove employee access from a client",
)
async def unassign_employee(
    client_id: UUID,
    user_id: UUID,
    ctx: WorkspaceContext = Depends(require_capability("assign")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> None:
    """Revoke an employee's assignment for a client within the business."""
    removed = repo.remove_employee_assignment(ctx.business_id, client_id, user_id)
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")


@router.patch("/current/members/{user_id}")
def set_member_state(
    user_id: UUID,
    state: Literal["active", "suspended"],
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
):
    _check_member_target(ctx, repo, user_id)
    rows = (repo._db.table("business_members").update({"status": state})
            .eq("business_id", str(ctx.business_id)).eq("user_id", str(user_id))
            .in_("role", ["employee", "client"]).execute().data)
    if not rows:
        raise HTTPException(404, "No editable membership found")
    return {"status": state}

@router.patch("/current", response_model=BusinessResponse)
def update_workspace(
    payload: CreateBusinessRequest,
    ctx: WorkspaceContext = Depends(require_capability("settings")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
):
    """Edit only the active workspace's display fields, never its identity or bank."""
    name = payload.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Enter a business name with at least two characters.")
    changes = {"name": name, "industry": (payload.industry or "").strip() or None}
    try:
        rows = (repo._db.table("businesses").update(changes)
                .eq("id", str(ctx.business_id)).execute().data)
    except APIError as exc:
        if exc.code == "42501":
            raise HTTPException(503, "Workspace edits need database configuration.") from None
        raise HTTPException(502, "Unable to update workspace details.") from None
    if not rows:
        raise HTTPException(404, "Workspace not found")
    return rows[0]


@router.put(
    "/current/admins/{user_id}/grants",
    response_model=BusinessMemberResponse,
    summary="Appoint or update delegated Company Admin capabilities",
)
async def set_admin_grants(
    user_id: UUID,
    payload: AdminGrantUpdateRequest,
    actor: TokenUser = Depends(get_current_user),
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> BusinessMemberResponse:
    """Grant or update delegated admin capabilities within the caller's own authority."""
    _require_founder(ctx, actor)
    return repo.set_admin_grants(
        business_id=ctx.business_id,
        target_user_id=user_id,
        actor_id=ctx.user_id,
        actor_is_founder=ctx.is_founder,
        actor_capabilities=ctx.capabilities,
        capabilities=payload.capabilities,
        trace_id=uuid4(),
    )


@router.delete(
    "/current/admins/{user_id}",
    response_model=BusinessMemberResponse,
    summary="Revoke delegated admin access and return member to standard employee",
)
async def revoke_admin_access(
    user_id: UUID,
    actor: TokenUser = Depends(get_current_user),
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> BusinessMemberResponse:
    """Revoke delegated admin privileges while enforcing company continuity."""
    _require_founder(ctx, actor)
    return repo.revoke_admin_access(
        business_id=ctx.business_id,
        target_user_id=user_id,
        actor_id=ctx.user_id,
        trace_id=uuid4(),
    )


@router.patch(
    "/current/members/{user_id}/specialty",
    response_model=BusinessMemberResponse,
    summary="Update a standard employee's job specialty",
)
async def update_member_specialty(
    user_id: UUID,
    payload: MemberSpecialtyUpdateRequest,
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> BusinessMemberResponse:
    """Assign an organizational specialty without granting administrative privileges."""
    return repo.update_employee_specialty(
        business_id=ctx.business_id,
        target_user_id=user_id,
        job=payload.job,
        actor_id=ctx.user_id,
        trace_id=uuid4(),
    )


@router.post(
    "/current/members/{user_id}/hold",
    response_model=BusinessMemberResponse,
    summary="Place or release an operational hold on a workspace member",
)
async def set_member_hold(
    user_id: UUID,
    payload: MemberHoldUpdateRequest,
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> BusinessMemberResponse:
    """Hold or unhold a member's workspace access while protecting admin continuity."""
    _check_member_target(ctx, repo, user_id)
    return repo.set_member_hold(
        business_id=ctx.business_id,
        target_user_id=user_id,
        held=payload.held,
        reason=payload.reason,
        actor_id=ctx.user_id,
        actor_is_founder=ctx.is_founder,
        trace_id=uuid4(),
    )


@router.get(
    "/current/employees",
    response_model=list[EmployeeProfileResponse],
    summary="List employee & delegated-admin profiles with workload and client assignments",
)
async def list_employees(
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[EmployeeProfileResponse]:
    """List operational profiles for staff inside the active company."""
    return repo.list_employee_profiles(ctx.business_id)


@router.get(
    "/current/employees/{user_id}",
    response_model=EmployeeProfileResponse,
    summary="Get detailed operational profile for one staff member",
)
async def get_employee_detail(
    user_id: UUID,
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> EmployeeProfileResponse:
    """Return assigned clients, workload counts, and audit activity for a staff member."""
    profile = repo.get_employee_profile(ctx.business_id, user_id)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee profile not found")
    return profile


@router.get(
    "/current/requests",
    response_model=list[ConnectionRequestResponse],
    summary="List independent employee/client join requests for this company",
)
async def list_connection_requests(
    state: Literal["pending", "approved", "rejected", "withdrawn"] | None = Query(default=None),
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[ConnectionRequestResponse]:
    """List company connection requests submitted via company slug."""
    return repo.list_business_connection_requests(ctx.business_id, state_filter=state)


@router.post(
    "/current/requests/{request_id}/decision",
    response_model=ConnectionRequestResponse,
    summary="Approve or reject an independent employee/client connection request",
)
async def decide_connection_request(
    request_id: UUID,
    payload: ConnectionDecisionRequest,
    ctx: WorkspaceContext = Depends(require_capability("team")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ConnectionRequestResponse:
    """Approve (with client linking for clients or specialty for employees) or reject a connection request."""
    return repo.decide_connection_request(
        business_id=ctx.business_id,
        request_id=request_id,
        actor_id=ctx.user_id,
        decision=payload.decision,
        client_id=payload.client_id,
        specialty=payload.specialty,
        reason=payload.reason,
        trace_id=uuid4(),
    )
