from datetime import datetime, timezone
from time import time as _now_epoch
from typing import Callable
from uuid import UUID, uuid4

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.core.security import TokenUser, verify_supabase_jwt, recent_mfa
from app.database.repository import AuthGateway, WorkspaceRepository
from app.database.supabase_client import SupabaseAuthGateway, SupabaseWorkspaceRepository
from app.schemas.auth import AdminCapability, BusinessRole, WorkspaceContext
from app.schemas.business import ClientResponse
from app.schemas.platform import PlatformContext
from app.services.supabase_memory import SupabaseMemory
from app.services.hindsight_service import (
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
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> HindsightGateway:
    """Legacy dependency name retained for API and test compatibility."""
    return SupabaseMemory(repo, settings)


def get_optional_hindsight_gateway(
    gateway: HindsightGateway = Depends(get_hindsight_gateway),
) -> HindsightGateway:
    return gateway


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


def get_verified_active_user(
    current_user: TokenUser = Depends(get_current_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TokenUser:
    """Enforce global account state and session cutoff on protected operations."""
    account_state, valid_after = repo.get_account_state(current_user.user_id)
    if account_state != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is globally suspended",
        )
    if valid_after is not None:
        if current_user.issued_at is None or current_user.issued_at < valid_after.timestamp():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session invalidated by security update; sign in again",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return current_user


def get_workspace_context(
    current_user: TokenUser = Depends(get_verified_active_user),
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
        if len(memberships) != 1:
            raise HTTPException(status_code=400, detail="Select a workspace using X-Business-Id")
        selected = memberships[0]

    company_state = repo.get_company_lifecycle_state(selected.business_id)
    if company_state == "suspended":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company workspace is currently suspended",
        )
    if company_state == "activation_pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company workspace activation is pending",
        )
    if selected.held:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace access is currently on hold",
        )

    return WorkspaceContext(
        user_id=current_user.user_id,
        email=current_user.email,
        full_name=current_user.full_name,
        business_id=selected.business_id,
        business_name=selected.business_name,
        hindsight_bank_id=selected.hindsight_bank_id,
        role=selected.role,
        is_founder=selected.is_founder,
        access_kind=selected.access_kind,
        job=selected.job,
        held=selected.held,
        capabilities=selected.capabilities,
    )


def require_platform_ceo(
    current_user: TokenUser = Depends(get_verified_active_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
) -> PlatformContext:
    """Strictly verify singleton Platform CEO identity, MFA posture, and session age."""
    trace_id = uuid4()
    is_ceo, bound_at = repo.is_platform_ceo(current_user.user_id)
    if not is_ceo:
        repo.record_audit_event(
            business_id=None,
            actor=current_user.user_id,
            actor_kind="user",
            action="platform.access",
            object_kind="platform_principal",
            object_id=current_user.user_id,
            trace_id=trace_id,
            result="denied",
            reason_code="not_platform_principal",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform CEO authorization required",
        )

    if settings.CEO_SESSION_MAX_AGE_SECONDS > 0:
        if current_user.issued_at is None or (_now_epoch() - current_user.issued_at) > settings.CEO_SESSION_MAX_AGE_SECONDS:
            repo.record_audit_event(
                business_id=None,
                actor=current_user.user_id,
                actor_kind="ceo",
                action="platform.access",
                object_kind="platform_session",
                object_id=current_user.user_id,
                trace_id=trace_id,
                result="denied",
                reason_code="ceo_session_max_age_exceeded",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Platform CEO session expired; re-authenticate to continue",
                headers={"WWW-Authenticate": "Bearer"},
            )

    mfa_verified = recent_mfa(current_user, settings.CEO_SESSION_MAX_AGE_SECONDS or 28800)
    if settings.CEO_REQUIRE_MFA and not mfa_verified:
        repo.record_audit_event(
            business_id=None,
            actor=current_user.user_id,
            actor_kind="ceo",
            action="platform.access",
            object_kind="platform_session",
            object_id=current_user.user_id,
            trace_id=trace_id,
            result="denied",
            reason_code="mfa_aal2_required",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Multi-factor authentication (AAL2) required for platform access",
        )

    return PlatformContext(
        user_id=current_user.user_id,
        email=current_user.email,
        full_name=current_user.full_name,
        aal=current_user.aal,
        mfa_verified=mfa_verified,
        bound_at=bound_at,
        trace_id=trace_id,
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


def require_capability(
    capability: AdminCapability,
    *,
    allow_employee: bool = False,
    allow_client: bool = False,
) -> Callable[[WorkspaceContext], WorkspaceContext]:
    """Enforce founder authority, explicit delegated admin capability, or opt-in non-admin role."""

    def _checker(ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
        if ctx.held:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Workspace access is currently on hold",
            )
        if ctx.is_founder or ctx.role == "owner":
            return ctx
        if ctx.access_kind == "admin":
            if capability in ctx.capabilities:
                return ctx
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Delegated admin lacks required '{capability}' capability",
            )
        if ctx.access_kind == "employee" and allow_employee:
            return ctx
        if ctx.access_kind == "client" and allow_client:
            return ctx
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this action",
        )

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
