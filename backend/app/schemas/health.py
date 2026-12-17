from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel


class DependencyConfigStatus(BaseModel):
    """Configuration readiness status without exposing secret values."""

    supabase: bool
    groq: bool
    hindsight: bool


class HealthResponse(BaseModel):
    """Liveness response schema."""

    status: Literal["ok"]
    app_name: str
    version: str
    environment: str
    timestamp: datetime

    @classmethod
    def build(cls, app_name: str, version: str, environment: str) -> "HealthResponse":
        return cls(
            status="ok",
            app_name=app_name,
            version=version,
            environment=environment,
            timestamp=datetime.now(timezone.utc),
        )


class ReadinessResponse(BaseModel):
    """Readiness response reporting external integration configuration."""

    status: Literal["ready", "degraded"]
    integrations: DependencyConfigStatus
    groq_model: str
    memory_provider: str
    reflection_provider: str
    timestamp: datetime
