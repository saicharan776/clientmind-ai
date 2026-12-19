from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status

from app.api.deps import get_verified_active_user, get_workspace_repo
from app.core.security import TokenUser
from app.database.repository import WorkspaceRepository
from app.schemas.business import ConnectionRequestCreate, ConnectionRequestResponse

router = APIRouter(prefix="/connections", tags=["Company connections"])


@router.post(
    "",
    response_model=ConnectionRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit an independent request to join an active company as employee or client",
)
async def submit_connection_request(
    payload: ConnectionRequestCreate,
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ConnectionRequestResponse:
    """Allow an authenticated user without prior invite to request joining an active company."""
    return repo.submit_connection_request(current_user.user_id, payload, uuid4())


@router.get(
    "/mine",
    response_model=list[ConnectionRequestResponse],
    summary="List the caller's submitted company connection requests",
)
async def list_my_connection_requests(
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[ConnectionRequestResponse]:
    """Return connection requests submitted by the authenticated user."""
    return repo.list_my_connection_requests(current_user.user_id)


@router.post(
    "/{request_id}/withdraw",
    response_model=ConnectionRequestResponse,
    summary="Withdraw a pending connection request",
)
async def withdraw_connection_request(
    request_id: UUID,
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ConnectionRequestResponse:
    """Allow the applicant to withdraw their pending connection request."""
    return repo.withdraw_connection_request(request_id, current_user.user_id, uuid4())
