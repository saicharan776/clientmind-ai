from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import get_workspace_context, get_workspace_repo
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.communication import (
    NotificationListResponse,
    NotificationPreferencesRequest,
    NotificationPreferencesResponse,
    NotificationResponse,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationListResponse, summary="List caller notifications in active business")
async def list_notifications(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> NotificationListResponse:
    """Return unread count and recent notifications scoped to caller and active business."""
    return repo.list_notifications(ctx)


@router.post("/{notification_id}/read", response_model=NotificationResponse, summary="Mark one notification read")
async def mark_notification_read(
    notification_id: UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> NotificationResponse:
    """Mark a single notification belonging to the caller as read."""
    return repo.mark_notification_read(ctx, notification_id)


@router.post("/read-all", summary="Mark all unread notifications in active business read")
async def mark_all_notifications_read(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> dict[str, int]:
    """Mark all caller notifications in active business as read."""
    updated = repo.mark_all_notifications_read(ctx)
    return {"updated": updated}


@router.get("/preferences", response_model=NotificationPreferencesResponse, summary="Get notification preferences")
async def get_preferences(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> NotificationPreferencesResponse:
    """Fetch notification delivery preferences for the authenticated user."""
    return repo.get_notification_preferences(ctx)


@router.put("/preferences", response_model=NotificationPreferencesResponse, summary="Update notification preferences")
async def update_preferences(
    payload: NotificationPreferencesRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> NotificationPreferencesResponse:
    """Persist notification delivery preferences for the authenticated user."""
    return repo.update_notification_preferences(ctx, payload)
