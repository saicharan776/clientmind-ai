from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class PlatformContext(BaseModel):
    """Verified Platform CEO principal context resolved strictly server-side."""

    user_id: UUID
    email: EmailStr
    full_name: str
    aal: str = "aal1"
    mfa_verified: bool = False
    bound_at: datetime | None = None
    trace_id: UUID


class PlatformSessionResponse(BaseModel):
    """Platform CEO authentication & session metadata response."""

    user_id: UUID
    email: EmailStr
    full_name: str
    is_platform_ceo: bool
    account_state: Literal["active", "suspended"]
    aal: str
    amr: list[str] = Field(default_factory=list)
    mfa_verified: bool
    mfa_required: bool
    bound_at: datetime | None = None
    session_issued_at: int | None = None
    max_session_age_seconds: int


class PlatformEventResponse(BaseModel):
    """Immutable audit log event entry."""

    id: int
    occurred_at: datetime
    business_id: UUID | None = None
    actor: UUID | None = None
    actor_kind: Literal["user", "ceo", "system", "anonymous"]
    action: str
    object_kind: str
    object_id: UUID | None = None
    trace_id: UUID
    result: Literal["allowed", "denied", "failed"]
    reason_code: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlatformRiskItem(BaseModel):
    """Computed operational risk derived strictly from persisted platform records."""

    code: str
    severity: Literal["low", "medium", "high"]
    title: str
    detail: str
    count: int


class PlatformAiInsightsSummary(BaseModel):
    """Honest platform AI readiness and aggregate memory event metrics."""

    groq_configured: bool
    hindsight_configured: bool
    supabase_memory_configured: bool
    total_memory_events: int
    failed_memory_events: int
    banks_pending_or_failed: int
    note: str


class PlatformSystemHealth(BaseModel):
    """Backend and integration configuration health for CEO overview."""

    api_status: Literal["ok"] = "ok"
    environment: str
    supabase_configured: bool
    groq_configured: bool
    hindsight_configured: bool
    brevo_configured: bool
    ceo_mfa_enforced: bool


class PlatformOverviewResponse(BaseModel):
    """Database-backed Platform CEO overview dashboard payload."""

    total_companies: int
    active_companies: int
    suspended_companies: int
    activation_pending_companies: int
    pending_applications: int
    company_admins: int
    employees: int
    clients: int
    active_projects: int
    pending_work: int
    completed_work: int
    overdue_work: int
    recent_activity: list[PlatformEventResponse] = Field(default_factory=list)
    operational_risks: list[PlatformRiskItem] = Field(default_factory=list)
    ai_insights: PlatformAiInsightsSummary
    system_health: PlatformSystemHealth
    audit_history: list[PlatformEventResponse] = Field(default_factory=list)


class PlatformCompanySummary(BaseModel):
    """Company directory entry visible to Platform CEO."""

    id: UUID
    name: str
    slug: str
    industry: str | None = None
    hindsight_bank_id: str
    bank_status: Literal["pending", "ready", "failed"]
    lifecycle_state: Literal["activation_pending", "active", "suspended"]
    origin: Literal["legacy", "approved"] = "legacy"
    member_count: int = 0
    client_count: int = 0
    created_by: UUID
    created_at: datetime


class PlatformUserSummary(BaseModel):
    """Platform-wide user account summary (without exposing secrets or message bodies)."""

    id: UUID
    email: EmailStr
    full_name: str
    is_platform_ceo: bool = False
    account_state: Literal["active", "suspended"] = "active"
    membership_count: int = 0
    state_changed_at: datetime | None = None
    state_reason: str | None = None
    created_at: datetime


class PlatformUserStateUpdateRequest(BaseModel):
    """Request to globally suspend or restore a non-CEO account."""

    state: Literal["active", "suspended"]
    reason: str = Field(min_length=3, max_length=500)


class PlatformCompanyStateUpdateRequest(BaseModel):
    """Request to place or lift a company hold/suspension."""

    state: Literal["active", "suspended"]
    reason: str = Field(min_length=3, max_length=500)


class PlatformProjectSummary(BaseModel):
    """Aggregate project summary for CEO oversight (no private internal message bodies)."""

    id: UUID
    business_id: UUID
    business_name: str | None = None
    client_id: UUID
    title: str
    state: str
    due_at: datetime | None = None


class PlatformAnalyticsResponse(BaseModel):
    """Aggregated operational platform analytics derived from real database records."""

    companies_by_state: dict[str, int]
    members_by_role: dict[str, int]
    applications_by_state: dict[str, int]
    projects_by_state: dict[str, int]
    tasks_by_state: dict[str, int]
    audit_events_by_result: dict[str, int]
    definitions: dict[str, str]


class PlatformInsightsResponse(BaseModel):
    """Operational risks and provider posture insights derived strictly from persisted data."""

    risks: list[PlatformRiskItem]
    ai_summary: PlatformAiInsightsSummary
    system_health: PlatformSystemHealth


class PlatformSettingsResponse(BaseModel):
    """Redacted CEO security, binding, recovery, and environment status."""

    ceo_user_id: UUID
    ceo_email: EmailStr
    bound_at: datetime | None = None
    mfa_verified: bool
    aal: str
    mfa_enforced_by_config: bool
    session_max_age_seconds: int
    environment: str
    out_of_band_cli_path: str = "backend/scripts/provision_ceo.py"
    recovery_notes: list[str]
