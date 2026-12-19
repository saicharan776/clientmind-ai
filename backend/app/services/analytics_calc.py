from datetime import datetime, timezone
from typing import Any


def _to_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def compute_task_and_review_rates(
    tasks: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute exact delivery & review metrics from persisted tasks and revision decisions.

    Open tasks without a due_at are counted explicitly in `undated_open_tasks`
    and never coerced into overdue or on-time buckets. Rates return None when their
    denominator is 0 (no fabricated scores).
    """
    ref_now = now or datetime.now(timezone.utc)
    active_tasks = [t for t in tasks if t.get("state") not in {"rejected", "cancelled"}]
    completed = [t for t in active_tasks if t.get("state") == "completed"]
    open_tasks = [t for t in active_tasks if t.get("state") != "completed"]

    overdue = 0
    undated_open = 0
    for t in open_tasks:
        due = _to_dt(t.get("due_at"))
        if due is None:
            undated_open += 1
        elif due < ref_now:
            overdue += 1

    completed_with_due = 0
    completed_on_time = 0
    for t in completed:
        due = _to_dt(t.get("due_at"))
        comp = _to_dt(t.get("completed_at"))
        if due is not None and comp is not None:
            completed_with_due += 1
            if comp <= due:
                completed_on_time += 1

    on_time_rate = (
        round((completed_on_time / completed_with_due) * 100.0, 2)
        if completed_with_due > 0
        else None
    )

    rev1_decisions = [d for d in decisions if int(d.get("revision") or 0) == 1]
    rev1_approved = sum(1 for d in rev1_decisions if d.get("outcome") == "approved")
    first_pass_rate = (
        round((rev1_approved / len(rev1_decisions)) * 100.0, 2)
        if rev1_decisions
        else None
    )

    rejected_decisions = sum(1 for d in decisions if d.get("outcome") == "changes_requested")
    rejection_rate = (
        round((rejected_decisions / len(decisions)) * 100.0, 2)
        if decisions
        else None
    )

    return {
        "tasks_total": len(active_tasks),
        "open_tasks": len(open_tasks),
        "tasks_completed": len(completed),
        "tasks_overdue": overdue,
        "tasks_undated_open": undated_open,
        "on_time_rate": on_time_rate,
        "first_pass_approval_rate": first_pass_rate,
        "review_rejection_rate": rejection_rate,
    }
