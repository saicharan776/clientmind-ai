from fastapi import APIRouter, Depends, status

from app.api.deps import get_workspace_repo, require_roles
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.business import (
    ClientPortalFeedbackRequest,
    ClientPortalInteractionSummary,
    ClientPortalOverviewResponse,
)

router = APIRouter(prefix="/portal", tags=["Client Portal"])


@router.get(
    "/overview",
    response_model=ClientPortalOverviewResponse,
    summary="Get strictly allowlisted Client Portal overview",
)
async def get_portal_overview(
    ctx: WorkspaceContext = Depends(require_roles("client")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ClientPortalOverviewResponse:
    """Return shared client records, verified shared documents, and published projects only."""
    return repo.get_client_portal_overview(ctx)


@router.post(
    "/feedback",
    response_model=ClientPortalInteractionSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Submit client requirement or feedback via portal",
)
async def submit_portal_feedback(
    payload: ClientPortalFeedbackRequest,
    ctx: WorkspaceContext = Depends(require_roles("client")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ClientPortalInteractionSummary:
    """Record client-authored feedback or requirement visible to account staff."""
    return repo.submit_client_portal_feedback(ctx, payload)
