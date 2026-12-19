from uuid import UUID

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
def phase4_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="service-test-key",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
        BREVO_API_KEY="brevo-test-key",
        INVITE_SENDER="noreply@example.com",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_gateway] = lambda: auth
    app.dependency_overrides[get_workspace_repo] = lambda: repo
    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: None

    with TestClient(app) as client:
        yield client, auth, repo

    app.dependency_overrides.clear()


def _invite_and_accept(
    client: TestClient,
    auth: InMemoryAuthGateway,
    *,
    admin_headers: dict[str, str],
    email: str,
    full_name: str,
    role: str = "employee",
    client_id: str | None = None,
    grant_admin: bool = False,
    capabilities: list[str] | None = None,
    specialty: str | None = None,
) -> tuple[UUID, str]:
    uid = auth.seed_user(email, "Password123!", full_name)
    tok = mint_test_jwt(uid, email, full_name)
    payload: dict = {"email": email, "role": role, "grant_admin": grant_admin}
    if client_id is not None:
        payload["client_id"] = client_id
    if capabilities is not None:
        payload["capabilities"] = capabilities
    if specialty is not None:
        payload["specialty"] = specialty
    inv = client.post("/api/v1/businesses/current/invitations", headers=admin_headers, json=payload)
    assert inv.status_code == 201, inv.text
    raw_token = inv.json()["invite_token"]
    acc = client.post(
        "/api/v1/businesses/invitations/accept",
        headers={"Authorization": f"Bearer {tok}"},
        json={"token": raw_token},
    )
    assert acc.status_code == 200, acc.text
    return uid, tok


def test_multi_admin_grants_capability_enforcement_and_no_employee_fallback(phase4_env) -> None:
    client, auth, repo = phase4_env
    founder = register_and_approve_workspace(
        client,
        auth,
        repo,
        email="founder@example.com",
        password="Password123!",
        full_name="Company Founder",
        business_name="Acme Studio",
    )
    biz_id = founder["workspace"]["business_id"]
    founder_headers = {"Authorization": "Bearer " + mint_test_jwt(founder["user"]["id"],founder["user"]["email"],mfa=True), "X-Business-Id": biz_id}

    # Seed a client for the business
    c_res = client.post("/api/v1/clients", headers=founder_headers, json={"name": "Northwind Corp"})
    assert c_res.status_code == 201
    client_id = c_res.json()["id"]

    # Invite an employee with 'developer' specialty and assign to Northwind Corp
    dev_uid, dev_tok = _invite_and_accept(
        client,
        auth,
        admin_headers=founder_headers,
        email="dev@example.com",
        full_name="Dev Member",
        specialty="developer",
    )
    asg = client.post(
        "/api/v1/businesses/current/assignments",
        headers=founder_headers,
        json={"client_id": client_id, "user_id": str(dev_uid)},
    )
    assert asg.status_code == 201

    # Promote Dev Member to delegated admin with ONLY ['team'] capability
    grant_res = client.put(
        f"/api/v1/businesses/current/admins/{dev_uid}/grants",
        headers=founder_headers,
        json={"capabilities": ["team"]},
    )
    assert grant_res.status_code == 200, grant_res.text
    body = grant_res.json()
    assert body["access_kind"] == "admin"
    assert body["capabilities"] == ["team"]
    assert body["job"] is None

    dev_headers = {"Authorization": f"Bearer {dev_tok}", "X-Business-Id": biz_id}
    # Allowed on team endpoints
    assert client.get("/api/v1/businesses/current/members", headers=dev_headers).status_code == 200
    # Denied on client endpoints EVEN THOUGH they had a prior assignment — zero employee fallback!
    assert client.get("/api/v1/clients", headers=dev_headers).status_code == 403
    assert client.get(f"/api/v1/clients/{client_id}", headers=dev_headers).status_code == 403
    assert client.post("/api/v1/clients", headers=dev_headers, json={"name": "Unauthorized Client"}).status_code == 403

    # Anti-self-escalation & superset checks
    self_grant = client.put(
        f"/api/v1/businesses/current/admins/{dev_uid}/grants",
        headers=dev_headers,
        json={"capabilities": ["team", "clients"]},
    )
    assert self_grant.status_code == 403

    other_uid, _ = _invite_and_accept(
        client,
        auth,
        admin_headers=founder_headers,
        email="other@example.com",
        full_name="Other Staff",
        specialty="designer",
    )
    superset_fail = client.put(
        f"/api/v1/businesses/current/admins/{other_uid}/grants",
        headers=dev_headers,
        json={"capabilities": ["team", "settings"]},
    )
    assert superset_fail.status_code == 403

    forward_attempt = client.put(
        f"/api/v1/businesses/current/admins/{other_uid}/grants",
        headers=dev_headers,
        json={"capabilities": ["team"]},
    )
    # Team management does not include forwarding even an identical grant.
    assert forward_attempt.status_code == 403
    assert client.put(f"/api/v1/businesses/current/admins/{other_uid}/grants",
                      headers=founder_headers, json={"capabilities": ["team"]}).status_code == 200
    assert client.delete(f"/api/v1/businesses/current/admins/{other_uid}", headers=dev_headers).status_code == 403
    assert client.patch(f"/api/v1/businesses/current/members/{other_uid}?state=suspended",
                        headers=dev_headers).status_code == 403


