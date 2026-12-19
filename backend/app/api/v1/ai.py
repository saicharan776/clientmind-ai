from fastapi import APIRouter, Depends

from app.api.deps import (
    get_optional_hindsight_gateway,
    get_workspace_repo,
    require_capability,
)
from app.core.config import Settings, get_settings
from app.database.repository import WorkspaceRepository
from app.schemas.ai import (
    AiProviderStatusResponse,
    AiStatusValue,
    ScopedAiAskRequest,
    ScopedAiAskResponse,
)
from app.schemas.auth import WorkspaceContext
from app.services.ai_orchestrator import (
    GroqGateway,
    LiveGroqGateway,
    execute_scoped_ai_query,
)
from app.services.hindsight_service import HindsightGateway

router = APIRouter(prefix="/ai", tags=["AI Assistant"])


def get_optional_groq_gateway(settings: Settings = Depends(get_settings)) -> GroqGateway | None:
    if not settings.groq_configured:
        return None
    return LiveGroqGateway(settings)


@router.get("/status", response_model=AiProviderStatusResponse, summary="Get truthful AI & memory provider status")
async def get_ai_status(
    ctx: WorkspaceContext = Depends(require_capability("ai", allow_employee=True, allow_client=True)),
    settings: Settings = Depends(get_settings),
) -> AiProviderStatusResponse:
    """Report distinct provider configuration & readiness states without fabricating remote checks."""
    _ = ctx
    groq_st: AiStatusValue = "configured" if settings.groq_configured else "unavailable"
    hind_st: AiStatusValue = "configured" if settings.hindsight_configured else "unavailable"
    supa_st: AiStatusValue = "configured" if settings.supabase_configured else "unavailable"
    return AiProviderStatusResponse(
        groq_status=groq_st,
        hindsight_status=hind_st,
        supabase_memory_status=supa_st,
        detail="Provider status reflects current configuration; runtime synthesis transitions to connected or degraded per live call.",
    )


@router.post("/ask", response_model=ScopedAiAskResponse, summary="Ask role-scoped AI assistant")
async def ask_scoped_ai(
    payload: ScopedAiAskRequest,
    ctx: WorkspaceContext = Depends(require_capability("ai", allow_employee=True, allow_client=True)),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
    settings: Settings = Depends(get_settings),
    hindsight_gateway: HindsightGateway | None = Depends(get_optional_hindsight_gateway),
    groq_gateway: GroqGateway | None = Depends(get_optional_groq_gateway),
) -> ScopedAiAskResponse:
    """Run strictly authorized, prompt-injection-guarded AI Q&A with degraded fallback."""
    return await execute_scoped_ai_query(
        ctx=ctx,
        payload=payload,
        repo=repo,
        settings=settings,
        hindsight_gateway=hindsight_gateway,
        groq_gateway=groq_gateway,
    )
