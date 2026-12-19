from uuid import UUID

from fastapi import APIRouter, Depends, Query, HTTPException

from app.api.deps import get_memory_service, get_workspace_repo, require_capability
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.memory import (
    MemoryAuditRecord,
    MemoryRecallRequest,
    MemoryRecallResponse,
    MemoryReflectRequest,
    MemoryReflectResponse,
    MemoryRetainRequest,
    MemoryRetainResponse,
)
from app.services.hindsight_service import MemoryService

router = APIRouter(prefix="/memory", tags=["Client memory"])


@router.post(
    "/retain",
    response_model=MemoryRetainResponse,
    summary="Retain a client interaction or fact in Supabase",
)
async def retain_memory(
    payload: MemoryRetainRequest,
    ctx: WorkspaceContext = Depends(require_capability("ai", allow_employee=True, allow_client=True)),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRetainResponse:
    """Authorize client access and retain a tagged memory in the business bank."""
    if payload.source_type == "document" or payload.document_id is not None:
        raise HTTPException(422, "Use the document approval endpoint for document memory")
    if payload.is_shared_with_client and ctx.role == "employee" and (
        ctx.access_kind != "admin" or "publish" not in ctx.capabilities
    ):
        raise HTTPException(403, "Client publication requires publish permission")
    return await memory_service.retain(ctx, payload)


@router.post(
    "/recall",
    response_model=MemoryRecallResponse,
    summary="Recall historical memories for an authorized client",
)
async def recall_memory(
    payload: MemoryRecallRequest,
    ctx: WorkspaceContext = Depends(require_capability("ai", allow_employee=True, allow_client=True)),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryRecallResponse:
    """Authorize client access and recall evidence-backed memories from Supabase."""
    return await memory_service.recall(ctx, payload)


@router.post(
    "/reflect",
    response_model=MemoryReflectResponse,
    summary="Reflect across client interactions in Supabase",
)
async def reflect_memory(
    payload: MemoryReflectRequest,
    ctx: WorkspaceContext = Depends(require_capability("ai", allow_employee=True, allow_client=True)),
    memory_service: MemoryService = Depends(get_memory_service),
) -> MemoryReflectResponse:
    """Authorize client access and synthesize cross-interaction insights with Groq."""
    return await memory_service.reflect(ctx, payload)


@router.get(
    "/audit",
    response_model=list[MemoryAuditRecord],
    summary="List Supabase memory audit logs for the active business",
)
async def list_memory_audit(
    client_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: WorkspaceContext = Depends(require_capability("ai", allow_employee=True)),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[MemoryAuditRecord]:
    """Return memory_audit logs scoped by role (owners: all, employees: assigned clients)."""
    if client_id is not None:
        # Verify employee access before filtering by client_id
        from app.api.deps import authorize_client_access

        authorize_client_access(client_id, ctx, repo)
    return repo.list_memory_audit(ctx, client_id=client_id, limit=limit)