def test_continuity_specialty_hold_and_invite_admin_lifecycle(phase4_env) -> None:
    client, auth, repo = phase4_env
    founder = register_and_approve_workspace(
        client,
        auth,
        repo,
        email="founder2@example.com",
        password="Password123!",
        full_name="Founder Two",
        business_name="Beta Works",
    )
    biz_id = founder["workspace"]["business_id"]
    founder_uid = founder["user"]["id"]
    founder_headers = {"Authorization": "Bearer " + mint_test_jwt(founder["user"]["id"],founder["user"]["email"],mfa=True), "X-Business-Id": biz_id}

    # Direct admin invitation grants requested capabilities immediately on acceptance
    adm_uid, adm_tok = _invite_and_accept(
        client,
        auth,
        admin_headers=founder_headers,
        email="admin2@example.com",
        full_name="Delegated Admin",
        grant_admin=True,
        capabilities=["team", "clients", "assign"],
    )
    adm_headers = {"Authorization": f"Bearer {adm_tok}", "X-Business-Id": biz_id}

    # Delegated admin can list/create clients with 'clients' capability
    assert client.post("/api/v1/clients", headers=adm_headers, json={"name": "Fabrikam"}).status_code == 201
    # Delegated admin CANNOT hold the founder
    hold_founder = client.post(
        f"/api/v1/businesses/current/members/{founder_uid}/hold",
        headers=adm_headers,
        json={"held": True, "reason": "Attempted takeover"},
    )
    assert hold_founder.status_code == 403

    # Inviting/updating specialty on an admin fails (409) without privilege downgrade
    spec_on_admin = client.patch(
        f"/api/v1/businesses/current/members/{adm_uid}/specialty",
        headers=founder_headers,
        json={"job": "project_manager"},
    )
    assert spec_on_admin.status_code == 409

    # Hold the delegated admin -> immediately blocked on workspace routes (403)
    hold_ok = client.post(
        f"/api/v1/businesses/current/members/{adm_uid}/hold",
        headers=founder_headers,
        json={"held": True, "reason": "Compliance review"},
    )
    assert hold_ok.status_code == 200
    assert hold_ok.json()["held"] is True
    assert client.get("/api/v1/clients", headers=adm_headers).status_code == 403

    # Unhold restores access cleanly
    unhold = client.post(
        f"/api/v1/businesses/current/members/{adm_uid}/hold",
        headers=founder_headers,
        json={"held": False, "reason": "Cleared"},
    )
    assert unhold.status_code == 200
    assert client.get("/api/v1/clients", headers=adm_headers).status_code == 200

    # Revoke admin access -> demotes cleanly to standard employee ('general')
    revoked = client.delete(f"/api/v1/businesses/current/admins/{adm_uid}", headers=founder_headers)
    assert revoked.status_code == 200
    assert revoked.json()["access_kind"] == "employee"
    assert revoked.json()["capabilities"] == []
    assert revoked.json()["job"] == "general"

    # Update standard employee specialty -> succeeds and leaves access_kind='employee'
    spec_ok = client.patch(
        f"/api/v1/businesses/current/members/{adm_uid}/specialty",
        headers=founder_headers,
        json={"job": "project_manager"},
    )
    assert spec_ok.status_code == 200
    assert spec_ok.json()["job"] == "project_manager"
    assert spec_ok.json()["access_kind"] == "employee"

    # Founder admin access cannot be stripped
    strip_founder = client.delete(f"/api/v1/businesses/current/admins/{founder_uid}", headers=founder_headers)
    assert strip_founder.status_code in {403, 409}


