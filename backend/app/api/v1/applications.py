from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    get_optional_hindsight_gateway,
    get_verified_active_user,
    get_workspace_repo,
)
from app.core.security import TokenUser, hash_token
from app.database.repository import WorkspaceRepository
from app.schemas.applications import (
    ActivationAcceptRequest,
    CompanyApplicationCreateRequest,
    CompanyApplicationResponse,
)
from app.schemas.auth import WorkspaceMembership
from app.services.hindsight_service import HindsightGateway, provision_bank_for_new_business

router = APIRouter(tags=["Company Applications & Activation"])


@router.post(
    "/applications/companies",
    response_model=CompanyApplicationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit or resubmit a company workspace application",
)
async def submit_company_application(
    payload: CompanyApplicationCreateRequest,
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> CompanyApplicationResponse:
    repo.upsert_user(current_user.user_id, current_user.email, current_user.full_name)
    app_row = repo.submit_company_application(current_user.user_id, payload)
    repo.record_audit_event(
        business_id=None,
        actor=current_user.user_id,
        actor_kind="user",
        action="company.application.submitted",
        object_kind="company_request",
        object_id=app_row.id,
        trace_id=uuid4(),
        result="allowed",
    )
    return app_row


@router.get(
    "/applications/mine",
    response_model=list[CompanyApplicationResponse],
    summary="List caller's submitted company applications and activation status",
)
async def list_my_applications(
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[CompanyApplicationResponse]:
    return repo.list_my_company_applications(current_user.user_id)


@router.post(
    "/applications/{application_id}/withdraw",
    response_model=CompanyApplicationResponse,
    summary="Withdraw caller's own pending company application",
)
async def withdraw_my_application(
    application_id: UUID,
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> CompanyApplicationResponse:
    return repo.withdraw_company_application(application_id, current_user.user_id, uuid4())


@router.post(
    "/activations/accept",
    response_model=WorkspaceMembership,
    summary="Accept founder company activation link and activate workspace",
)
async def accept_activation(
    payload: ActivationAcceptRequest,
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    hindsight_gateway: HindsightGateway | None = Depends(get_optional_hindsight_gateway),
) -> WorkspaceMembership:
    membership = repo.accept_company_activation(
        actor_id=current_user.user_id,
        token_hash=hash_token(payload.token.strip()),
        trace_id=uuid4(),
    )
    biz = repo.get_business(membership.business_id)
    if biz and biz.bank_status == "pending":
        membership.bank_status = await provision_bank_for_new_business(
            repo=repo,
            gateway=hindsight_gateway,
            business_id=biz.id,
            bank_id=biz.hindsight_bank_id,
            business_name=biz.name,
            actor_user_id=current_user.user_id,
            industry=biz.industry,
        )
    return membership
