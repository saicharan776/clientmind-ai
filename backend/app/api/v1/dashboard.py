from fastapi import APIRouter, Depends

from app.api.deps import get_workspace_repo, require_roles
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.business import DashboardOverviewResponse

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get(
    "/overview",
    response_model=DashboardOverviewResponse,
    summary="Get business- and role-scoped dashboard overview",
)
async def get_dashboard_overview(
    ctx: WorkspaceContext = Depends(require_roles("owner", "employee")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> DashboardOverviewResponse:
    """Return scoped client stats, recent activity, commitments, and memory summary."""
    return repo.get_dashboard_overview(ctx)
