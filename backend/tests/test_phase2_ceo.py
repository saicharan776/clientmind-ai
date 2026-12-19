from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import jwt
import pytest

from app.api.deps import get_auth_gateway, get_optional_hindsight_gateway, get_workspace_repo
from app.core.config import Settings, get_settings
from app.main import app
from tests.fakes import InMemoryAuthGateway, InMemoryWorkspaceRepository, TEST_JWT_SECRET, mint_test_jwt


def _mint_ceo_jwt(
    user_id: UUID,
    email: str,
    full_name: str = "Platform CEO",
    *,
    aal: str = "aal1",
    amr: list[dict[str, str]] | None = None,
    iat_delta: timedelta = timedelta(seconds=0),
) -> str:
    now = datetime.now(timezone.utc) + iat_delta
    payload = {
        "sub": str(user_id),
        "email": email.lower(),
        "aud": "authenticated",
        "iss": "https://example.supabase.co/auth/v1",
        "iat": int(now.timestamp()),
        "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
        "aal": aal,
        "amr": [dict(item, timestamp=int(now.timestamp())) for item in (amr or [{"method": "password"}])],
        "user_metadata": {"full_name": full_name},
    }
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


@pytest.fixture()
def ceo_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="service-test-key",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
        CEO_REQUIRE_MFA=False,
        CEO_SESSION_MAX_AGE_SECONDS=28800,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_gateway] = lambda: auth
    app.dependency_overrides[get_workspace_repo] = lambda: repo
    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: None

    with TestClient(app) as client:
        yield client, auth, repo, settings

    app.dependency_overrides.clear()


def test_singleton_ceo_binding_and_rotation_guards(ceo_env) -> None:
    _, auth, repo, _ = ceo_env
    u1 = auth.seed_user("ceo1@example.com", "Password123!", "CEO One")
    u2 = auth.seed_user("ceo2@example.com", "Password123!", "CEO Two")
    repo.upsert_user(u1, "ceo1@example.com", "CEO One")
    repo.upsert_user(u2, "ceo2@example.com", "CEO Two")

    repo.bind_platform_ceo(u1, bound_by="ops_cli")
    assert repo.is_platform_ceo(u1)[0] is True
    assert repo.is_platform_ceo(u2)[0] is False

    # Singleton check: binding another user without rotate=True fails.
    with pytest.raises(ValueError, match="already bound"):
        repo.bind_platform_ceo(u2, bound_by="ops_cli", rotate=False)

    # Explicit rotation transfers singleton cleanly.
    repo.bind_platform_ceo(u2, bound_by="ops_cli", rotate=True)
    assert repo.is_platform_ceo(u1)[0] is False
    assert repo.is_platform_ceo(u2)[0] is True


def test_platform_routes_deny_non_ceo_and_log_audit(ceo_env) -> None:
    client, auth, repo, _ = ceo_env
    owner_id = auth.seed_user("owner@co.io", "Password123!", "Owner")
    biz, _ = repo.create_business_with_owner(owner_id, "owner@co.io", "Owner", "Co One", "SaaS")
    owner_tok = mint_test_jwt(owner_id, "owner@co.io", "Owner")

    # Owner cannot access any /platform endpoint.
    for path in (
        "/api/v1/platform/session",
        "/api/v1/platform/overview",
        "/api/v1/platform/companies",
        "/api/v1/platform/users",
        "/api/v1/platform/projects",
        "/api/v1/platform/analytics",
        "/api/v1/platform/insights",
        "/api/v1/platform/audit",
        "/api/v1/platform/settings",
    ):
        resp = client.get(path, headers={"Authorization": f"Bearer {owner_tok}"})
        assert resp.status_code == 403, path

    assert client.post(
        f"/api/v1/platform/companies/{biz.id}/state",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"state": "suspended", "reason": "forged attempt"},
    ).status_code == 403

    # Denial must emit immutable audit records.
    denied_events = [e for e in repo.events if e.result == "denied" and e.action == "platform.access"]
    assert len(denied_events) >= 10


