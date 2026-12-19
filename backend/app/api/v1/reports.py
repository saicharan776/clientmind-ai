import csv
from io import StringIO
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import get_workspace_repo, require_capability, require_roles
from app.database.repository import WorkspaceRepository
from app.schemas.auth import WorkspaceContext
from app.schemas.reports import (
    ClientPublishedReportResponse,
    CompanyReportResponse,
    EmployeeSelfReportResponse,
)

router = APIRouter(prefix="/reports", tags=["Analytics & Reports"])


@router.get(
    "/company",
    response_model=CompanyReportResponse,
    summary="Company delivery, review quality, and staff workload report",
)
async def get_company_report(
    ctx: WorkspaceContext = Depends(require_capability("reports")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> CompanyReportResponse:
    """Compute exact business metrics from persisted tasks, decisions, and feedback."""
    return repo.get_company_report(ctx)


@router.get(
    "/me",
    response_model=EmployeeSelfReportResponse,
    summary="Personal delivery and review metrics for authenticated staff member",
)
async def get_my_report(
    ctx: WorkspaceContext = Depends(require_roles("owner", "employee")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> EmployeeSelfReportResponse:
    """Return caller-scoped personal performance metrics without exposing peer metrics."""
    return repo.get_employee_self_report(ctx)


@router.get(
    "/client",
    response_model=ClientPublishedReportResponse,
    summary="Published project progress report for authenticated Client Portal user",
)
async def get_client_report(
    ctx: WorkspaceContext = Depends(require_roles("client")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> ClientPublishedReportResponse:
    """Return strictly published client metrics without internal staff workload or rejections."""
    return repo.get_client_published_report(ctx)


@router.get(
    "/export",
    summary="Export authorized company report as CSV or JSON",
)
async def export_company_report(
    fmt: Literal["csv", "json"] = Query(default="csv", alias="format"),
    ctx: WorkspaceContext = Depends(require_capability("reports")),
    repo: WorkspaceRepository = Depends(get_workspace_repo),
) -> Response:
    """Export event-derived company performance metrics in CSV or JSON."""
    report = repo.get_company_report(ctx)
    if fmt == "json":
        return Response(
            content=report.model_dump_json(indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="company-analytics.json"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "user_id",
            "full_name",
            "job",
            "open_tasks",
            "overdue_tasks",
            "undated_open_tasks",
            "completed_tasks",
            "on_time_rate",
            "first_pass_approval_rate",
        ]
    )
    for row in report.staff_metrics:
        writer.writerow(
            [
                str(row.user_id),
                row.full_name,
                row.job or "",
                row.open_tasks,
                row.overdue_tasks,
                row.undated_open_tasks,
                row.completed_tasks,
                "" if row.on_time_rate is None else f"{row.on_time_rate:.2f}",
                ""
                if row.first_pass_approval_rate is None
                else f"{row.first_pass_approval_rate:.2f}",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="company-analytics.csv"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
