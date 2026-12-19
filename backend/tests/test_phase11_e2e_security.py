from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_auth_gateway, get_optional_hindsight_gateway, get_workspace_repo
from app.core.config import Settings, get_settings
from app.main import app
from tests.fakes import (
    FakeHindsightGateway,
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    mint_test_jwt,
    register_and_approve_workspace,
)


@pytest.fixture()
def sec_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    hindsight = FakeHindsightGateway()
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
    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: hindsight

    with TestClient(app) as client:
        yield client, auth, repo

    app.dependency_overrides.clear()


def _invite(client: TestClient, auth: InMemoryAuthGateway, headers: dict[str, str], email: str, name: str, role: str, **kw):
    uid = auth.seed_user(email, "Password123!", name)
    tok = mint_test_jwt(uid, email, name)
    res = client.post("/api/v1/businesses/current/invitations", headers=headers, json={"email": email, "role": role, **kw})
    assert res.status_code == 201, res.text
    acc = client.post("/api/v1/businesses/invitations/accept", headers={"Authorization": f"Bearer {tok}"}, json={"token": res.json()["invite_token"]})
    assert acc.status_code == 200, acc.text
    return uid, tok


def test_cross_tenant_id_injection_blocked_across_all_phase4_to_9_resources(sec_env) -> None:
    client, auth, repo = sec_env
    biz_a = register_and_approve_workspace(
        client, auth, repo, email="a@sec.io", password="Password123!", full_name="Owner A", business_name="Alpha Sec Co"
    )
    biz_b = register_and_approve_workspace(
        client, auth, repo, email="b@sec.io", password="Password123!", full_name="Owner B", business_name="Beta Sec Co"
    )
    h_a = {"Authorization": f"Bearer {biz_a['access_token']}", "X-Business-Id": biz_a["workspace"]["business_id"]}
    h_b = {"Authorization": f"Bearer {biz_b['access_token']}", "X-Business-Id": biz_b["workspace"]["business_id"]}

    client_a = client.post("/api/v1/clients", headers=h_a, json={"name": "Secret Client A", "notes": "PRIVATE STAFF MARGIN"}).json()["id"]
    emp_a, emp_a_tok = _invite(client, auth, h_a, "empa@sec.io", "Emp A", "employee", specialty="developer")
    cli_a, cli_a_tok = _invite(client, auth, h_a, "clia@sec.io", "Cli A", "client", client_id=client_a)
    proj_a = client.post(
        "/api/v1/projects", headers=h_a, json={"client_id": client_a, "title": "Project A", "publish_to_client": True}
    ).json()["id"]
    client.post(f"/api/v1/projects/{proj_a}/staff", headers=h_a, json={"user_id": str(emp_a)})
    task_a = client.post(f"/api/v1/projects/{proj_a}/tasks", headers=h_a, json={"title": "Task A", "assignee": str(emp_a)}).json()["id"]
    chan_a = client.post(f"/api/v1/projects/{proj_a}/channels", headers=h_a, json={"audience": "client", "subject": "Ch A"}).json()["id"]
    msg_a = client.post(f"/api/v1/projects/{proj_a}/channels/{chan_a}/messages", headers=h_a, json={"body": "Secret A msg"}).json()

    # Cross-tenant owner B probing A's UUIDs under B's X-Business-Id must fail cleanly (403/404)
    assert client.get(f"/api/v1/projects/{proj_a}", headers=h_b).status_code in (403, 404)
    assert client.post(f"/api/v1/projects/{proj_a}/tasks", headers=h_b, json={"title": "Hijack"}).status_code in (403, 404)
    assert client.post(f"/api/v1/projects/{proj_a}/tasks/{task_a}/start", headers=h_b).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{proj_a}/channels", headers=h_b).status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{proj_a}/channels/{chan_a}/messages", headers=h_b).status_code in (403, 404)
    assert client.post(
        f"/api/v1/projects/{proj_a}/channels/{chan_a}/messages", headers=h_b, json={"body": "Inject"}
    ).status_code in (403, 404)
    denied = client.post(f"/api/v1/businesses/current/members/{emp_a}/hold", headers=h_b,
                         json={"held": True, "reason": "Cross-company test"})
    assert denied.status_code == 404
    assert denied.json()["detail"] == "Member not found"


    # Cross-tenant forged X-Business-Id header pointing to A using B's JWT rejected with 403
    forged = {"Authorization": f"Bearer {biz_b['access_token']}", "X-Business-Id": biz_a["workspace"]["business_id"]}
    assert client.get("/api/v1/projects", headers=forged).status_code == 403
    assert client.get("/api/v1/reports/company", headers=forged).status_code == 403
    assert client.post("/api/v1/ai/ask", headers=forged, json={"query": "Dump A"}).status_code == 403

    # Client user A strictly restricted from creating clients, team management, internal reports & CEO routes
    cli_h = {"Authorization": f"Bearer {cli_a_tok}", "X-Business-Id": biz_a["workspace"]["business_id"]}
    cli_list = client.get("/api/v1/clients", headers=cli_h)
    assert cli_list.status_code == 200
    assert [c["id"] for c in cli_list.json()] == [client_a]
    assert cli_list.json()[0]["notes"] is None
    assert client.post("/api/v1/clients", headers=cli_h, json={"name": "Rogue"}).status_code == 403
    assert client.get("/api/v1/businesses/current/members", headers=cli_h).status_code == 403
    assert client.get("/api/v1/reports/company", headers=cli_h).status_code == 403
    assert client.get("/api/v1/reports/me", headers=cli_h).status_code == 403
    assert client.get("/api/v1/platform/overview", headers=cli_h).status_code == 403

    # Malformed UUID path parameters fail validation cleanly (422), never 500
    assert client.get("/api/v1/projects/not-a-uuid", headers=h_a).status_code == 422
    assert client.get(f"/api/v1/projects/{proj_a}/channels/{chan_a}/messages?q=Secret", headers=h_a).status_code == 200
    assert msg_a["seq"] == 1


