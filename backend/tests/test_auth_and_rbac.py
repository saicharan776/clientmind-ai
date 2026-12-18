from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_auth_gateway, get_workspace_repo, get_optional_hindsight_gateway
from app.core.config import Settings, get_settings
from app.main import app
from tests.fakes import (
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    mint_test_jwt,
)


@pytest.fixture()
def isolated_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    test_settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="service-test-key",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
    )

    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: None
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_auth_gateway] = lambda: auth
    app.dependency_overrides[get_workspace_repo] = lambda: repo

    with TestClient(app) as client:
        yield client, auth, repo

    app.dependency_overrides.clear()


def _auth_headers(token: str, business_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if business_id:
        headers["X-Business-Id"] = business_id
    return headers


def test_email_invite_only_recipient_can_join(isolated_env, monkeypatch):
    import httpx
    from app.core.security import hash_token
    from app.services import invitation_mail

    client, auth, repo = isolated_env
    settings = app.dependency_overrides[get_settings]()
    settings.BREVO_API_KEY = "test"
    settings.INVITE_SENDER = "sender@example.com"
    owner = client.post("/api/v1/auth/register", json={
        "email": "owner@example.com", "password": "Password123!",
        "full_name": "Owner", "business_name": "Team <Alpha>",
    }).json()
    headers = _auth_headers(owner["access_token"], owner["workspace"]["business_id"])
    endpoint = "/api/v1/businesses/current/invitations/email"
    payload = {"email": "join@example.com", "role": "employee"}
    sent = []

    def capture(url, **kwargs):
        sent.append(kwargs["json"])
        return httpx.Response(201, request=httpx.Request("POST", url))

    monkeypatch.setattr(invitation_mail.httpx, "post", capture)
    response = client.post(endpoint, headers=headers, json=payload)
    assert response.status_code == 201 and response.json()["invite_token"] is None
    assert sent[0]["to"] == [{"email": payload["email"]}]
    html = sent[0]["htmlContent"]
    assert "&lt;Alpha&gt;" in html
    token = html.split("/join#")[1].split('"')[0]
    assert token.startswith("mail.") and hash_token(token) in repo.invitations
    assert token not in response.text
    accept = "/api/v1/businesses/invitations/accept"
    assert client.post(accept, headers=headers, json={"token": token}).status_code >= 400
    uid = auth.seed_user(payload["email"], "Employee123!", "Employee")
    employee = _auth_headers(mint_test_jwt(uid, payload["email"], "Employee"))
    joined = client.post(accept, headers=employee, json={"token": token, "role": "owner"})
    assert joined.json()["role"] == "employee"
    assert client.post(accept, headers=employee, json={"token": token}).status_code >= 400
    assert client.post(endpoint, headers=employee, json=payload).status_code == 403
    assert len(sent) == 1

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(invitation_mail.httpx, "post", unavailable)
    payload["email"] = "other@example.com"
    assert client.post(endpoint, headers=headers, json=payload).status_code == 502
    assert list(repo.invitations.values())[-1]["status"] == "revoked"


def test_legacy_token_cannot_confirm_email(isolated_env):
    client, _, _ = isolated_env
    response = client.post("/api/v1/businesses/invitations/account", json={
        "token": "X" * 43, "full_name": "Employee", "password": "Password123!",
    })
    assert response.status_code == 410


def test_jwt_authentication_rejects_missing_invalid_and_expired_tokens(isolated_env) -> None:
    client, _, _ = isolated_env

    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/clients").status_code == 401
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )

    wrong_secret_token = mint_test_jwt(
        uuid4(), "intruder@test.com", secret="completely-wrong-secret-key-for-test"
    )
    assert (
        client.get("/api/v1/auth/me", headers=_auth_headers(wrong_secret_token)).status_code
        == 401
    )

    expired_token = mint_test_jwt(
        uuid4(), "expired@test.com", expires_delta=timedelta(minutes=-5)
    )
    assert (
        client.get("/api/v1/auth/me", headers=_auth_headers(expired_token)).status_code == 401
    )


