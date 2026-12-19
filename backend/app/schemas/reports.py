from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class StaffPerformanceMetric(BaseModel):
    user_id: UUID
    full_name: str
    job: str | None = None
    open_tasks: int = 0
    overdue_tasks: int = 0
    undated_open_tasks: int = 0
    completed_tasks: int = 0
    on_time_rate: float | None = None
    first_pass_approval_rate: float | None = None


class CompanyReportResponse(BaseModel):
    business_id: UUID
    generated_at: datetime
    projects_total: int = 0
    projects_active: int = 0
    projects_published: int = 0
    tasks_total: int = 0
    tasks_completed: int = 0
    tasks_overdue: int = 0
    tasks_undated_open: int = 0
    on_time_rate: float | None = None
    first_pass_approval_rate: float | None = None
    review_rejection_rate: float | None = None
    client_satisfaction_avg: float | None = None
    client_feedback_count: int = 0
    staff_metrics: list[StaffPerformanceMetric] = Field(default_factory=list)


class EmployeeSelfReportResponse(BaseModel):
    user_id: UUID
    business_id: UUID
    generated_at: datetime
    assigned_projects_count: int = 0
    open_tasks: int = 0
    overdue_tasks: int = 0
    undated_open_tasks: int = 0
    completed_tasks: int = 0
    on_time_rate: float | None = None
    first_pass_approval_rate: float | None = None


class ClientPublishedReportResponse(BaseModel):
    business_id: UUID
    client_id: UUID
    generated_at: datetime
    published_projects: list[dict[str, Any]] = Field(default_factory=list)
    published_milestones_total: int = 0
    published_milestones_achieved: int = 0
    submitted_ratings_count: int = 0
