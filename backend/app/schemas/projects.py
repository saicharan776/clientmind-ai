from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ProjectState = Literal["proposed", "active", "rejected", "closed", "archived"]
TaskState = Literal[
    "proposed",
    "rejected",
    "pending",
    "assigned",
    "in_progress",
    "submitted",
    "changes_requested",
    "approved",
    "completed",
    "cancelled",
]
DecisionOutcome = Literal["approved", "changes_requested"]


class ProjectCreateRequest(BaseModel):
    client_id: UUID
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    due_at: datetime | None = None
    publish_to_client: bool = False


class ProjectDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=1000)


class ProjectUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    due_at: datetime | None = None
    state: Literal["active", "closed", "archived"] | None = None
    is_published_to_client: bool | None = None
    published_summary: str | None = Field(default=None, max_length=2000)


class ProjectStaffAssignRequest(BaseModel):
    user_id: UUID


class ProjectStaffResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    user_id: UUID
    full_name: str
    email: str
    staff_role: Literal["owner", "employee"]
    assigned_at: datetime
    ended_at: datetime | None = None


class MilestoneCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    due_at: datetime
    publish_to_client: bool = False


class MilestoneResponse(BaseModel):
    id: UUID
    business_id: UUID
    project_id: UUID
    title: str
    due_at: datetime
    published_at: datetime | None = None
    achieved_at: datetime | None = None


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    parent_id: UUID | None = None
    milestone_id: UUID | None = None
    assignee: UUID | None = None
    due_at: datetime | None = None
    publish_to_client: bool = False


class TaskProposalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    assignee: UUID | None = None
    reason: str | None = Field(default=None, max_length=1000)


class TaskAssignRequest(BaseModel):
    assignee: UUID


class TaskSubmitRequest(BaseModel):
    work_summary: str = Field(min_length=2, max_length=4000)


class TaskReviewRequest(BaseModel):
    outcome: DecisionOutcome
    reason: str | None = Field(default=None, max_length=2000)


class TaskSubmissionResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    task_id: UUID
    revision: int
    submitted_by: UUID
    submitted_at: datetime
    work_summary: str


class TaskDecisionResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    task_id: UUID
    revision: int
    submitted_by: UUID
    reviewer: UUID
    reviewed_at: datetime
    outcome: DecisionOutcome
    reason: str | None = None


class TaskResponse(BaseModel):
    id: UUID
    business_id: UUID
    project_id: UUID
    parent_id: UUID | None = None
    milestone_id: UUID | None = None
    author: UUID | None = None
    assignee: UUID | None = None
    title: str
    description: str | None = None
    due_at: datetime | None = None
    state: TaskState
    version: int
    revision: int
    review_outcome: DecisionOutcome | None = None
    completed_at: datetime | None = None
    published_at: datetime | None = None
    is_leaf: bool = True


class ProjectFeedbackRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=2000)


class ProjectFeedbackResponse(BaseModel):
    business_id: UUID
    project_id: UUID
    user_id: UUID
    client_id: UUID
    rating: int
    comment: str | None = None
    created_at: datetime


class ProjectResponse(BaseModel):
    id: UUID
    business_id: UUID
    client_id: UUID
    client_name: str | None = None
    title: str
    description: str | None = None
    state: ProjectState
    proposed_by: UUID | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    decision_reason: str | None = None
    due_at: datetime | None = None
    published_at: datetime | None = None
    published_summary: str | None = None
    version: int
    leaf_tasks_total: int = 0
    leaf_tasks_completed: int = 0
    progress_percent: int = 0


class ProjectDetailResponse(BaseModel):
    project: ProjectResponse
    staff: list[ProjectStaffResponse] = Field(default_factory=list)
    milestones: list[MilestoneResponse] = Field(default_factory=list)
    tasks: list[TaskResponse] = Field(default_factory=list)
    submissions: list[TaskSubmissionResponse] = Field(default_factory=list)
    decisions: list[TaskDecisionResponse] = Field(default_factory=list)
    feedback: list[ProjectFeedbackResponse] = Field(default_factory=list)
