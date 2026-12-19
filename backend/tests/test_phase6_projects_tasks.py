from datetime import datetime, timedelta, timezone
from uuid import uuid4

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
def proj_env():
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


def _invite_user(client: TestClient, auth: InMemoryAuthGateway, headers: dict[str, str], email: str, name: str, role: str, **kw):
    uid = auth.seed_user(email, "Password123!", name)
    tok = mint_test_jwt(uid, email, name)
    res = client.post("/api/v1/businesses/current/invitations", headers=headers, json={"email": email, "role": role, **kw})
    assert res.status_code == 201, res.text
    acc = client.post("/api/v1/businesses/invitations/accept", headers={"Authorization": f"Bearer {tok}"}, json={"token": res.json()["invite_token"]})
    assert acc.status_code == 200, acc.text
    return uid, tok


def test_project_proposals_leaf_progress_and_mandatory_review_lifecycle(proj_env) -> None:
    client, auth, repo = proj_env
    founder = register_and_approve_workspace(
        client,
        auth,
        repo,
        email="owner@proj.io",
        password="Password123!",
        full_name="Owner Proj",
        business_name="Proj Works",
    )
    biz_id = founder["workspace"]["business_id"]
    owner_headers = {"Authorization": f"Bearer {founder['access_token']}", "X-Business-Id": biz_id}

    c_res = client.post("/api/v1/clients", headers=owner_headers, json={"name": "Contoso", "company_name": "Contoso Ltd"})
    client_id = c_res.json()["id"]

    emp_uid, emp_tok = _invite_user(client, auth, owner_headers, "emp@proj.io", "Dev Employee", "employee", specialty="developer")
    emp_headers = {"Authorization": f"Bearer {emp_tok}", "X-Business-Id": biz_id}

    # Unassigned employee cannot propose a project for an unassigned client
    unassigned_prop = client.post(
        "/api/v1/projects",
        headers=emp_headers,
        json={"client_id": client_id, "title": "Unauthorized Proposal"},
    )
    assert unassigned_prop.status_code == 403

    # Assign employee to client -> proposal succeeds in 'proposed' state
    client.post("/api/v1/businesses/current/assignments", headers=owner_headers, json={"client_id": client_id, "user_id": str(emp_uid)})
    prop = client.post(
        "/api/v1/projects",
        headers=emp_headers,
        json={"client_id": client_id, "title": "Website Redesign", "description": "Revamp portal"},
    )
    assert prop.status_code == 201, prop.text
    pid = prop.json()["id"]
    assert prop.json()["state"] == "proposed"

    # Employee cannot approve their own proposal
    assert client.post(f"/api/v1/projects/{pid}/decision", headers=emp_headers, json={"decision": "approve"}).status_code == 403

    # Owner approves project -> active & employee auto-enrolled in project_staff
    dec = client.post(f"/api/v1/projects/{pid}/decision", headers=owner_headers, json={"decision": "approve"})
    assert dec.status_code == 200
    assert dec.json()["state"] == "active"

    # Owner adds milestone and a second project for cross-project boundary test
    ms = client.post(
        f"/api/v1/projects/{pid}/milestones",
        headers=owner_headers,
        json={"title": "Beta Launch", "due_at": (datetime.now(timezone.utc) + timedelta(days=14)).isoformat(), "publish_to_client": True},
    )
    assert ms.status_code == 201
    other_proj = client.post("/api/v1/projects", headers=owner_headers, json={"client_id": client_id, "title": "Mobile App"}).json()
    other_task = client.post(f"/api/v1/projects/{other_proj['id']}/tasks", headers=owner_headers, json={"title": "Other Task"}).json()

    # Cross-project parent_id rejected (400)
    bad_sub = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_headers,
        json={"title": "Bad Subtask", "parent_id": other_task["id"]},
    )
    assert bad_sub.status_code == 400

    # Create 1 parent task + 2 leaf subtasks assigned to emp_uid
    parent = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_headers,
        json={"title": "Frontend Architecture", "milestone_id": ms.json()["id"]},
    ).json()
    leaf1 = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_headers,
        json={"title": "Header Component", "parent_id": parent["id"], "assignee": str(emp_uid)},
    ).json()
    leaf2 = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_headers,
        json={"title": "Footer Component", "parent_id": parent["id"], "assignee": str(emp_uid)},
    ).json()

    # Employee proposes a task -> enters 'proposed' (not active yet) -> owner approves
    emp_task = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=emp_headers,
        json={"title": "Accessibility Audit"},
    )
    assert emp_task.status_code == 201
    assert emp_task.json()["state"] == "proposed"
    client.post(
        f"/api/v1/projects/{pid}/tasks/{emp_task.json()['id']}/proposal-decision",
        headers=owner_headers,
        json={"decision": "reject", "reason": "Handled in Phase 2"},
    )

    # Employee CANNOT complete leaf1 without review (409)
    client.post(f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/start", headers=emp_headers)
    assert client.post(f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/complete", headers=emp_headers).status_code == 409

    # Employee submits rev 1
    sub1 = client.post(
        f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/submit",
        headers=emp_headers,
        json={"work_summary": "Initial header implementation"},
    )
    assert sub1.status_code == 200
    assert sub1.json()["state"] == "submitted"
    assert sub1.json()["revision"] == 1

    # Submitter cannot review their own work even when holding review capability (tested on other_proj where owner is staff)
    owner_task = client.post(
        f"/api/v1/projects/{other_proj['id']}/tasks",
        headers=owner_headers,
        json={"title": "Owner Task", "assignee": founder["user"]["id"]},
    ).json()
    client.post(f"/api/v1/projects/{other_proj['id']}/tasks/{owner_task['id']}/submit", headers=owner_headers, json={"work_summary": "Self work"})
    self_rev = client.post(
        f"/api/v1/projects/{other_proj['id']}/tasks/{owner_task['id']}/review",
        headers=owner_headers,
        json={"outcome": "approved"},
    )
    assert self_rev.status_code == 403

    # Reviewer requests changes on leaf1 without reason -> 422; with reason -> changes_requested
    assert client.post(
        f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/review",
        headers=owner_headers,
        json={"outcome": "changes_requested"},
    ).status_code == 422
    req_changes = client.post(
        f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/review",
        headers=owner_headers,
        json={"outcome": "changes_requested", "reason": "Add mobile menu toggle"},
    )
    assert req_changes.status_code == 200
    assert req_changes.json()["state"] == "changes_requested"

    # Duplicate review of same revision fails (409)
    assert client.post(
        f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/review",
        headers=owner_headers,
        json={"outcome": "approved"},
    ).status_code == 409

    # Employee resubmits revision 2 -> reviewer approves -> employee completes!
    sub2 = client.post(
        f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/submit",
        headers=emp_headers,
        json={"work_summary": "Added responsive mobile toggle"},
    )
    assert sub2.json()["revision"] == 2
    app_res = client.post(
        f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/review",
        headers=owner_headers,
        json={"outcome": "approved", "reason": "Looks good"},
    )
    assert app_res.json()["state"] == "approved"
    comp1 = client.post(f"/api/v1/projects/{pid}/tasks/{leaf1['id']}/complete", headers=emp_headers)
    assert comp1.status_code == 200
    assert comp1.json()["state"] == "completed"

    # Leaf-only derived progress: 1 of 2 leaf subtasks completed = 50% (parent excluded!)
    detail = client.get(f"/api/v1/projects/{pid}", headers=owner_headers).json()
    assert detail["project"]["leaf_tasks_total"] == 2
    assert detail["project"]["leaf_tasks_completed"] == 1
    assert detail["project"]["progress_percent"] == 50

    # Complete leaf2 -> 100% progress
    client.post(f"/api/v1/projects/{pid}/tasks/{leaf2['id']}/submit", headers=emp_headers, json={"work_summary": "Footer done"})
    client.post(f"/api/v1/projects/{pid}/tasks/{leaf2['id']}/review", headers=owner_headers, json={"outcome": "approved"})
    client.post(f"/api/v1/projects/{pid}/tasks/{leaf2['id']}/complete", headers=emp_headers)
    detail2 = client.get(f"/api/v1/projects/{pid}", headers=owner_headers).json()
    assert detail2["project"]["progress_percent"] == 100

    # Publish project to Client Portal & test Client rating/isolation
    _, cli_tok = _invite_user(client, auth, owner_headers, "portal@contoso.io", "Contoso Client", "client", client_id=client_id)
    cli_headers = {"Authorization": f"Bearer {cli_tok}", "X-Business-Id": biz_id}
    # Unpublished project hidden from client (403)
    assert client.get(f"/api/v1/projects/{pid}", headers=cli_headers).status_code == 403
    # Publish project
    pub = client.patch(
        f"/api/v1/projects/{pid}",
        headers=owner_headers,
        json={"is_published_to_client": True, "published_summary": "MVP launched cleanly"},
    )
    assert pub.status_code == 200
    c_proj = client.get(f"/api/v1/projects/{pid}", headers=cli_headers)
    assert c_proj.status_code == 200
    assert c_proj.json()["submissions"] == []
    assert c_proj.json()["decisions"] == []
    assert len(c_proj.json()["milestones"]) == 1

    # Client submits project feedback rating 5
    fb = client.post(
        f"/api/v1/projects/{pid}/feedback",
        headers=cli_headers,
        json={"rating": 5, "comment": "Smooth launch"},
    )
    assert fb.status_code == 201
    assert fb.json()["rating"] == 5
