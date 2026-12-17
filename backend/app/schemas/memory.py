from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

MemoryCategory = Literal[
    "identity",
    "company",
    "budget",
    "preference",
    "requirement",
    "feedback",
    "complaint",
    "decision",
    "commitment",
    "communication",
    "opportunity",
    "general",
]

MemorySourceType = Literal["manual", "document", "portal", "integration"]
MemoryBudget = Literal["low", "mid", "high"]
MemoryOperation = Literal[
    "create_bank",
    "retain",
    "recall",
    "reflect",
    "list",
    "correct",
    "delete",
]
MemoryAuditStatus = Literal["success", "failed", "denied"]


class MemoryRetainRequest(BaseModel):
    """Request payload to retain a client interaction or fact into Hindsight."""

    client_id: UUID
    content: str = Field(min_length=1, max_length=20000)
    category: MemoryCategory = "general"
    source_type: MemorySourceType = "manual"
    interaction_id: UUID | None = None
    document_id: UUID | None = None
    occurred_at: datetime | None = None
    context: str | None = Field(default=None, max_length=500)
    extra_tags: list[str] = Field(default_factory=list, max_length=10)
    is_shared_with_client: bool = False


class MemoryRecallRequest(BaseModel):
    """Request payload to recall relevant client memories from Hindsight."""

    client_id: UUID
    query: str = Field(min_length=1, max_length=2000)
    category: MemoryCategory | None = None
    budget: MemoryBudget = "mid"
    max_tokens: int = Field(default=4096, ge=256, le=16384)
    include_source_facts: bool = True


class MemoryReflectRequest(BaseModel):
    """Request payload to reflect across client memories using Hindsight."""

    client_id: UUID
    query: str = Field(min_length=1, max_length=2000)
    category: MemoryCategory | None = None
    budget: MemoryBudget = "mid"
    max_tokens: int | None = Field(default=2048, ge=256, le=8192)
    context: str | None = Field(default=None, max_length=1000)


class MemoryEvidenceItem(BaseModel):
    """Normalized memory unit or supporting evidence returned from Hindsight."""

    id: str
    text: str
    type: str | None = None
    context: str | None = None
    occurred_at: str | None = None
    mentioned_at: str | None = None
    interaction_id: str | None = None
    document_id: str | None = None
    source_type: str | None = None
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, str] = Field(default_factory=dict)
    scores: dict[str, Any] | None = None


class MemoryRetainResponse(BaseModel):
    """Result of retaining a memory unit in Hindsight."""

    success: bool
    bank_id: str
    client_id: UUID
    indexed: bool = False
    items_count: int
    operation_id: str | None = None
    tags: list[str]
    metadata: dict[str, str]
    audit_id: UUID


class MemoryRecallResponse(BaseModel):
    """Evidence-backed recall response scoped to a single client."""

    bank_id: str
    client_id: UUID
    query: str
    semantic_hits: int = 0
    results: list[MemoryEvidenceItem]
    audit_id: UUID


class MemoryReflectResponse(BaseModel):
    """Synthesized reflection across client history with supporting memories."""

    bank_id: str
    client_id: UUID
    query: str
    answer: str
    supporting_memories: list[MemoryEvidenceItem]
    audit_id: UUID


class ClientMemoryListResponse(BaseModel):
    """Paginated list of Hindsight memories for a single client."""

    bank_id: str
    client_id: UUID
    total: int
    items: list[MemoryEvidenceItem]
    audit_id: UUID


class MemoryAuditRecord(BaseModel):
    """Immutable audit log entry for a Hindsight operation."""

    id: UUID
    business_id: UUID
    client_id: UUID | None = None
    actor_user_id: UUID
    operation: MemoryOperation
    hindsight_bank_id: str
    hindsight_memory_id: str | None = None
    hindsight_operation_id: str | None = None
    status: MemoryAuditStatus
    request_summary: str | None = None
    error_message: str | None = None
    created_at: datetime
