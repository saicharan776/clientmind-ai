from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
import httpx

from app.api.deps import (
    get_current_user,
    get_optional_hindsight_gateway,
    get_workspace_repo,
    require_platform_ceo,
)
from app.api.v1.ai import get_optional_groq_gateway
from app.core.config import Settings, get_settings
from app.core.security import TokenUser, generate_invite_token, hash_token
from app.database.repository import WorkspaceRepository
from app.schemas.ai import ScopedAiAskRequest, ScopedAiAskResponse
from app.schemas.applications import (
    ActivationActionResponse,
    ApplicationState,
    CompanyApplicationDecisionRequest,
    CompanyApplicationResponse,
)
from app.services.ai_orchestrator import GroqGateway
from app.services.hindsight_service import HindsightGateway, provision_bank_for_new_business, sanitize_untrusted_text
from app.services.invitation_mail import send_company_activation_email
from app.schemas.platform import (
    PlatformAnalyticsResponse,
    PlatformCompanyStateUpdateRequest,
    PlatformCompanySummary,
    PlatformContext,
    PlatformEventResponse,
    PlatformInsightsResponse,
    PlatformOverviewResponse,
    PlatformProjectSummary,
    PlatformSessionResponse,
    PlatformSettingsResponse,
    PlatformUserStateUpdateRequest,
    PlatformUserSummary,
)

router = APIRouter(prefix="/platform", tags=["Platform CEO"])


