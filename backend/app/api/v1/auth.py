from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, status

from fastapi.security import HTTPAuthorizationCredentials
from postgrest.exceptions import APIError

from app.api.deps import (
    bearer_scheme,
    get_auth_gateway,
    get_current_user,
    get_workspace_repo,
)
from app.core.security import TokenUser, recent_mfa
from app.database.repository import AuthGateway, WorkspaceRepository
from app.schemas.applications import CompanyApplicationCreateRequest
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    MeResponse,
    MemberRegisterRequest,
    MessageResponse,
    PasswordRecoveryRequest,
    RegisterRequest,
    UserProfile,
)
from app.schemas.business import ConnectionRequestCreate

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register applicant account and submit pending company application",
)
async def register_business(
    payload: RegisterRequest,
    auth_gateway: AuthGateway = Depends(get_auth_gateway),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> AuthSessionResponse:
    """Register a user via Supabase Auth and queue a pending company application for CEO review.

    Never auto-provisions an active business workspace before CEO approval and founder activation.
    """
    signup = auth_gateway.sign_up(
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name.strip(),
    )
    try:
        repo.upsert_user(signup.user_id, signup.email, signup.full_name)
    except APIError as exc:
        if exc.code in {"23503", "23505"}:
            raise HTTPException(409, "Sign in with your existing account to apply for another company.") from exc
        raise HTTPException(503, "Check your email and sign in before retrying your application.") from exc
    try:
        application = repo.submit_company_application(
            signup.user_id,
            CompanyApplicationCreateRequest(
                company_name=payload.business_name,
                industry=payload.industry,
                contact_email=payload.contact_email or payload.email,
                contact_phone=payload.contact_phone,
                description=payload.description,
            ),
        )
    except APIError as exc:
        raise HTTPException(503, "Sign in and check your applications before resubmitting.") from exc
    repo.record_audit_event(
        business_id=None,
        actor=signup.user_id,
        actor_kind="user",
        action="company.application.submitted",
        object_kind="company_request",
        object_id=application.id,
        trace_id=uuid4(),
        result="allowed",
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
        workspace=None,
        memberships=[],
        application_id=application.id,
        application_state=application.state,
    )


@router.post(
    "/register-member",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an independent Employee or Client user account",
)
async def register_member(
    payload: MemberRegisterRequest,
    auth_gateway: AuthGateway = Depends(get_auth_gateway),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> AuthSessionResponse:
    """Register a user account without creating a company or workspace membership."""
    signup = auth_gateway.sign_up(
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name.strip(),
    )
    repo.upsert_user(signup.user_id, signup.email, signup.full_name)
    if payload.company_slug:
        repo.submit_connection_request(
            signup.user_id,
            ConnectionRequestCreate(
                company_slug=payload.company_slug,
                kind=payload.kind,
                specialty=payload.specialty if payload.kind == "employee" else None,
                message=payload.message,
            ),
            uuid4(),
        )
    repo.record_audit_event(
        business_id=None,
        actor=signup.user_id,
        actor_kind="user",
        action="member.account.registered",
        object_kind="user",
        object_id=signup.user_id,
        trace_id=uuid4(),
        result="allowed",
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
        workspace=None,
        memberships=[],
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
    state, _ = repo.get_account_state(signin.user_id)
    memberships = repo.list_user_memberships(signin.user_id) if state == "active" else []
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
    """Return the authenticated user's profile, platform binding, and active business memberships."""
    profile = repo.get_user(current_user.user_id) or repo.upsert_user(
        current_user.user_id, current_user.email, current_user.full_name
    )
    account_state, valid_after = repo.get_account_state(current_user.user_id)
    is_ceo, _ = repo.is_platform_ceo(current_user.user_id)
    mfa_verified = recent_mfa(current_user, 28800 if is_ceo else 900)
    if account_state != "active":
        return MeResponse(
            user=profile,
            active_workspace=None,
            memberships=[],
            is_platform_ceo=False,
            account_state="suspended",
            aal=current_user.aal,
            mfa_verified=mfa_verified,
            recommended_destination="/login",
        )

    if valid_after is not None:
        if current_user.issued_at is None or current_user.issued_at < valid_after.timestamp():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session invalidated; please sign in again",
                headers={"WWW-Authenticate": "Bearer"},
            )

    memberships = repo.list_user_memberships(current_user.user_id)
    apps = repo.list_my_company_applications(current_user.user_id)
    has_pending = any(a.state == "pending" for a in apps)
    has_activation_pending = any(
        a.state == "approved" and a.company_lifecycle_state == "activation_pending"
        for a in apps
    )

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

    destination = "/"
    if is_ceo and x_business_id is None:
        destination = "/platform"
    elif active is None and (has_pending or has_activation_pending):
        destination = "/applications"
    elif active is None:
        destination = "/connections"
    elif active is not None and active.role == "client":
        destination = "/portal"

    return MeResponse(
        user=profile,
        active_workspace=active,
        memberships=memberships,
        is_platform_ceo=is_ceo,
        account_state="active",
        aal=current_user.aal,
        mfa_verified=mfa_verified,
        has_pending_application=has_pending,
        has_activation_pending=has_activation_pending,
        recommended_destination=destination,
    )
