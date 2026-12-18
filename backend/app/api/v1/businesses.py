from typing import Literal
import httpx
from app.core.config import Settings, get_settings
from app.services.invitation_mail import create_invited_account, pending_email_invite, send_invitation
from uuid import UUID

from postgrest.exceptions import APIError
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import (
    get_current_user,
    get_optional_hindsight_gateway,
    get_workspace_context,
    get_workspace_repo,
    require_roles,
)
from app.core.security import TokenUser, generate_invite_token, hash_token
from app.database.repository import WorkspaceRepository
from app.services.hindsight_service import HindsightGateway, provision_bank_for_new_business
from app.schemas.auth import WorkspaceContext, WorkspaceMembership
from app.schemas.business import (
    AcceptInvitationRequest,
    AssignmentCreateRequest,
    AssignmentResponse,
    BusinessMemberResponse,
    BusinessResponse,
    CreateBusinessRequest,
    InvitationCreateRequest,
    InvitationResponse,
    InvitedAccountRequest,
)

router = APIRouter(prefix="/businesses", tags=["Businesses & Team"])


@router.post(
    "",
    response_model=BusinessResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new business workspace",
)
async def create_business(
    payload: CreateBusinessRequest,
    current_user: TokenUser = Depends(get_current_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    hindsight_gateway: HindsightGateway | None = Depends(get_optional_hindsight_gateway),
) -> BusinessResponse:
    """Create a new isolated business workspace with the caller as owner."""
    business, _ = repo.create_business_with_owner(
        owner_id=current_user.user_id,
        owner_email=current_user.email,
        owner_name=current_user.full_name,
        business_name=payload.name,
        industry=payload.industry,
    )
    business.bank_status = await provision_bank_for_new_business(
        repo=repo,
        gateway=hindsight_gateway,
        business_id=business.id,
        bank_id=business.hindsight_bank_id,
        business_name=business.name,
        actor_user_id=current_user.user_id,
        industry=business.industry,
    )
    return business


@router.post("/current/retry-bank", response_model=BusinessResponse)
async def retry_bank(
    ctx: WorkspaceContext = Depends(require_roles("owner")),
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
    summary="List members of the active business (owner only)",
)
async def list_members(
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[BusinessMemberResponse]:
    """List active and suspended members in the owner's business."""
    return repo.list_business_members(ctx.business_id)


@router.get(
    "/current/invitations",
    response_model=list[InvitationResponse],
    summary="List workspace invitations (owner only)",
)
async def list_invitations(
    status_filter: Literal["pending", "accepted", "revoked", "expired"] | None = Query(
        default=None, alias="status"
    ),
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[InvitationResponse]:
    """List invitations scoped to the owner's business without exposing token hashes."""
    return repo.list_invitations(business_id=ctx.business_id, status_filter=status_filter)


@router.post(
    "/current/invitations/{invitation_id}/revoke",
    response_model=InvitationResponse,
    summary="Revoke a pending workspace invitation (owner only)",
)
async def revoke_invitation(
    invitation_id: UUID,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> InvitationResponse:
    """Conditionally transition a pending invitation in this business to revoked."""
    return repo.revoke_invitation(business_id=ctx.business_id, invitation_id=invitation_id)


@router.post(
    "/current/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite an employee or portal client (owner only)",
)
async def invite_member(
    payload: InvitationCreateRequest,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> InvitationResponse:
    """Create a hashed workspace invitation for an employee or client."""
    raw_token, token_digest = generate_invite_token()
    invitation = repo.create_invitation(
        business_id=ctx.business_id,
        email=str(payload.email),
        role=payload.role,
        invited_by=ctx.user_id,
        token_hash=token_digest,
        client_id=payload.client_id,
    )
    return invitation.model_copy(update={"invite_token": raw_token})


@router.post("/current/invitations/email", response_model=InvitationResponse, status_code=201)
def email_invitation(
    payload: InvitationCreateRequest,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
):
    if not settings.BREVO_API_KEY or not settings.INVITE_SENDER:
        raise HTTPException(503, "Invitation email is not configured yet.")
    repo.check_invitation_limits(ctx.business_id, str(payload.email))
    token = "mail." + generate_invite_token()[0]
    invitation = repo.create_invitation(
        business_id=ctx.business_id, email=str(payload.email), role=payload.role,
        invited_by=ctx.user_id, token_hash=hash_token(token), client_id=payload.client_id,
    )
    try:
        send_invitation(settings, invitation.email, ctx.business_name, invitation.role, token)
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
    current_user: TokenUser = Depends(get_current_user),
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
    summary="Assign an employee to a client (owner only)",
)
async def assign_employee(
    payload: AssignmentCreateRequest,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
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
    summary="Remove employee access from a client (owner only)",
)
async def unassign_employee(
    client_id: UUID,
    user_id: UUID,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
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
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
):
    rows = (repo._db.table("business_members").update({"status": state})
            .eq("business_id", str(ctx.business_id)).eq("user_id", str(user_id))
            .in_("role", ["employee", "client"]).execute().data)
    if not rows:
        raise HTTPException(404, "No editable membership found")
    return {"status": state}

@router.patch("/current", response_model=BusinessResponse)
def update_workspace(
    payload: CreateBusinessRequest,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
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
