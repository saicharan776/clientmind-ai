from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_auth_gateway, get_optional_hindsight_gateway, get_workspace_repo
from app.core.config import Settings, get_settings
from app.core.security import hash_token
from app.main import app
from tests.fakes import (
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    ensure_test_ceo_token,
    mint_test_jwt,
)


@pytest.fixture()
def approval_env():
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


def test_registration_and_create_business_bypasses_blocked_until_approved(approval_env) -> None:
    client, auth, repo = approval_env

    # Pre-existing legacy business stays active & accessible.
    legacy_uid = auth.seed_user("legacy@old.io", "Password123!", "Legacy Owner")
    legacy_biz, _ = repo.create_business_with_owner(
        legacy_uid, "legacy@old.io", "Legacy Owner", "Legacy Co", "Consulting"
    )
    legacy_tok = mint_test_jwt(legacy_uid, "legacy@old.io", "Legacy Owner")
    assert (
        client.get(
            "/api/v1/clients",
            headers={"Authorization": f"Bearer {legacy_tok}", "X-Business-Id": str(legacy_biz.id)},
        ).status_code
        == 200
    )

    # New registration submits a pending application with zero active workspaces.
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "founder@newco.io",
            "password": "Password123!",
            "full_name": "New Founder",
            "business_name": "NewCo Ventures",
            "industry": "FinTech",
            "contact_phone": "+1-555-0199",
            "description": "Multi-tenant analytics",
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["workspace"] is None
    assert body["memberships"] == []
    assert body["application_state"] == "pending"
    assert len(repo.businesses) == 1  # Only legacy_biz exists

    founder_tok = body["access_token"]

    # Direct POST /api/v1/businesses bypass is blocked with 403.
    bypass = client.post(
        "/api/v1/businesses",
        headers={"Authorization": f"Bearer {founder_tok}"},
        json={"name": "Bypass Studio"},
    )
    assert bypass.status_code == 403
    assert len(repo.businesses) == 1


