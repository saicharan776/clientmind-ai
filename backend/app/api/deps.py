from typing import Callable
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.core.security import TokenUser, verify_supabase_jwt
from app.database.repository import AuthGateway, WorkspaceRepository
from app.database.supabase_client import SupabaseAuthGateway, SupabaseWorkspaceRepository
from app.schemas.auth import BusinessRole, WorkspaceContext
from app.schemas.business import ClientResponse
from app.services.hindsight_service import (
    HindsightCloudGateway,
    HindsightGateway,
    MemoryService,
)

bearer_scheme = HTTPBearer(auto_error=False)


def get_auth_gateway(settings: Settings = Depends(get_settings)) -> AuthGateway:
    """Provide the configured AuthGateway implementation."""
    return SupabaseAuthGateway(settings)


def get_workspace_repo(
    settings: Settings = Depends(get_settings),
) -> WorkspaceRepository:
    """Provide the configured WorkspaceRepository implementation."""
    return SupabaseWorkspaceRepository(settings)


def get_hindsight_gateway(
    settings: Settings = Depends(get_settings),
) -> HindsightGateway:
    """Provide the configured HindsightGateway implementation."""
    return HindsightCloudGateway(settings)


def get_optional_hindsight_gateway(
    settings: Settings = Depends(get_settings),
) -> HindsightGateway | None:
    """Provide HindsightGateway if configured, else None for unconfigured local setup."""
    if not settings.hindsight_configured:
        return None
    return HindsightCloudGateway(settings)


def get_memory_service(
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    gateway: HindsightGateway = Depends(get_hindsight_gateway),
) -> MemoryService:
    """Provide MemoryService bound to workspace repository and Hindsight gateway."""
    return MemoryService(repo=repo, gateway=gateway)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> TokenUser:
    """Verify the Bearer JWT and return the authenticated user identity."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_supabase_jwt(credentials.credentials, settings)


def get_workspace_context(
    current_user: TokenUser = Depends(get_current_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    x_business_id: UUID | None = Header(default=None, alias="X-Business-Id"),
) -> WorkspaceContext:
    """Resolve and verify active business membership for the authenticated user."""
    memberships = repo.list_user_memberships(current_user.user_id)
    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to an active business workspace",
        )

    selected = None
    if x_business_id is not None:
        for membership in memberships:
            if membership.business_id == x_business_id:
                selected = membership
                break
        if selected is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to requested business workspace",
            )
    else:
        selected = memberships[0]

    return WorkspaceContext(
        user_id=current_user.user_id,
        email=current_user.email,
        full_name=current_user.full_name,
        business_id=selected.business_id,
        business_name=selected.business_name,
        hindsight_bank_id=selected.hindsight_bank_id,
        role=selected.role,
    )


def require_roles(*allowed_roles: BusinessRole) -> Callable[[WorkspaceContext], WorkspaceContext]:
    """Dependency factory enforcing business role membership."""

    def _checker(ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
        if ctx.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action",
            )
        return ctx

    return _checker


def authorize_client_access(
    client_id: UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ClientResponse:
    """Verify business ownership and role-based client access before any operation."""
    client = repo.get_client_for_context(ctx, client_id)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to client resource",
        )
    return client
