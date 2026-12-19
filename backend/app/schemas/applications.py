from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, EmailStr, Field

ApplicationState = Literal["pending", "approved", "rejected", "withdrawn"]


class CompanyApplicationCreateRequest(BaseModel):
    """Applicant submission or resubmission requesting a new company workspace."""

    company_name: str = Field(min_length=2, max_length=120)
    industry: str | None = Field(default=None, max_length=100)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=2000)
    request_key: UUID = Field(default_factory=uuid4)


class CompanyApplicationResponse(BaseModel):
    """Company onboarding application visible to the applicant or Platform CEO."""

    id: UUID
    applicant: UUID
    applicant_email: str | None = None
    applicant_name: str | None = None
    requested_name: str
    industry: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    description: str | None = None
    request_key: UUID
    submitted_at: datetime
    state: ApplicationState
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    reason: str | None = None
    business_id: UUID | None = None
    company_lifecycle_state: Literal["activation_pending", "active", "suspended"] | None = None
    activation_expires_at: datetime | None = None
    activation_token: str | None = None


class CompanyApplicationDecisionRequest(BaseModel):
    """CEO approval or rejection decision on a pending company application."""

    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=1000)
    idempotency_key: UUID | None = None


class ActivationAcceptRequest(BaseModel):
    """Founder activation token submission to move a company to active."""

    token: str = Field(min_length=16, max_length=256)


class ActivationActionResponse(BaseModel):
    """Status returned when reissuing or revoking a company activation link."""

    business_id: UUID
    status: Literal["activation_pending", "revoked", "active"]
    expires_at: datetime | None = None
    activation_token: str | None = None
    message: str