def test_full_company_approval_resubmission_and_activation_lifecycle(approval_env) -> None:
    client, auth, repo = approval_env
    _, ceo_tok = ensure_test_ceo_token(auth, repo)

    # Applicant registers -> pending application
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "founder@acme.io",
            "password": "Password123!",
            "full_name": "Acme Founder",
            "business_name": "Acme Alpha",
        },
    ).json()
    f_tok = reg["access_token"]
    app_id = reg["application_id"]

    # Duplicate pending application blocked
    dup = client.post(
        "/api/v1/applications/companies",
        headers={"Authorization": f"Bearer {f_tok}"},
        json={"company_name": "Acme Second"},
    )
    assert dup.status_code == 409

    # Non-CEO cannot review applications
    assert (
        client.get("/api/v1/platform/applications", headers={"Authorization": f"Bearer {f_tok}"}).status_code
        == 403
    )

    # CEO rejection requires reason
    assert (
        client.post(
            f"/api/v1/platform/applications/{app_id}/decision",
            headers={"Authorization": f"Bearer {ceo_tok}"},
            json={"decision": "reject", "reason": "  "},
        ).status_code
        == 422
    )

    # CEO rejects with reason -> applicant sees reason & resubmits
    rej = client.post(
        f"/api/v1/platform/applications/{app_id}/decision",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"decision": "reject", "reason": "Please provide clearer business description"},
    )
    assert rej.status_code == 200
    assert rej.json()["state"] == "rejected"
    assert len(repo.businesses) == 0

    # Applicant resubmits
    req2 = client.post(
        "/api/v1/applications/companies",
        headers={"Authorization": f"Bearer {f_tok}"},
        json={"company_name": "Acme Alpha", "description": "Verified AI agency"},
    )
    assert req2.status_code == 201
    app2_id = req2.json()["id"]

    # CEO approves (and idempotent second approve call creates NO duplicate business)
    apr1 = client.post(
        f"/api/v1/platform/applications/{app2_id}/decision",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"decision": "approve"},
    )
    assert apr1.status_code == 200
    apr1_json = apr1.json()
    assert apr1_json["state"] == "approved"
    assert apr1_json["company_lifecycle_state"] == "activation_pending"
    token1 = apr1_json["activation_token"]
    biz_id = apr1_json["business_id"]
    assert token1 and token1.startswith("act.")
    assert any(ln["digest"] == hash_token(token1) for ln in repo.activation_links)

    apr2 = client.post(
        f"/api/v1/platform/applications/{app2_id}/decision",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"decision": "approve"},
    )
    assert apr2.status_code == 200
    assert apr2.json()["business_id"] == biz_id
    assert len(repo.businesses) == 1

    # Before activation acceptance, founder cannot access business endpoints or workspaces
    me_pending = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {f_tok}"}).json()
    assert me_pending["has_activation_pending"] is True
    assert me_pending["memberships"] == []
    assert client.get(
        "/api/v1/clients",
        headers={"Authorization": f"Bearer {f_tok}", "X-Business-Id": biz_id},
    ).status_code == 403

    # CEO resends activation -> rotates old link so token1 is revoked (410)
    resend = client.post(
        f"/api/v1/platform/companies/{biz_id}/activation/resend",
        headers={"Authorization": f"Bearer {ceo_tok}"},
    )
    assert resend.status_code == 200
    token2 = resend.json()["activation_token"]
    assert token2 != token1

    assert (
        client.post(
            "/api/v1/activations/accept",
            headers={"Authorization": f"Bearer {f_tok}"},
            json={"token": token1},
        ).status_code
        == 410
    )

    # Different user cannot steal activation token
    intruder_id = auth.seed_user("intruder@other.io", "Pass1234!", "Intruder")
    intruder_tok = mint_test_jwt(intruder_id, "intruder@other.io", "Intruder")
    assert (
        client.post(
            "/api/v1/activations/accept",
            headers={"Authorization": f"Bearer {intruder_tok}"},
            json={"token": token2},
        ).status_code
        == 410
    )

    # Founder accepts token2 -> workspace becomes active immediately
    act = client.post(
        "/api/v1/activations/accept",
        headers={"Authorization": f"Bearer {f_tok}"},
        json={"token": token2},
    )
    assert act.status_code == 200
    assert act.json()["business_id"] == biz_id
    assert act.json()["role"] == "owner"

    assert (
        client.get(
            "/api/v1/clients",
            headers={"Authorization": f"Bearer {f_tok}", "X-Business-Id": biz_id},
        ).status_code
        == 200
    )

    # Replay of token2 rejected cleanly (410)
    assert (
        client.post(
            "/api/v1/activations/accept",
            headers={"Authorization": f"Bearer {f_tok}"},
            json={"token": token2},
        ).status_code
        == 410
    )


def test_withdraw_application_allows_fresh_submission(approval_env) -> None:
    client, auth, repo = approval_env
    uid = auth.seed_user("applicant@co.io", "Password123!", "Applicant")
    tok = mint_test_jwt(uid, "applicant@co.io", "Applicant")

    sub = client.post(
        "/api/v1/applications/companies",
        headers={"Authorization": f"Bearer {tok}"},
        json={"company_name": "Draft Co"},
    )
    assert sub.status_code == 201
    app_id = sub.json()["id"]

    wd = client.post(f"/api/v1/applications/{app_id}/withdraw", headers={"Authorization": f"Bearer {tok}"})
    assert wd.status_code == 200
    assert wd.json()["state"] == "withdrawn"

    sub2 = client.post(
        "/api/v1/applications/companies",
        headers={"Authorization": f"Bearer {tok}"},
        json={"company_name": "Final Co"},
    )
    assert sub2.status_code == 201
    assert sub2.json()["state"] == "pending"
