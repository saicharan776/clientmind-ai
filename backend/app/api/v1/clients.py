from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import (
    authorize_client_access,
    get_memory_service,
    get_workspace_context,
    get_workspace_repo,
    require_roles,
)
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.business import ClientArchiveResponse, ClientCreateRequest, ClientResponse
from app.schemas.memory import ClientMemoryListResponse
from app.services.hindsight_service import MemoryService

router = APIRouter(prefix="/clients", tags=["Clients"])


@router.get("", response_model=list[ClientResponse], summary="List role-scoped clients")
async def list_clients(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[ClientResponse]:
    """Return clients permitted for the caller's role in the active business."""
    return repo.list_clients_for_context(ctx)


@router.post(
    "",
    response_model=ClientResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a client (owner or employee)",
)
async def create_client(
    payload: ClientCreateRequest,
    ctx: WorkspaceContext = Depends(require_roles("owner", "employee")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ClientResponse:
    """Create a client inside the active business; employees are auto-assigned."""
    return repo.create_client(
        business_id=ctx.business_id,
        created_by=ctx.user_id,
        payload=payload,
        auto_assign_creator=(ctx.role == "employee"),
    )


@router.get("/{client_id}", response_model=ClientResponse, summary="Get authorized client details")
async def get_client(
    client: ClientResponse = Depends(authorize_client_access),
) -> ClientResponse:
    """Return a single client record after verifying business ownership and RBAC."""
    return client


@router.delete(
    "/{client_id}",
    response_model=ClientArchiveResponse,
    summary="Archive (soft-delete) a client within the business (owner only)",
)
async def delete_client(
    client_id: UUID,
    ctx: WorkspaceContext = Depends(require_roles("owner")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ClientArchiveResponse:
    """Soft-delete a client, revoke pending portal invites, and remove staff assignments."""
    archived = repo.archive_client(business_id=ctx.business_id, client_id=client_id)
    if archived is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client not found or already archived",
        )
    return archived


@router.get(
    "/{client_id}/memories",
    response_model=ClientMemoryListResponse,
    summary="List Hindsight memories for an authorized client",
)
async def list_client_memories(
    client_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    memory_service: MemoryService = Depends(get_memory_service),
) -> ClientMemoryListResponse:
    """List retained Hindsight memories strictly scoped to the authorized client."""
    return await memory_service.list_client_memories(
        ctx=ctx,
        client_id=client_id,
        limit=limit,
        offset=offset,
    )
