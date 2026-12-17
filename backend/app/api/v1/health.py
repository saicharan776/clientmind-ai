from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.health import DependencyConfigStatus, HealthResponse, ReadinessResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness status."""
    return HealthResponse.build(
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
    )


@router.get("/health/ready", response_model=ReadinessResponse, summary="Integration readiness check")
async def readiness_check(settings: Settings = Depends(get_settings)) -> ReadinessResponse:
    """Report whether external integrations are configured without exposing credentials."""
    integrations = DependencyConfigStatus(
        supabase=settings.supabase_configured,
        groq=settings.groq_configured,
        hindsight=settings.hindsight_configured,
    )
    all_ready = integrations.supabase and integrations.groq
    return ReadinessResponse(
        status="ready" if all_ready else "degraded",
        integrations=integrations,
        groq_model=settings.GROQ_MODEL,
        memory_provider="supabase+hindsight" if integrations.hindsight else "supabase",
        reflection_provider="groq",
        timestamp=datetime.now(timezone.utc),
    )