def test_ceo_mfa_and_session_age_enforcement(ceo_env) -> None:
    client, auth, repo, settings = ceo_env
    ceo_id = auth.seed_user("ceo@example.com", "Password123!", "CEO")
    repo.upsert_user(ceo_id, "ceo@example.com", "CEO")
    repo.bind_platform_ceo(ceo_id)

    settings.CEO_REQUIRE_MFA = True
    aal1_tok = _mint_ceo_jwt(ceo_id, "ceo@example.com", aal="aal1")
    aal2_tok = _mint_ceo_jwt(
        ceo_id, "ceo@example.com", aal="aal2", amr=[{"method": "password"}, {"method": "totp"}]
    )

    # AAL1 denied when CEO_REQUIRE_MFA=True
    res_aal1 = client.get("/api/v1/platform/overview", headers={"Authorization": f"Bearer {aal1_tok}"})
    assert res_aal1.status_code == 403
    assert "AAL2" in res_aal1.json()["detail"]

    # AAL2 succeeds
    res_aal2 = client.get("/api/v1/platform/overview", headers={"Authorization": f"Bearer {aal2_tok}"})
    assert res_aal2.status_code == 200

    # Stale session iat > max age denied with 401
    stale_tok = _mint_ceo_jwt(
        ceo_id,
        "ceo@example.com",
        aal="aal2",
        amr=[{"method": "totp"}],
        iat_delta=timedelta(hours=-10),
    )
    res_stale = client.get("/api/v1/platform/overview", headers={"Authorization": f"Bearer {stale_tok}"})
    assert res_stale.status_code == 401


def test_ceo_dashboard_real_counts_and_suspensions(ceo_env) -> None:
    client, auth, repo, _ = ceo_env
    ceo_id = auth.seed_user("ceo@example.com", "Password123!", "CEO")
    repo.upsert_user(ceo_id, "ceo@example.com", "CEO")
    repo.bind_platform_ceo(ceo_id)
    ceo_tok = _mint_ceo_jwt(ceo_id, "ceo@example.com", aal="aal2", amr=[{"method": "totp"}])

    # /auth/me identifies CEO without requiring a tenant membership
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ceo_tok}"}).json()
    assert me["is_platform_ceo"] is True
    assert me["recommended_destination"] == "/platform"

    # Empty dashboard starts at exact zeroes (never fabricated)
    empty_ov = client.get("/api/v1/platform/overview", headers={"Authorization": f"Bearer {ceo_tok}"}).json()
    assert empty_ov["total_companies"] == 0
    assert empty_ov["active_projects"] == 0

    # Seed one company & owner
    owner_id = auth.seed_user("owner@acme.io", "Password123!", "Acme Owner")
    biz, _ = repo.create_business_with_owner(owner_id, "owner@acme.io", "Acme Owner", "Acme Corp", "Tech")
    owner_tok = mint_test_jwt(owner_id, "owner@acme.io", "Acme Owner")

    ov = client.get("/api/v1/platform/overview", headers={"Authorization": f"Bearer {ceo_tok}"}).json()
    assert ov["total_companies"] == 1
    assert ov["active_companies"] == 1
    assert ov["company_admins"] == 1

    # CEO cannot suspend self
    assert client.post(
        f"/api/v1/platform/users/{ceo_id}/state",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"state": "suspended", "reason": "self test"},
    ).status_code == 409

    # CEO suspends company -> owner requests fail immediately
    comp_hold = client.post(
        f"/api/v1/platform/companies/{biz.id}/state",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"state": "suspended", "reason": "compliance hold"},
    )
    assert comp_hold.status_code == 200
    assert comp_hold.json()["lifecycle_state"] == "suspended"
    assert client.get(
        "/api/v1/clients",
        headers={"Authorization": f"Bearer {owner_tok}", "X-Business-Id": str(biz.id)},
    ).status_code == 403

    # Lift company hold, suspend user globally -> owner blocked everywhere cleanly
    client.post(
        f"/api/v1/platform/companies/{biz.id}/state",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"state": "active", "reason": "hold cleared"},
    )
    user_susp = client.post(
        f"/api/v1/platform/users/{owner_id}/state",
        headers={"Authorization": f"Bearer {ceo_tok}"},
        json={"state": "suspended", "reason": "account compromise"},
    )
    assert user_susp.status_code == 200
    assert client.get("/api/v1/clients", headers={"Authorization": f"Bearer {owner_tok}"}).status_code in (401, 403)
    me_susp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {owner_tok}"}).json()
    assert me_susp["account_state"] == "suspended"
    assert me_susp["memberships"] == []