def test_business_registration_login_and_owner_workspace_isolation(isolated_env) -> None:
    client, _, repo = isolated_env

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@alpha.io",
            "password": "StrongPassword123!",
            "full_name": "Alpha Owner",
            "business_name": "Alpha Digital",
            "industry": "Digital Agency",
        },
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    owner_token = reg_body["access_token"]
    biz_id = reg_body["workspace"]["business_id"]
    assert reg_body["workspace"]["role"] == "owner"
    assert reg_body["workspace"]["hindsight_bank_id"] == f"biz_{biz_id}"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@alpha.io", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    assert login.json()["workspace"]["business_id"] == biz_id

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@alpha.io", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    me = client.get("/api/v1/auth/me", headers=_auth_headers(owner_token))
    assert me.status_code == 200
    assert me.json()["active_workspace"]["business_id"] == biz_id
    assert len(repo.businesses) == 1


def test_employee_only_accesses_assigned_clients_and_owner_sees_all(isolated_env) -> None:
    client, auth, repo = isolated_env

    # Register Business A Owner
    owner_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@studio-a.com",
            "password": "Password123!",
            "full_name": "Owner A",
            "business_name": "Studio A",
        },
    ).json()
    owner_token = owner_reg["access_token"]
    biz_a = owner_reg["workspace"]["business_id"]

    # Owner creates two clients
    c1 = client.post(
        "/api/v1/clients",
        headers=_auth_headers(owner_token, biz_a),
        json={"name": "Client One", "notes": "Internal VIP budget note"},
    ).json()
    c2 = client.post(
        "/api/v1/clients",
        headers=_auth_headers(owner_token, biz_a),
        json={"name": "Client Two", "notes": "Internal renewal note"},
    ).json()

    # Owner invites an employee
    invite_res = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_auth_headers(owner_token, biz_a),
        json={"email": "emp@studio-a.com", "role": "employee"},
    )
    assert invite_res.status_code == 201
    invite_token = invite_res.json()["invite_token"]
    assert invite_token not in repo.invitations  # Stored as SHA-256 hash only

    # Employee user signs in & accepts invitation
    emp_uid = auth.seed_user("emp@studio-a.com", "EmpPass123!", "Employee One")
    emp_token = mint_test_jwt(emp_uid, "emp@studio-a.com", "Employee One")

    accept = client.post(
        "/api/v1/businesses/invitations/accept",
        headers=_auth_headers(emp_token),
        json={"token": invite_token},
    )
    assert accept.status_code == 200
    assert accept.json()["role"] == "employee"

    # Unassigned employee sees NO clients and cannot read either client
    assert client.get("/api/v1/clients", headers=_auth_headers(emp_token, biz_a)).json() == []
    assert (
        client.get(f"/api/v1/clients/{c1['id']}", headers=_auth_headers(emp_token, biz_a)).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/clients/{c2['id']}", headers=_auth_headers(emp_token, biz_a)).status_code
        == 403
    )

    # Employee cannot invite team members or assign clients (owner only)
    assert (
        client.post(
            "/api/v1/businesses/current/invitations",
            headers=_auth_headers(emp_token, biz_a),
            json={"email": "other@studio-a.com", "role": "employee"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/businesses/current/assignments",
            headers=_auth_headers(emp_token, biz_a),
            json={"client_id": c1["id"], "user_id": str(emp_uid)},
        ).status_code
        == 403
    )

    # Owner assigns Employee to Client One only
    assign_res = client.post(
        "/api/v1/businesses/current/assignments",
        headers=_auth_headers(owner_token, biz_a),
        json={"client_id": c1["id"], "user_id": str(emp_uid)},
    )
    assert assign_res.status_code == 201

    # Owner still sees both clients; Employee sees only Client One
    owner_list = client.get("/api/v1/clients", headers=_auth_headers(owner_token, biz_a)).json()
    emp_list = client.get("/api/v1/clients", headers=_auth_headers(emp_token, biz_a)).json()
    assert {item["id"] for item in owner_list} == {c1["id"], c2["id"]}
    assert [item["id"] for item in emp_list] == [c1["id"]]

    assert (
        client.get(f"/api/v1/clients/{c1['id']}", headers=_auth_headers(emp_token, biz_a)).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/clients/{c2['id']}", headers=_auth_headers(emp_token, biz_a)).status_code
        == 403
    )

    # Removing assignment immediately revokes Employee access
    del_res = client.delete(
        f"/api/v1/businesses/current/assignments/{c1['id']}/{emp_uid}",
        headers=_auth_headers(owner_token, biz_a),
    )
    assert del_res.status_code == 204
    assert (
        client.get(f"/api/v1/clients/{c1['id']}", headers=_auth_headers(emp_token, biz_a)).status_code
        == 403
    )


def test_client_role_sees_only_own_redacted_record_and_cannot_mutate(isolated_env) -> None:
    client, auth, _ = isolated_env

    owner_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@studio-c.com",
            "password": "Password123!",
            "full_name": "Owner C",
            "business_name": "Studio C",
        },
    ).json()
    owner_token = owner_reg["access_token"]
    biz_id = owner_reg["workspace"]["business_id"]

    c_own = client.post(
        "/api/v1/clients",
        headers=_auth_headers(owner_token, biz_id),
        json={"name": "Portal Client", "notes": "SECRET INTERNAL STAFF NOTE"},
    ).json()
    c_other = client.post(
        "/api/v1/clients",
        headers=_auth_headers(owner_token, biz_id),
        json={"name": "Other Client", "notes": "Other secret"},
    ).json()

    inv = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_auth_headers(owner_token, biz_id),
        json={"email": "portal@client.com", "role": "client", "client_id": c_own["id"]},
    ).json()

    portal_uid = auth.seed_user("portal@client.com", "PortalPass123!", "Portal User")
    portal_token = mint_test_jwt(portal_uid, "portal@client.com", "Portal User")
    assert (
        client.post(
            "/api/v1/businesses/invitations/accept",
            headers=_auth_headers(portal_token),
            json={"token": inv["invite_token"]},
        ).status_code
        == 200
    )

    listed = client.get("/api/v1/clients", headers=_auth_headers(portal_token, biz_id)).json()
    assert len(listed) == 1
    assert listed[0]["id"] == c_own["id"]
    assert listed[0]["notes"] is None  # Internal notes redacted for client role

    own_detail = client.get(
        f"/api/v1/clients/{c_own['id']}", headers=_auth_headers(portal_token, biz_id)
    )
    assert own_detail.status_code == 200
    assert own_detail.json()["notes"] is None

    # Cannot access another client, create clients, or view team roster
    assert (
        client.get(
            f"/api/v1/clients/{c_other['id']}", headers=_auth_headers(portal_token, biz_id)
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/clients",
            headers=_auth_headers(portal_token, biz_id),
            json={"name": "Unauthorized"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/businesses/current/members", headers=_auth_headers(portal_token, biz_id)
        ).status_code
        == 403
    )


def test_cross_business_access_is_strictly_denied(isolated_env) -> None:
    client, _, _ = isolated_env

    biz_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner-a@biz.com",
            "password": "Password123!",
            "full_name": "Owner A",
            "business_name": "Business A",
        },
    ).json()
    biz_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner-b@biz.com",
            "password": "Password123!",
            "full_name": "Owner B",
            "business_name": "Business B",
        },
    ).json()

    token_a = biz_a["access_token"]
    id_a = biz_a["workspace"]["business_id"]
    token_b = biz_b["access_token"]
    id_b = biz_b["workspace"]["business_id"]

    client_b = client.post(
        "/api/v1/clients",
        headers=_auth_headers(token_b, id_b),
        json={"name": "Business B Secret Client"},
    ).json()

    # Business A owner cannot read Business B client directly
    assert (
        client.get(
            f"/api/v1/clients/{client_b['id']}", headers=_auth_headers(token_a, id_a)
        ).status_code
        == 403
    )

    # Business A owner cannot spoof X-Business-Id for Business B
    assert (
        client.get("/api/v1/clients", headers=_auth_headers(token_a, id_b)).status_code == 403
    )
    assert (
        client.get("/api/v1/businesses/current", headers=_auth_headers(token_a, id_b)).status_code
        == 403
    )

    # Business A owner cannot assign anyone to Business B's client
    assert (
        client.post(
            "/api/v1/businesses/current/assignments",
            headers=_auth_headers(token_a, id_a),
            json={"client_id": client_b["id"], "user_id": biz_a["user"]["id"]},
        ).status_code
        == 404
    )
