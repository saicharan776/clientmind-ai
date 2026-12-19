from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import (
    get_workspace_context,
    get_workspace_repo,
    require_capability,
    require_roles,
)
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.projects import (
    MilestoneCreateRequest,
    MilestoneResponse,
    ProjectCreateRequest,
    ProjectDecisionRequest,
    ProjectDetailResponse,
    ProjectFeedbackRequest,
    ProjectFeedbackResponse,
    ProjectResponse,
    ProjectStaffAssignRequest,
    ProjectStaffResponse,
    ProjectUpdateRequest,
    TaskAssignRequest,
    TaskCreateRequest,
    TaskProposalDecisionRequest,
    TaskResponse,
    TaskReviewRequest,
    TaskSubmitRequest,
)

router = APIRouter(prefix="/projects", tags=["Projects & Tasks"])


def _check_publication(ctx: WorkspaceContext, requested: bool) -> None:
    if requested and ctx.role != "owner" and "publish" not in ctx.capabilities:
        raise HTTPException(status_code=403, detail="Publishing requires the publish capability")


@router.get("", response_model=list[ProjectResponse], summary="List role-scoped projects")
async def list_projects(
    ctx: WorkspaceContext = Depends(
        require_capability("projects", allow_employee=True, allow_client=True)
    ),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> list[ProjectResponse]:
    """Return business-scoped projects visible to the caller's role or assignments."""
    return repo.list_projects(ctx)


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an active project (admin) or propose a project (employee)",
)
async def create_project(
    payload: ProjectCreateRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects", allow_employee=True)),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ProjectResponse:
    """Create or propose a project scoped to a client inside the company."""
    _check_publication(ctx, payload.publish_to_client)
    return repo.create_project(ctx, payload, uuid4())


@router.post(
    "/{project_id}/decision",
    response_model=ProjectResponse,
    summary="Accept or reject an employee-proposed project",
)
async def decide_project(
    project_id: UUID,
    payload: ProjectDecisionRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ProjectResponse:
    """Approve or reject a proposed project (Company Admin with projects capability)."""
    return repo.decide_project(ctx, project_id, payload.decision, payload.reason, uuid4())


@router.patch(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Update project status, summary, or client publication",
)
async def update_project(
    project_id: UUID,
    payload: ProjectUpdateRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ProjectResponse:
    """Update project fields and client publication controls."""
    _check_publication(ctx, payload.is_published_to_client is not None or payload.published_summary is not None)
    return repo.update_project(ctx, project_id, payload, uuid4())


@router.get(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    summary="Get full role-scoped project details",
)
async def get_project_detail(
    project_id: UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ProjectDetailResponse:
    """Return role-filtered project tree, milestones, tasks, submissions, and decisions."""
    return repo.get_project_detail(ctx, project_id)


@router.post(
    "/{project_id}/staff",
    response_model=ProjectStaffResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign company staff onto a project",
)
async def assign_project_staff(
    project_id: UUID,
    payload: ProjectStaffAssignRequest,
    ctx: WorkspaceContext = Depends(require_capability("assign")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ProjectStaffResponse:
    """Enroll an active staff member onto project_staff."""
    return repo.assign_project_staff(ctx, project_id, payload.user_id, uuid4())


@router.delete(
    "/{project_id}/staff/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove staff member from a project",
)
async def remove_project_staff(
    project_id: UUID,
    user_id: UUID,
    ctx: WorkspaceContext = Depends(require_capability("assign")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> None:
    """End active project staff assignment cleanly."""
    removed = repo.remove_project_staff(ctx, project_id, user_id, uuid4())
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active project staff member not found")


@router.post(
    "/{project_id}/milestones",
    response_model=MilestoneResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add milestone to a project",
)
async def create_milestone(
    project_id: UUID,
    payload: MilestoneCreateRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> MilestoneResponse:
    """Add a deadline milestone to an active project."""
    _check_publication(ctx, payload.publish_to_client)
    return repo.create_milestone(ctx, project_id, payload, uuid4())


@router.post(
    "/{project_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a task or subtask (admin) or propose one (employee)",
)
async def create_task(
    project_id: UUID,
    payload: TaskCreateRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects", allow_employee=True)),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Create a task/subtask inside an active project with parent & milestone validation."""
    _check_publication(ctx, payload.publish_to_client)
    if payload.assignee and ctx.role != "owner" and "assign" not in ctx.capabilities:
        raise HTTPException(status_code=403, detail="Assignment requires the assign capability")
    return repo.create_task(ctx, project_id, payload, uuid4())


@router.post(
    "/{project_id}/tasks/{task_id}/proposal-decision",
    response_model=TaskResponse,
    summary="Approve or reject a proposed task",
)
async def decide_task_proposal(
    project_id: UUID,
    task_id: UUID,
    payload: TaskProposalDecisionRequest,
    ctx: WorkspaceContext = Depends(require_capability("projects")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Approve (to pending/assigned) or reject an employee-proposed task."""
    return repo.decide_task_proposal(
        ctx, project_id, task_id, payload.decision, payload.assignee, payload.reason, uuid4()
    )


@router.post(
    "/{project_id}/tasks/{task_id}/assign",
    response_model=TaskResponse,
    summary="Assign a task to an enrolled project staff member",
)
async def assign_task(
    project_id: UUID,
    task_id: UUID,
    payload: TaskAssignRequest,
    ctx: WorkspaceContext = Depends(require_capability("assign")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Assign a task to a staff member enrolled in project_staff."""
    return repo.assign_task(ctx, project_id, task_id, payload.assignee, uuid4())


@router.post(
    "/{project_id}/tasks/{task_id}/start",
    response_model=TaskResponse,
    summary="Start work on an assigned task",
)
async def start_task(
    project_id: UUID,
    task_id: UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Move an assigned task to in_progress (assignee only)."""
    return repo.start_task(ctx, project_id, task_id, uuid4())


@router.post(
    "/{project_id}/tasks/{task_id}/submit",
    response_model=TaskResponse,
    summary="Submit completed work for mandatory admin review",
)
async def submit_task(
    project_id: UUID,
    task_id: UUID,
    payload: TaskSubmitRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Record a revisioned task submission and move task to submitted."""
    return repo.submit_task(ctx, project_id, task_id, payload.work_summary, uuid4())


@router.post(
    "/{project_id}/tasks/{task_id}/review",
    response_model=TaskResponse,
    summary="Approve or request changes on a submitted task revision",
)
async def review_task(
    project_id: UUID,
    task_id: UUID,
    payload: TaskReviewRequest,
    ctx: WorkspaceContext = Depends(require_capability("review")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Mandatorily review a submitted revision (self-review & duplicate review forbidden)."""
    return repo.review_task(ctx, project_id, task_id, payload.outcome, payload.reason, uuid4())


@router.post(
    "/{project_id}/tasks/{task_id}/complete",
    response_model=TaskResponse,
    summary="Mark an approved task completed",
)
async def complete_task(
    project_id: UUID,
    task_id: UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> TaskResponse:
    """Finalize an approved task as completed (blocks unapproved bypasses)."""
    return repo.complete_task(ctx, project_id, task_id, uuid4())


@router.post(
    "/{project_id}/feedback",
    response_model=ProjectFeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit Client Portal rating and feedback for a published project",
)
async def submit_project_feedback(
    project_id: UUID,
    payload: ProjectFeedbackRequest,
    ctx: WorkspaceContext = Depends(require_roles("client")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ProjectFeedbackResponse:
    """Record client rating (1-5) and feedback strictly for a published project."""
    return repo.submit_project_feedback(ctx, project_id, payload.rating, payload.comment, uuid4())


@router.post("/{project_id}/memory/{interaction_id}", status_code=202)
def link_project_memory(
    project_id: UUID,
    interaction_id: UUID,
    ctx: WorkspaceContext = Depends(require_capability("ai")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
):
    """Index an existing authorized interaction without broadening its audience."""
    detail = repo.get_project_detail(ctx, project_id)
    cid = detail.project.client_id
    if repo.get_client_for_context(ctx, cid) is None:
        raise HTTPException(403, "Client access required")
    scope = dict(business_id=str(ctx.business_id), client_id=str(cid))
    rows = repo._db.table("interactions").select("id,is_shared_with_client").match(
        scope).eq("id", str(interaction_id)).execute().data
    if not rows:
        raise HTTPException(404, "Interaction not found")
    from postgrest.exceptions import APIError
    try:
        repo._db.table("project_memory").insert({
            **scope, "project_id": str(project_id), "interaction_id": str(interaction_id),
            "audience": "client" if rows[0]["is_shared_with_client"] and detail.project.published_at else "internal",
        }).execute()
    except APIError as exc:
        if exc.code == "23505":
            raise HTTPException(409, "Interaction already linked") from exc
        raise
    return {"status": "queued"}
