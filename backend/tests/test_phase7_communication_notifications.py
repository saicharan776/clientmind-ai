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
def comm_env():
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


def test_audience_isolation_attachments_change_requests_and_notifications(comm_env) -> None:
    client, auth, repo = comm_env
    founder = register_and_approve_workspace(
        client, auth, repo, email="owner@comm.io", password="Password123!", full_name="Comm Owner", business_name="Comm Co"
    )
    biz_id = founder["workspace"]["business_id"]
    owner_h = {"Authorization": f"Bearer {founder['access_token']}", "X-Business-Id": biz_id}

    cid = client.post("/api/v1/clients", headers=owner_h, json={"name": "Initech"}).json()["id"]
    emp_uid, emp_tok = _invite(client, auth, owner_h, "emp@comm.io", "Staff Member", "employee", specialty="developer")
    _, cli_tok = _invite(client, auth, owner_h, "cli@comm.io", "Client User", "client", client_id=cid)
    emp_h = {"Authorization": f"Bearer {emp_tok}", "X-Business-Id": biz_id}
    cli_h = {"Authorization": f"Bearer {cli_tok}", "X-Business-Id": biz_id}

    proj = client.post(
        "/api/v1/projects",
        headers=owner_h,
        json={"client_id": cid, "title": "Platform Build", "publish_to_client": True},
    ).json()
    pid = proj["id"]
    client.post(f"/api/v1/projects/{pid}/staff", headers=owner_h, json={"user_id": str(emp_uid)})

    # Create internal and client channels
    int_ch = client.post(f"/api/v1/projects/{pid}/channels", headers=owner_h, json={"audience": "internal", "subject": "Staff Architecture"}).json()
    cli_ch = client.post(f"/api/v1/projects/{pid}/channels", headers=owner_h, json={"audience": "client", "subject": "Client Updates"}).json()

    # Client sees ONLY client channel & CANNOT create/read/search internal channel
    c_chans = client.get(f"/api/v1/projects/{pid}/channels", headers=cli_h).json()
    assert [c["id"] for c in c_chans] == [cli_ch["id"]]
    assert client.post(f"/api/v1/projects/{pid}/channels", headers=cli_h, json={"audience": "internal", "subject": "Spy"}).status_code == 403
    assert client.get(f"/api/v1/projects/{pid}/channels/{int_ch['id']}/messages", headers=cli_h).status_code == 403

    # Post internal secret message & upload clean internal attachment
    req_k = str(uuid4())
    m_int = client.post(
        f"/api/v1/projects/{pid}/channels/{int_ch['id']}/messages",
        headers=owner_h,
        json={"body": "CONFIDENTIAL INTERNAL BUDGET NOTE", "request_key": req_k},
    )
    assert m_int.status_code == 201
    # Duplicate request_key is strictly idempotent
    m_int_dup = client.post(
        f"/api/v1/projects/{pid}/channels/{int_ch['id']}/messages",
        headers=owner_h,
        json={"body": "CONFIDENTIAL INTERNAL BUDGET NOTE", "request_key": req_k},
    )
    assert m_int_dup.status_code == 201
    assert m_int_dup.json()["seq"] == m_int.json()["seq"]

    int_att = client.post(
        f"/api/v1/projects/{pid}/channels/{int_ch['id']}/messages/{m_int.json()['seq']}/attachments",
        headers=owner_h,
        files={"file": ("margin.txt", b"Secret margin breakdown", "text/plain")},
    )
    assert int_att.status_code == 201
    # Client CANNOT download internal attachment (403)
    assert client.get(f"/api/v1/projects/{pid}/attachments/{int_att.json()['id']}/download", headers=cli_h).status_code == 403

    # Bad extension / magic rejected (422)
    assert client.post(
        f"/api/v1/projects/{pid}/channels/{cli_ch['id']}/messages/999/attachments",
        headers=owner_h,
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    ).status_code == 422
    assert client.post(
        f"/api/v1/projects/{pid}/channels/{cli_ch['id']}/messages/{m_int.json()['seq']}/attachments",
        headers=owner_h,
        files={"file": ("fake.pdf", b"NOTAPDF", "application/pdf")},
    ).status_code == 422

    # Client submits change request -> anchored to client channel; disallowed on internal channel
    assert client.post(
        f"/api/v1/projects/{pid}/channels/{int_ch['id']}/change-requests",
        headers=owner_h,
        json={"kind": "change", "body": "Invalid"},
    ).status_code == 400
    cr = client.post(
        f"/api/v1/projects/{pid}/channels/{cli_ch['id']}/change-requests",
        headers=cli_h,
        json={"kind": "requirement", "body": "Please add dark mode theme"},
    )
    assert cr.status_code == 201, cr.text
    assert cr.json()["state"] == "received"

    # Notifications were generated for staff (owner + employee) from client's message!
    owner_notifs = client.get("/api/v1/notifications", headers=owner_h).json()
    assert owner_notifs["unread_count"] >= 1
    emp_notifs = client.get("/api/v1/notifications", headers=emp_h).json()
    assert emp_notifs["unread_count"] >= 1

    # Read cursor & notification read-all clear counts cleanly
    first_nid = emp_notifs["items"][0]["id"]
    assert client.post(f"/api/v1/notifications/{first_nid}/read", headers=emp_h).json()["is_read"] is True
    assert client.post("/api/v1/notifications/read-all", headers=owner_h).json()["updated"] >= 1
    assert client.get("/api/v1/notifications", headers=owner_h).json()["unread_count"] == 0

    # Notification preferences update
    pref_upd = client.put(
        "/api/v1/notifications/preferences",
        headers=cli_h,
        json={"email_enabled": False, "in_app_enabled": True, "digest_mode": "daily"},
    )
    assert pref_upd.status_code == 200
    assert pref_upd.json()["digest_mode"] == "daily"

    # Clean upload & download inside client channel succeeds with integrity headers
    cli_msg_seq = cr.json()["seq"]
    cli_att = client.post(
        f"/api/v1/projects/{pid}/channels/{cli_ch['id']}/messages/{cli_msg_seq}/attachments",
        headers=cli_h,
        files={"file": ("spec.txt", b"Dark mode contrast requirements", "text/plain")},
    )
    assert cli_att.status_code == 201
    dl = client.get(f"/api/v1/projects/{pid}/attachments/{cli_att.json()['id']}/download", headers=owner_h)
    assert dl.status_code == 200
    assert dl.content == b"Dark mode contrast requirements"
    assert dl.headers["x-content-type-options"] == "nosniff"