def test_independent_connection_requests_and_employee_profiles(phase4_env) -> None:
    client, auth, repo = phase4_env
    founder = register_and_approve_workspace(
        client,
        auth,
        repo,
        email="founder3@example.com",
        password="Password123!",
        full_name="Founder Three",
        business_name="Gamma Advisory",
    )
    biz_id = founder["workspace"]["business_id"]
    biz_slug = founder["workspace"]["business_slug"]
    founder_headers = {"Authorization": "Bearer " + mint_test_jwt(founder["user"]["id"],founder["user"]["email"],mfa=True), "X-Business-Id": biz_id}

    # Independent user signs in and requests to join as employee
    applicant_uid = auth.seed_user("candidate@example.com", "Password123!", "Candidate Engineer")
    repo.upsert_user(applicant_uid, "candidate@example.com", "Candidate Engineer")
    applicant_tok = mint_test_jwt(applicant_uid, "candidate@example.com", "Candidate Engineer")
    app_headers = {"Authorization": f"Bearer {applicant_tok}"}

    req1 = client.post(
        "/api/v1/connections",
        headers=app_headers,
        json={"company_slug": biz_slug, "kind": "employee", "specialty": "developer", "message": "Ready to join"},
    )
    assert req1.status_code == 201, req1.text
    req1_id = req1.json()["id"]

    # Duplicate pending request blocked (409)
    dup = client.post(
        "/api/v1/connections",
        headers=app_headers,
        json={"company_slug": biz_slug, "kind": "employee"},
    )
    assert dup.status_code == 409

    # Withdraw & re-submit
    wd = client.post(f"/api/v1/connections/{req1_id}/withdraw", headers=app_headers)
    assert wd.status_code == 200
    assert wd.json()["state"] == "withdrawn"

    req2 = client.post(
        "/api/v1/connections",
        headers=app_headers,
        json={"company_slug": biz_slug, "kind": "employee", "specialty": "designer"},
    )
    assert req2.status_code == 201
    req2_id = req2.json()["id"]

    # Company Admin inspects inbox & approves with adjusted specialty
    inbox = client.get("/api/v1/businesses/current/requests?state=pending", headers=founder_headers)
    assert inbox.status_code == 200
    assert len(inbox.json()) == 1
    assert inbox.json()[0]["id"] == req2_id

    approved = client.post(
        f"/api/v1/businesses/current/requests/{req2_id}/decision",
        headers=founder_headers,
        json={"decision": "approve", "specialty": "developer", "reason": "Welcome"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["state"] == "approved"

    # Candidate now appears in employee profiles with specialty='developer'
    profiles = client.get("/api/v1/businesses/current/employees", headers=founder_headers)
    assert profiles.status_code == 200
    match = [p for p in profiles.json() if p["user_id"] == str(applicant_uid)]
    assert len(match) == 1
    assert match[0]["job"] == "developer"

    detail = client.get(f"/api/v1/businesses/current/employees/{applicant_uid}", headers=founder_headers)
    assert detail.status_code == 200
    assert detail.json()["email"] == "candidate@example.com"