@router.get(
    "/session",
    response_model=PlatformSessionResponse,
    summary="Verify Platform CEO session and MFA status",
)
async def get_platform_session(
    ceo: PlatformContext = Depends(require_platform_ceo),
    current_user: TokenUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> PlatformSessionResponse:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.session.read",
        object_kind="platform_session",
        object_id=ceo.user_id,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return PlatformSessionResponse(
        user_id=ceo.user_id,
        email=ceo.email,
        full_name=ceo.full_name,
        is_platform_ceo=True,
        account_state="active",
        aal=ceo.aal,
        amr=current_user.amr,
        mfa_verified=ceo.mfa_verified,
        mfa_required=settings.CEO_REQUIRE_MFA,
        bound_at=ceo.bound_at,
        session_issued_at=current_user.issued_at,
        max_session_age_seconds=settings.CEO_SESSION_MAX_AGE_SECONDS,
    )


@router.get(
    "/overview",
    response_model=PlatformOverviewResponse,
    summary="Platform CEO database-backed overview dashboard",
)
async def get_platform_overview(
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
) -> PlatformOverviewResponse:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.overview.read",
        object_kind="platform",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.get_platform_overview(
        supabase_configured=settings.supabase_configured,
        groq_configured=settings.groq_configured,
        hindsight_configured=settings.hindsight_configured,
        brevo_configured=bool(settings.BREVO_API_KEY and settings.INVITE_SENDER),
        ceo_mfa_enforced=settings.CEO_REQUIRE_MFA,
        environment=settings.APP_ENV,
    )


@router.get(
    "/companies",
    response_model=list[PlatformCompanySummary],
    summary="List registered companies across the platform (CEO only)",
)
async def list_platform_companies(
    state: Literal["activation_pending", "active", "suspended"] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[PlatformCompanySummary]:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.companies.list",
        object_kind="business",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.list_platform_companies(state_filter=state, limit=limit)


@router.post(
    "/companies/{business_id}/state",
    response_model=PlatformCompanySummary,
    summary="Suspend or restore a company workspace (CEO only)",
)
async def update_platform_company_state(
    business_id: UUID,
    payload: PlatformCompanyStateUpdateRequest,
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> PlatformCompanySummary:
    return repo.update_platform_company_state(
        business_id=business_id,
        state=payload.state,
        actor_id=ceo.user_id,
        reason=payload.reason,
        trace_id=ceo.trace_id,
    )


@router.get(
    "/users",
    response_model=list[PlatformUserSummary],
    summary="List global platform user accounts (CEO only)",
)
async def list_platform_users(
    limit: int = Query(default=100, ge=1, le=500),
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[PlatformUserSummary]:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.users.list",
        object_kind="user",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.list_platform_users(limit=limit)


@router.post(
    "/users/{user_id}/state",
    response_model=PlatformUserSummary,
    summary="Globally suspend or restore a user account (CEO only)",
)
async def update_platform_user_state(
    user_id: UUID,
    payload: PlatformUserStateUpdateRequest,
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> PlatformUserSummary:
    updated = repo.set_account_state(
        user_id=user_id,
        state=payload.state,
        actor_id=ceo.user_id,
        reason=payload.reason,
    )
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action=f"platform.user.{payload.state}",
        object_kind="user",
        object_id=user_id,
        trace_id=ceo.trace_id,
        result="allowed",
        reason_code=payload.reason[:120],
    )
    return updated


@router.get(
    "/projects",
    response_model=list[PlatformProjectSummary],
    summary="Platform project oversight list (CEO only)",
)
async def list_platform_projects(
    limit: int = Query(default=100, ge=1, le=500),
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[PlatformProjectSummary]:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.projects.list",
        object_kind="project",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.list_platform_projects(limit=limit)


@router.get(
    "/analytics",
    response_model=PlatformAnalyticsResponse,
    summary="Aggregated database-backed platform analytics (CEO only)",
)
async def get_platform_analytics(
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> PlatformAnalyticsResponse:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.analytics.read",
        object_kind="analytics",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.get_platform_analytics()


@router.get(
    "/insights",
    response_model=PlatformInsightsResponse,
    summary="Operational risks and AI readiness insights (CEO only)",
)
async def get_platform_insights(
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
) -> PlatformInsightsResponse:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.insights.read",
        object_kind="insights",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.get_platform_insights(
        supabase_configured=settings.supabase_configured,
        groq_configured=settings.groq_configured,
        hindsight_configured=settings.hindsight_configured,
        brevo_configured=bool(settings.BREVO_API_KEY and settings.INVITE_SENDER),
        ceo_mfa_enforced=settings.CEO_REQUIRE_MFA,
        environment=settings.APP_ENV,
    )


@router.get(
    "/audit",
    response_model=list[PlatformEventResponse],
    summary="Immutable administrative and platform audit events (CEO only)",
)
async def list_platform_audit(
    result: Literal["allowed", "denied", "failed"] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[PlatformEventResponse]:
    _ = ceo
    return repo.list_platform_events(limit=limit, result_filter=result)


@router.get(
    "/settings",
    response_model=PlatformSettingsResponse,
    summary="Redacted Platform CEO binding, MFA, and recovery posture (CEO only)",
)
async def get_platform_settings(
    ceo: PlatformContext = Depends(require_platform_ceo),
    settings: Settings = Depends(get_settings),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> PlatformSettingsResponse:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.settings.read",
        object_kind="platform_principal",
        object_id=ceo.user_id,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return PlatformSettingsResponse(
        ceo_user_id=ceo.user_id,
        ceo_email=ceo.email,
        bound_at=ceo.bound_at,
        mfa_verified=ceo.mfa_verified,
        aal=ceo.aal,
        mfa_enforced_by_config=settings.CEO_REQUIRE_MFA,
        session_max_age_seconds=settings.CEO_SESSION_MAX_AGE_SECONDS,
        environment=settings.APP_ENV,
        recovery_notes=[
            "CEO authority binds strictly out-of-band to one Supabase Auth UUID via backend/scripts/provision_ceo.py.",
            "No public signup, email suffix, or HTTP API can create or escalate Platform CEO privileges.",
            "Break-glass rotation requires running the operator CLI with --rotate after verifying the replacement UUID and revoking prior sessions.",
            "Enroll Supabase TOTP MFA on the bound CEO account and set CEO_REQUIRE_MFA=true in production.",
        ],
    )


@router.get(
    "/applications",
    response_model=list[CompanyApplicationResponse],
    summary="List company applications for Platform CEO review",
)
async def list_platform_applications(
    state: ApplicationState | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[CompanyApplicationResponse]:
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.applications.list",
        object_kind="company_request",
        object_id=None,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    return repo.list_platform_applications(state_filter=state, limit=limit)


@router.post(
    "/applications/{application_id}/decision",
    response_model=CompanyApplicationResponse,
    summary="Approve or reject a pending company application (CEO only)",
)
async def decide_platform_application(
    application_id: UUID,
    payload: CompanyApplicationDecisionRequest,
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
    hindsight_gateway: HindsightGateway | None = Depends(get_optional_hindsight_gateway),
) -> CompanyApplicationResponse:
    raw_token = "act." + generate_invite_token()[0] if payload.decision == "approve" else None
    digest = hash_token(raw_token) if raw_token else None
    expires_at = datetime.now(timezone.utc) + timedelta(days=7) if raw_token else None

    app_row, newly_approved = repo.decide_company_application(
        application_id=application_id,
        ceo_id=ceo.user_id,
        decision=payload.decision,
        reason=payload.reason,
        token_hash=digest,
        expires_at=expires_at,
        trace_id=ceo.trace_id,
    )
    if newly_approved and app_row.business_id:
        await provision_bank_for_new_business(
            repo=repo,
            gateway=hindsight_gateway,
            business_id=app_row.business_id,
            bank_id=f"biz_{app_row.business_id}",
            business_name=app_row.requested_name,
            actor_user_id=app_row.applicant,
            industry=app_row.industry,
        )
        if raw_token and settings.BREVO_API_KEY and settings.INVITE_SENDER and app_row.applicant_email:
            try:
                send_company_activation_email(
                    settings, app_row.applicant_email, app_row.requested_name, raw_token
                )
            except httpx.HTTPError:
                logging.getLogger(__name__).warning("Company activation email delivery deferred")
        if raw_token:
            app_row = app_row.model_copy(update={"activation_token": raw_token})
    return app_row


@router.post(
    "/companies/{business_id}/activation/resend",
    response_model=ActivationActionResponse,
    summary="Rotate and resend founder activation link (CEO only)",
)
async def resend_company_activation(
    business_id: UUID,
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
) -> ActivationActionResponse:
    raw_token = "act." + generate_invite_token()[0]
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    founder_email, biz_name, exp = repo.reissue_company_activation(
        business_id=business_id,
        ceo_id=ceo.user_id,
        token_hash=hash_token(raw_token),
        expires_at=expires_at,
        trace_id=ceo.trace_id,
    )
    emailed = False
    if settings.BREVO_API_KEY and settings.INVITE_SENDER and founder_email:
        try:
            send_company_activation_email(settings, founder_email, biz_name, raw_token)
            emailed = True
        except httpx.HTTPError:
            emailed = False
    return ActivationActionResponse(
        business_id=business_id,
        status="activation_pending",
        expires_at=exp,
        activation_token=raw_token,
        message="Activation invitation reissued" + (" and emailed." if emailed else " (ready for manual delivery)."),
    )


@router.post(
    "/companies/{business_id}/activation/revoke",
    response_model=ActivationActionResponse,
    summary="Revoke open founder activation link (CEO only)",
)
async def revoke_company_activation(
    business_id: UUID,
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ActivationActionResponse:
    return repo.revoke_company_activation(
        business_id=business_id,
        ceo_id=ceo.user_id,
        trace_id=ceo.trace_id,
    )


@router.post(
    "/ai/ask",
    response_model=ScopedAiAskResponse,
    summary="Platform CEO aggregate AI risk & health advisor (CEO only)",
)
async def ask_platform_ai(
    payload: ScopedAiAskRequest,
    ceo: PlatformContext = Depends(require_platform_ceo),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
    groq_gateway: GroqGateway | None = Depends(get_optional_groq_gateway),
) -> ScopedAiAskResponse:
    """Summarize aggregate platform health, company risk signals, and memory sync posture."""
    insights = repo.get_platform_insights(
        supabase_configured=settings.supabase_configured,
        groq_configured=settings.groq_configured,
        hindsight_configured=settings.hindsight_configured,
        brevo_configured=bool(settings.BREVO_API_KEY and settings.INVITE_SENDER),
        ceo_mfa_enforced=settings.CEO_REQUIRE_MFA,
        environment=settings.APP_ENV,
    )
    evidence = [
        {
            "id": r.code,
            "source": "platform_risk",
            "text": f"[{r.severity}] {r.title}: {r.detail} (count={r.count})",
        }
        for r in insights.risks
    ]
    evidence.append(
        {
            "id": "memory_summary",
            "source": "platform_ai_summary",
            "text": (
                f"Total memory events={insights.ai_summary.total_memory_events}, "
                f"failed={insights.ai_summary.failed_memory_events}, "
                f"banks_pending_or_failed={insights.ai_summary.banks_pending_or_failed}"
            ),
        }
    )
    repo.record_audit_event(
        business_id=None,
        actor=ceo.user_id,
        actor_kind="ceo",
        action="platform.ai.ask",
        object_kind="platform_principal",
        object_id=ceo.user_id,
        trace_id=ceo.trace_id,
        result="allowed",
    )
    if groq_gateway is None or not settings.groq_configured:
        return ScopedAiAskResponse(
            answer="AI generation unavailable (Groq not configured). Review listed aggregate platform risk signals.",
            mode=payload.mode,
            provider_status="unavailable",
            hindsight_status="configured" if settings.hindsight_configured else "unavailable",
            degraded=True,
            evidence=evidence,
            scope_summary="platform_ceo_aggregate_only",
        )
    try:
        ans = await groq_gateway.generate(
            "You are the ClientMind AI Platform Executive Advisor. Use ONLY aggregate platform risk metrics provided. Never request tenant secrets.",
            json.dumps({"query": sanitize_untrusted_text(payload.query), "evidence": evidence}),
            model=settings.GROQ_MODEL,
        )
        return ScopedAiAskResponse(
            answer=ans,
            mode=payload.mode,
            provider_status="connected",
            hindsight_status="configured" if settings.hindsight_configured else "unavailable",
            degraded=False,
            evidence=evidence,
            scope_summary="platform_ceo_aggregate_only",
        )
    except Exception:
        return ScopedAiAskResponse(
            answer="Platform AI synthesis temporarily degraded; aggregate metrics listed in evidence.",
            mode=payload.mode,
            provider_status="degraded",
            hindsight_status="configured" if settings.hindsight_configured else "unavailable",
            degraded=True,
            evidence=evidence,
            scope_summary="platform_ceo_aggregate_only",
        )