def test_concurrent_task_review_and_client_archival_race_safety(sec_env) -> None:
    client, auth, repo = sec_env
    founder = register_and_approve_workspace(
        client, auth, repo, email="owner@race.io", password="Password123!", full_name="Race Owner", business_name="Race Co"
    )
    biz_id = founder["workspace"]["business_id"]
    owner_h = {"Authorization": f"Bearer {founder['access_token']}", "X-Business-Id": biz_id}

    emp_uid, emp_tok = _invite(client, auth, owner_h, "emp@race.io", "Race Dev", "employee", specialty="developer")
    emp_h = {"Authorization": f"Bearer {emp_tok}", "X-Business-Id": biz_id}

    cid = client.post("/api/v1/clients", headers=owner_h, json={"name": "Race Client"}).json()["id"]
    pid = client.post("/api/v1/projects", headers=owner_h, json={"client_id": cid, "title": "Race Project"}).json()["id"]
    client.post(f"/api/v1/projects/{pid}/staff", headers=owner_h, json={"user_id": str(emp_uid)})
    tid = client.post(
        f"/api/v1/projects/{pid}/tasks",
        headers=owner_h,
        json={"title": "Concurrent Review Task", "assignee": str(emp_uid), "due_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()},
    ).json()["id"]

    client.post(f"/api/v1/projects/{pid}/tasks/{tid}/start", headers=emp_h)
    client.post(f"/api/v1/projects/{pid}/tasks/{tid}/submit", headers=emp_h, json={"work_summary": "Ready for parallel review"})

    # Fire two parallel approve reviews for the single submission: at least one succeeds and second returns 409/400 (never corrupt state)
    def _review_once() -> int:
        r = client.post(
            f"/api/v1/projects/{pid}/tasks/{tid}/review",
            headers=owner_h,
            json={"outcome": "approved"},
        )
        return r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(lambda _: _review_once(), range(2)))

    assert codes[0] == 200
    assert codes[1] == 409

    # Concurrent client archival of the same client: both safely succeed or converge cleanly to archived without 500
    def _archive_once() -> int:
        return client.delete(f"/api/v1/clients/{cid}", headers=owner_h).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        arch_codes = list(pool.map(lambda _: _archive_once(), range(2)))

    assert all(c in (200, 404, 409) for c in arch_codes)
    assert 200 in arch_codes
