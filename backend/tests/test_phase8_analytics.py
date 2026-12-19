from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_auth_gateway, get_optional_hindsight_gateway, get_workspace_repo
from app.core.config import Settings, get_settings
from app.main import app
from tests.fakes import (
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    mint_test_jwt,
    register_and_approve_workspace,
)


@pytest.fixture()
def analytics_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="service-test-key",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_gateway] = lambda: auth
    app.dependency_overrides[get_workspace_repo] = lambda: repo
    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: None

    with TestClient(app) as client:
        yield client, auth, repo

    app.dependency_overrides.clear()


def _invite(client: TestClient, auth: InMemoryAuthGateway, headers: dict[str, str], email: str, name: str, role: str, **kw):
    uid = auth.seed_user(email, "Password123!", name)
    tok = mint_test_jwt(uid, email, name)
    res = client.post("/api/v1/businesses/current/invitations", headers=headers, json={"email": email, "role": role, **kw})
    assert res.status_code == 201
    acc = client.post("/api/v1/businesses/invitations/accept", headers={"Authorization": f"Bearer {tok}"}, json={"token": res.json()["invite_token"]})
    assert acc.status_code == 200
    return uid, tok


def test_event_derived_analytics_undated_handling_and_role_isolation(analytics_env) -> None:
    client, auth, repo = analytics_env
    founder = register_and_approve_workspace(
        client, auth, repo, email="owner@rep.io", password="Password123!", full_name="Owner Rep", business_name="Rep Co"
    )
    biz_id = founder["workspace"]["business_id"]
    owner_h = {"Authorization": f"Bearer {founder['access_token']}", "X-Business-Id": biz_id}

    # Empty metrics -> zero counts & None rates (never fabricated percentages!)
    empty = client.get("/api/v1/reports/company", headers=owner_h).json()
    assert empty["tasks_total"] == 0
    assert empty["on_time_rate"] is None
    assert empty["first_pass_approval_rate"] is None
    assert empty["client_satisfaction_avg"] is None

    cid = client.post("/api/v1/clients", headers=owner_h, json={"name": "Metrics Client"}).json()["id"]
    emp_uid, emp_tok = _invite(client, auth, owner_h, "emp@rep.io", "Metric Dev", "employee", specialty="developer")
    _, cli_tok = _invite(client, auth, owner_h, "cli@rep.io", "Client Viewer", "client", client_id=cid)
    emp_h = {"Authorization": f"Bearer {emp_tok}", "X-Business-Id": biz_id}
    cli_h = {"Authorization": f"Bearer {cli_tok}", "X-Business-Id": biz_id}

    pid = client.post(
        "/api/v1/projects",
        headers=owner_h,
        json={"client_id": cid, "title": "Delivery Analytics", "publish_to_client": True},
    ).json()["id"]
    client.post(f"/api/v1/projects/{pid}/staff", headers=owner_h, json={"user_id": str(emp_uid)})

    now = datetime.now(timezone.utc)
    # 1 task on-time (approved rev 1), 1 task overdue, 1 open undated task
    t_ontime = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_h,
        json={"title": "On-time Task", "assignee": str(emp_uid), "due_at": (now + timedelta(days=5)).isoformat()},
    ).json()
    client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_h,
        json={"title": "Overdue Task", "assignee": str(emp_uid), "due_at": (now - timedelta(days=2)).isoformat()},
    )
    client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_h,
        json={"title": "Undated Backlog Task", "assignee": str(emp_uid)},
    )

    client.post(f"/api/v1/projects/{pid}/tasks/{t_ontime['id']}/submit", headers=emp_h, json={"work_summary": "Done early"})
    client.post(f"/api/v1/projects/{pid}/tasks/{t_ontime['id']}/review", headers=owner_h, json={"outcome": "approved"})
    client.post(f"/api/v1/projects/{pid}/tasks/{t_ontime['id']}/complete", headers=emp_h)

    client.post(f"/api/v1/projects/{pid}/feedback", headers=cli_h, json={"rating": 4, "comment": "Good"})

    rep = client.get("/api/v1/reports/company", headers=owner_h).json()
    assert rep["tasks_total"] == 3
    assert rep["tasks_completed"] == 1
    assert rep["tasks_overdue"] == 1
    assert rep["tasks_undated_open"] == 1
    assert rep["on_time_rate"] == 100.0
    assert rep["first_pass_approval_rate"] == 100.0
    assert rep["review_rejection_rate"] == 0.0
    assert rep["client_satisfaction_avg"] == 4.0

    # Export CSV & JSON cleanly
    csv_res = client.get("/api/v1/reports/export?format=csv", headers=owner_h)
    assert csv_res.status_code == 200
    assert "Metric Dev" in csv_res.text

    # Employee sees ONLY personal report -> blocked from /reports/company & /reports/export (403)
    assert client.get("/api/v1/reports/company", headers=emp_h).status_code == 403
    assert client.get("/api/v1/reports/export", headers=emp_h).status_code == 403
    my_rep = client.get("/api/v1/reports/me", headers=emp_h).json()
    assert my_rep["completed_tasks"] == 1
    assert my_rep["tasks_overdue" if "tasks_overdue" in my_rep else "overdue_tasks"] == 1
    assert my_rep["undated_open_tasks"] == 1

    # Client sees ONLY published report -> blocked from /reports/company and /reports/me (403)
    assert client.get("/api/v1/reports/company", headers=cli_h).status_code == 403
    assert client.get("/api/v1/reports/me", headers=cli_h).status_code == 403
    cli_rep = client.get("/api/v1/reports/client", headers=cli_h).json()
    assert len(cli_rep["published_projects"]) == 1
    assert cli_rep["submitted_ratings_count"] == 1
