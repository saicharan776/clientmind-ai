from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status

from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import (
    bearer_scheme,
    get_auth_gateway,
    get_current_user,
    get_optional_hindsight_gateway,
    get_workspace_repo,
)
from app.core.security import TokenUser
from app.database.repository import AuthGateway, WorkspaceRepository
from app.services.hindsight_service import HindsightGateway, provision_bank_for_new_business
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    MeResponse,
    MessageResponse,
    PasswordRecoveryRequest,
    RegisterRequest,
    UserProfile,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register business owner and create workspace",
)
async def register_business(
    payload: RegisterRequest,
    auth_gateway: AuthGateway = Depends(get_auth_gateway),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    hindsight_gateway: HindsightGateway | None = Depends(get_optional_hindsight_gateway),
) -> AuthSessionResponse:
    """Register a new Supabase user and provision their business workspace as owner."""
    signup = auth_gateway.sign_up(
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name.strip(),
    )
    business, membership = repo.create_business_with_owner(
        owner_id=signup.user_id,
        owner_email=signup.email,
        owner_name=signup.full_name,
        business_name=payload.business_name,
        industry=payload.industry,
    )
    membership.bank_status = await provision_bank_for_new_business(
        repo=repo,
        gateway=hindsight_gateway,
        business_id=business.id,
        bank_id=business.hindsight_bank_id,
        business_name=business.name,
        actor_user_id=signup.user_id,
        industry=business.industry,
    )
    return AuthSessionResponse(
        access_token=signup.access_token,
        refresh_token=signup.refresh_token,
        requires_email_confirmation=signup.requires_email_confirmation,
        user=UserProfile(
            id=signup.user_id,
            email=signup.email,
            full_name=signup.full_name,
        ),
        workspace=membership,
        memberships=[membership],
    )


@router.post("/login", response_model=AuthSessionResponse, summary="Login with email and password")
async def login(
    payload: LoginRequest,
    auth_gateway: AuthGateway = Depends(get_auth_gateway),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> AuthSessionResponse:
    """Authenticate via Supabase Auth and return active workspace memberships."""
    signin = auth_gateway.sign_in_with_password(
        email=str(payload.email),
        password=payload.password,
    )
    profile = repo.upsert_user(signin.user_id, signin.email, signin.full_name)
    memberships = repo.list_user_memberships(signin.user_id)
    return AuthSessionResponse(
        access_token=signin.access_token,
        refresh_token=signin.refresh_token,
        requires_email_confirmation=False,
        user=profile,
        workspace=memberships[0] if memberships else None,
        memberships=memberships,
    )


@router.post("/password-recovery", response_model=MessageResponse, summary="Request password reset email")
async def password_recovery(
    payload: PasswordRecoveryRequest,
    auth_gateway: AuthGateway = Depends(get_auth_gateway),
) -> MessageResponse:
    """Trigger Supabase Auth password recovery without leaking account existence."""
    auth_gateway.send_password_recovery(
        email=str(payload.email),
        redirect_to=payload.redirect_to,
    )
    return MessageResponse(
        message="If an account matches that email, password recovery instructions have been sent."
    )


@router.post("/logout", response_model=MessageResponse, summary="Logout current session")
async def logout(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: TokenUser = Depends(get_current_user),
    auth_gateway: AuthGateway = Depends(get_auth_gateway),
) -> MessageResponse:
    """Acknowledge logout for the authenticated user."""
    _ = current_user
    auth_gateway.sign_out(credentials.credentials)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=MeResponse, summary="Get authenticated user and memberships")
async def get_me(
    current_user: TokenUser = Depends(get_current_user),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    x_business_id: UUID | None = Header(default=None, alias="X-Business-Id"),
) -> MeResponse:
    """Return the authenticated user's profile and active business memberships."""
    profile = repo.get_user(current_user.user_id) or repo.upsert_user(
        current_user.user_id, current_user.email, current_user.full_name
    )
    memberships = repo.list_user_memberships(current_user.user_id)

    active = None
    if x_business_id is not None:
        for membership in memberships:
            if membership.business_id == x_business_id:
                active = membership
                break
        if active is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to requested business workspace",
            )
    elif memberships:
        active = memberships[0]

    return MeResponse(
        user=profile,
        active_workspace=active,
        memberships=memberships,
    )
