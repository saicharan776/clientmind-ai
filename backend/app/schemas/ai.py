from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

AiStatusValue = Literal["configured", "connected", "tested", "indexed", "degraded", "unavailable"]


class ScopedAiAskRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    project_id: UUID | None = None
    client_id: UUID | None = None
    mode: Literal["Answer", "Summary", "Draft", "RiskReview"] = "Answer"


class AiProviderStatusResponse(BaseModel):
    groq_status: AiStatusValue
    hindsight_status: AiStatusValue
    supabase_memory_status: AiStatusValue
    detail: str


class ScopedAiAskResponse(BaseModel):
    answer: str
    mode: str
    provider_status: AiStatusValue
    hindsight_status: AiStatusValue
    degraded: bool = False
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    scope_summary: str
