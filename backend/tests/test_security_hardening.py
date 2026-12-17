from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
import jwt
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError
import pytest
from supabase_auth.errors import (
    AuthApiError,
    AuthInvalidJwtError,
    AuthSessionMissingError,
)

from app.api import deps
from app.api.v1 import activity
from app.core import security
from app.core.config import Settings, get_settings
from app.core.security import verify_supabase_jwt
from app.database import supabase_client
from app.database.supabase_client import SupabaseAuthGateway
from app.main import create_application
from tests.browser_fixture import LocalModel, TestDatabase as OfflineDatabase
from tests.fakes import (
    FakeHindsightGateway,
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    mint_test_jwt,
)


def _offline_settings(**overrides) -> Settings:
    params = {
        "_env_file": None,
        "APP_ENV": "test",
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_ANON_KEY": "sb_publishable_offline_test_key",
        "SUPABASE_SERVICE_ROLE_KEY": "sb_secret_offline_test_key",
        "SUPABASE_JWT_SECRET": TEST_JWT_SECRET,
        "HINDSIGHT_API_KEY": "hsk-offline-test-key",
        "HINDSIGHT_BASE_URL": "https://api.hindsight.vectorize.io",
        "GROQ_API_KEY": "gsk-offline-test-key",
    }
    params.update(overrides)
    return Settings(**params)


def _headers(token: str, business_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if business_id:
        headers["X-Business-Id"] = business_id
    return headers


def _mint_asymmetric_jwt(
    private_key,
    algorithm: str,
    kid: str,
    user_id=None,
    email: str = "asym@example.com",
    expires_delta: timedelta = timedelta(minutes=15),
    audience: str = "authenticated",
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id or uuid4()),
        "email": email,
        "aud": audience,
        "iss": "https://example.supabase.co/auth/v1",
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "user_metadata": {"full_name": "Asym User"},
    }
    return jwt.encode(
        payload,
        private_key,
        algorithm=algorithm,
        headers={"kid": kid},
    )


# ---------------------------------------------------------------------------
# 1. Supabase Logout Tests
# ---------------------------------------------------------------------------


def _build_gateway_with_mock_clients(monkeypatch):
    anon_client = MagicMock()
    admin_client = MagicMock()

    monkeypatch.setattr(supabase_client, "_new_anon_client", lambda url, key: anon_client)
    monkeypatch.setattr(supabase_client, "_cached_admin_client", lambda url, key: admin_client)

    settings = _offline_settings()
    gateway = SupabaseAuthGateway(settings)
    return gateway, anon_client, admin_client


def test_supabase_sign_out_uses_admin_client_and_not_anon(monkeypatch) -> None:
    gateway, anon_client, admin_client = _build_gateway_with_mock_clients(monkeypatch)
    token = mint_test_jwt(uuid4(), "user@example.com")

    gateway.sign_out(token)

    admin_client.auth.admin.sign_out.assert_called_once_with(token, scope="local")
    anon_client.auth.admin.sign_out.assert_not_called()


def test_supabase_sign_out_constructs_distinct_anon_and_admin_clients(monkeypatch) -> None:
    captured_anon = []
    captured_admin = []

    def fake_anon(url, key):
        captured_anon.append((url, key))
        return MagicMock()

    def fake_admin(url, key):
        captured_admin.append((url, key))
        return MagicMock()

    monkeypatch.setattr(supabase_client, "_new_anon_client", fake_anon)
    monkeypatch.setattr(supabase_client, "_cached_admin_client", fake_admin)

    settings = _offline_settings()
    gateway = SupabaseAuthGateway(settings)

    assert captured_anon == [(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)]
    assert captured_admin == [(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)]
    assert gateway._anon is not gateway._admin


@pytest.mark.parametrize(
    "exc",
    [
        RuntimeError("connection reset"),
        AuthApiError("upstream error", 500, "unexpected_failure"),
        AuthApiError("missing service role", 403, "not_admin"),
    ],
)
def test_supabase_sign_out_upstream_failure_returns_502(monkeypatch, exc) -> None:
    gateway, _, admin_client = _build_gateway_with_mock_clients(monkeypatch)
    admin_client.auth.admin.sign_out.side_effect = exc

    with pytest.raises(HTTPException) as err:
        gateway.sign_out("valid-looking-token")

    assert err.value.status_code == 502
    assert err.value.detail == "Supabase session revocation failed"


@pytest.mark.parametrize(
    ("token", "exc"),
    [
        ("", None),
        ("   ", None),
        ("valid-jwt", AuthInvalidJwtError("invalid jwt")),
        ("valid-jwt", AuthSessionMissingError()),
        ("valid-jwt", AuthApiError("session missing", 404, "session_not_found")),
        ("valid-jwt", AuthApiError("expired", 401, "bad_jwt")),
        ("valid-jwt", AuthApiError("forbidden session", 403, "session_not_found")),
    ],
)
def test_supabase_sign_out_invalid_or_expired_session_returns_401(
    monkeypatch, token: str, exc
) -> None:
    gateway, _, admin_client = _build_gateway_with_mock_clients(monkeypatch)
    if exc is not None:
        admin_client.auth.admin.sign_out.side_effect = exc

    with pytest.raises(HTTPException) as err:
        gateway.sign_out(token)

    assert err.value.status_code == 401
    assert err.value.detail == "Invalid or expired session"


def test_logout_endpoint_success_failure_and_invalid_session(monkeypatch) -> None:
    gateway, anon_client, admin_client = _build_gateway_with_mock_clients(monkeypatch)
    repo = InMemoryWorkspaceRepository()
    test_app = create_application()
    settings = _offline_settings()
    test_app.dependency_overrides.update(
        {
            get_settings: lambda: settings,
            deps.get_auth_gateway: lambda: gateway,
            deps.get_workspace_repo: lambda: repo,
        }
    )

    uid = uuid4()
    valid_token = mint_test_jwt(uid, "logout@example.com")
    expired_token = mint_test_jwt(uid, "logout@example.com", expires_delta=timedelta(minutes=-2))

    with TestClient(test_app) as client:
        # Missing/malformed/expired tokens fail JWT validation before calling Supabase
        assert client.post("/api/v1/auth/logout").status_code == 401
        assert (
            client.post("/api/v1/auth/logout", headers=_headers("bad.token.value")).status_code
            == 401
        )
        assert (
            client.post("/api/v1/auth/logout", headers=_headers(expired_token)).status_code
            == 401
        )
        admin_client.auth.admin.sign_out.assert_not_called()

        # Successful logout invokes admin sign_out
        ok = client.post("/api/v1/auth/logout", headers=_headers(valid_token))
        assert ok.status_code == 200
        assert ok.json()["message"] == "Logged out successfully."
        admin_client.auth.admin.sign_out.assert_called_once_with(valid_token, scope="local")
        anon_client.auth.admin.sign_out.assert_not_called()

        # Revoked session on Supabase returns 401
        admin_client.auth.admin.sign_out.side_effect = AuthApiError(
            "session revoked", 401, "session_not_found"
        )
        revoked = client.post("/api/v1/auth/logout", headers=_headers(valid_token))
        assert revoked.status_code == 401

        # Upstream outage on Supabase returns 502
        admin_client.auth.admin.sign_out.side_effect = RuntimeError("timeout")
        outage = client.post("/api/v1/auth/logout", headers=_headers(valid_token))
        assert outage.status_code == 502


# ---------------------------------------------------------------------------
# 2. JWT Verification Tests (ES256, RS256, HS256, JWKS caching, rejections)
# ---------------------------------------------------------------------------


def test_jwt_es256_rs256_and_jwks_caching(monkeypatch) -> None:
    security._get_jwk_client.cache_clear()
    ec_priv = ec.generate_private_key(ec.SECP256R1())
    rsa_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    ec_jwk = json.loads(ECAlgorithm.to_jwk(ec_priv.public_key()))
    ec_jwk.update({"kid": "ec-kid-1", "use": "sig", "alg": "ES256"})
    rsa_jwk = json.loads(RSAAlgorithm.to_jwk(rsa_priv.public_key()))
    rsa_jwk.update({"kid": "rsa-kid-1", "use": "sig", "alg": "RS256"})
    jwk_set_payload = {"keys": [ec_jwk, rsa_jwk]}

    fetch_calls = 0

    def fake_fetch_data(self):
        nonlocal fetch_calls
        fetch_calls += 1
        self.jwk_set_cache.put(jwk_set_payload)
        return jwk_set_payload

    monkeypatch.setattr(security.PyJWKClient, "fetch_data", fake_fetch_data)

    settings = _offline_settings(SUPABASE_JWT_SECRET="")
    uid = uuid4()

    es_token = _mint_asymmetric_jwt(ec_priv, "ES256", "ec-kid-1", user_id=uid, email="es@test.io")
    rs_token = _mint_asymmetric_jwt(rsa_priv, "RS256", "rsa-kid-1", user_id=uid, email="rs@test.io")

    es_user = verify_supabase_jwt(es_token, settings)
    rs_user = verify_supabase_jwt(rs_token, settings)
    es_user_repeat = verify_supabase_jwt(es_token, settings)

    assert es_user.user_id == uid and es_user.email == "es@test.io"
    assert rs_user.user_id == uid and rs_user.email == "rs@test.io"
    assert es_user_repeat.user_id == uid
    # Both JWK set caching and cached PyJWKClient keep JWKS HTTP fetches to 1
    assert fetch_calls == 1

    # Expired ES256 token rejected
    expired_es = _mint_asymmetric_jwt(
        ec_priv, "ES256", "ec-kid-1", expires_delta=timedelta(minutes=-1)
    )
    with pytest.raises(HTTPException) as err_exp:
        verify_supabase_jwt(expired_es, settings)
    assert err_exp.value.status_code == 401

    # Invalid signature (signed with wrong EC key under valid kid) rejected
    other_ec = ec.generate_private_key(ec.SECP256R1())
    bad_sig_es = _mint_asymmetric_jwt(other_ec, "ES256", "ec-kid-1")
    with pytest.raises(HTTPException) as err_sig:
        verify_supabase_jwt(bad_sig_es, settings)
    assert err_sig.value.status_code == 401

    # Unknown kid triggers PyJWKClientError -> handled cleanly as 401 (not 500)
    unknown_kid = _mint_asymmetric_jwt(ec_priv, "ES256", "unknown-kid")
    with pytest.raises(HTTPException) as err_kid:
        verify_supabase_jwt(unknown_kid, settings)
    assert err_kid.value.status_code == 401


def test_jwt_hs256_unsigned_unsupported_and_missing_config(monkeypatch) -> None:
    security._get_jwk_client.cache_clear()
    settings = _offline_settings()
    uid = uuid4()

    # Valid HS256
    hs_token = mint_test_jwt(uid, "hs@test.io", "HS User")
    assert verify_supabase_jwt(hs_token, settings).user_id == uid

    # Unsigned alg=none token must be rejected with 401
    unsigned_token = jwt.encode(
        {
            "sub": str(uid),
            "email": "none@test.io",
            "aud": "authenticated",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        key="",
        algorithm="none",
    )
    with pytest.raises(HTTPException) as err_none:
        verify_supabase_jwt(unsigned_token, settings)
    assert err_none.value.status_code == 401

    # Unsupported algorithm (including bogus HS999 or PS256) rejected with 401
    bogus_header_token = "eyJhbGciOiJIUzk5OSIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjMifQ.sig"
    with pytest.raises(HTTPException) as err_bogus:
        verify_supabase_jwt(bogus_header_token, settings)
    assert err_bogus.value.status_code == 401

    rsa_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ps_token = _mint_asymmetric_jwt(rsa_priv, "PS256", "ps-kid")
    with pytest.raises(HTTPException) as err_ps:
        verify_supabase_jwt(ps_token, settings)
    assert err_ps.value.status_code == 401

    # Missing HS256 secret returns 503
    no_secret = _offline_settings(SUPABASE_JWT_SECRET="")
    with pytest.raises(HTTPException) as err_no_hs:
        verify_supabase_jwt(hs_token, no_secret)
    assert err_no_hs.value.status_code == 503

    # Missing Supabase config for RS256/ES256 returns 503
    no_supabase = _offline_settings(SUPABASE_URL="", SUPABASE_ANON_KEY="", SUPABASE_SERVICE_ROLE_KEY="")
    rs_token = _mint_asymmetric_jwt(rsa_priv, "RS256", "rsa-kid")
    with pytest.raises(HTTPException) as err_no_jwks:
        verify_supabase_jwt(rs_token, no_supabase)
    assert err_no_jwks.value.status_code == 503

    # JWKS connection error returns 503 cleanly
    class FailingJwkClient:
        def get_signing_key_from_jwt(self, _token: str):
            raise PyJWKClientConnectionError("jwks unreachable")

    monkeypatch.setattr(security, "_get_jwk_client", lambda _url: FailingJwkClient())
    with pytest.raises(HTTPException) as err_conn:
        verify_supabase_jwt(rs_token, settings)
    assert err_conn.value.status_code == 503


# ---------------------------------------------------------------------------
# 3. End-to-End Tenant & Role Isolation Matrix (All Resource Domains)
# ---------------------------------------------------------------------------


def test_full_tenant_and_role_isolation_across_endpoints(monkeypatch) -> None:
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    repo._db = OfflineDatabase()
    memory = FakeHindsightGateway()
    settings = _offline_settings()

    monkeypatch.setattr(activity, "AsyncGroq", LocalModel)
    LocalModel.calls.clear()

    test_app = create_application()
    test_app.dependency_overrides.update(
        {
            get_settings: lambda: settings,
            deps.get_auth_gateway: lambda: auth,
            deps.get_workspace_repo: lambda: repo,
            deps.get_hindsight_gateway: lambda: memory,
            deps.get_optional_hindsight_gateway: lambda: memory,
        }
    )

    with TestClient(test_app) as http:
        # Provision Business A and Business B
        owner_a = http.post(
            "/api/v1/auth/register",
            json={
                "email": "owner-a@alpha.io",
                "password": "Password123!",
                "full_name": "Owner A",
                "business_name": "Alpha Studio",
            },
        ).json()
        owner_b = http.post(
            "/api/v1/auth/register",
            json={
                "email": "owner-b@beta.io",
                "password": "Password123!",
                "full_name": "Owner B",
                "business_name": "Beta Studio",
            },
        ).json()

        tok_a = owner_a["access_token"]
        biz_a = owner_a["workspace"]["business_id"]
        tok_b = owner_b["access_token"]
        biz_b = owner_b["workspace"]["business_id"]

        # Owner A creates assigned client & unassigned client
        c_assigned = http.post(
            "/api/v1/clients",
            headers=_headers(tok_a, biz_a),
            json={"name": "Client Assigned", "notes": "INTERNAL STAFF SECRET"},
        ).json()["id"]
        c_unassigned = http.post(
            "/api/v1/clients",
            headers=_headers(tok_a, biz_a),
            json={"name": "Client Unassigned", "notes": "UNASSIGNED SECRET"},
        ).json()["id"]
        c_b = http.post(
            "/api/v1/clients",
            headers=_headers(tok_b, biz_b),
            json={"name": "Beta Client", "notes": "BETA SECRET"},
        ).json()["id"]

        # Owner A invites Employee + Portal Client (for c_assigned)
        emp_inv = http.post(
            "/api/v1/businesses/current/invitations",
            headers=_headers(tok_a, biz_a),
            json={"email": "emp@alpha.io", "role": "employee"},
        ).json()
        cli_inv = http.post(
            "/api/v1/businesses/current/invitations",
            headers=_headers(tok_a, biz_a),
            json={"email": "portal@client.io", "role": "client", "client_id": c_assigned},
        ).json()

        emp_uid = auth.seed_user("emp@alpha.io", "Password123!", "Employee A")
        tok_emp = mint_test_jwt(emp_uid, "emp@alpha.io", "Employee A")
        assert (
            http.post(
                "/api/v1/businesses/invitations/accept",
                headers=_headers(tok_emp),
                json={"token": emp_inv["invite_token"]},
            ).status_code
            == 200
        )

        cli_uid = auth.seed_user("portal@client.io", "Password123!", "Portal Client")
        tok_cli = mint_test_jwt(cli_uid, "portal@client.io", "Portal Client")
        assert (
            http.post(
                "/api/v1/businesses/invitations/accept",
                headers=_headers(tok_cli),
                json={"token": cli_inv["invite_token"]},
            ).status_code
            == 200
        )

        # Assign Employee to c_assigned only
        assert (
            http.post(
                "/api/v1/businesses/current/assignments",
                headers=_headers(tok_a, biz_a),
                json={"client_id": c_assigned, "user_id": str(emp_uid)},
            ).status_code
            == 201
        )

        # Owner creates shared & internal interactions, document, commitment, and AI session on c_assigned
        assert (
            http.post(
                f"/api/v1/clients/{c_assigned}/interactions",
                headers=_headers(tok_a, biz_a),
                json={
                    "channel": "notes",
                    "content": "SHARED milestone update",
                    "is_shared_with_client": True,
                },
            ).status_code
            == 200
        )
        assert (
            http.post(
                f"/api/v1/clients/{c_assigned}/interactions",
                headers=_headers(tok_a, biz_a),
                json={
                    "channel": "notes",
                    "content": "INTERNAL margin discussion",
                    "is_shared_with_client": False,
                },
            ).status_code
            == 200
        )
        doc = http.post(
            f"/api/v1/clients/{c_assigned}/documents",
            headers=_headers(tok_a, biz_a),
            files={"file": ("scope.txt", b"Client scope text")},
        ).json()
        assert (
            http.post(
                f"/api/v1/clients/{c_assigned}/documents/{doc['id']}/approve",
                headers=_headers(tok_a, biz_a),
                json={"channel": "notes", "content": "Verified scope text"},
            ).status_code
            == 200
        )
        assert (
            http.post(
                f"/api/v1/clients/{c_assigned}/commitments",
                headers=_headers(tok_a, biz_a),
                json={"title": "SHARED deliverable", "is_shared_with_client": True},
            ).status_code
            == 200
        )
        internal_task = http.post(
            f"/api/v1/clients/{c_assigned}/commitments",
            headers=_headers(tok_a, biz_a),
            json={"title": "INTERNAL review", "is_shared_with_client": False},
        ).json()
        assert (
            http.post(
                f"/api/v1/clients/{c_assigned}/ask",
                headers=_headers(tok_a, biz_a),
                json={"query": "Summarize scope"},
            ).status_code
            == 200
        )

        # --- Owner accesses own business ---
        assert len(http.get("/api/v1/clients", headers=_headers(tok_a, biz_a)).json()) == 2
        assert http.get("/api/v1/businesses/current/members", headers=_headers(tok_a, biz_a)).status_code == 200
        assert http.get("/api/v1/memory/audit", headers=_headers(tok_a, biz_a)).status_code == 200

        # --- Employee accesses assigned client ---
        assert http.get(f"/api/v1/clients/{c_assigned}", headers=_headers(tok_emp, biz_a)).status_code == 200
        assert http.get(f"/api/v1/clients/{c_assigned}/activity", headers=_headers(tok_emp, biz_a)).status_code == 200
        assert http.get(f"/api/v1/clients/{c_assigned}/summary", headers=_headers(tok_emp, biz_a)).status_code == 200
        assert http.get(f"/api/v1/clients/{c_assigned}/memories", headers=_headers(tok_emp, biz_a)).status_code == 200
        assert (
            http.patch(
                f"/api/v1/clients/{c_assigned}/commitments/{internal_task['id']}?status=completed",
                headers=_headers(tok_emp, biz_a),
            ).status_code
            == 200
        )

        # --- Employee denied on unassigned client across all endpoints ---
        for method, path, kwargs in [
            ("GET", f"/api/v1/clients/{c_unassigned}", {}),
            ("PATCH", f"/api/v1/clients/{c_unassigned}", {"json": {"name": "X", "status": "active"}}),
            ("GET", f"/api/v1/clients/{c_unassigned}/activity", {}),
            ("GET", f"/api/v1/clients/{c_unassigned}/summary", {}),
            ("POST", f"/api/v1/clients/{c_unassigned}/interactions", {"json": {"content": "x"}}),
            ("POST", f"/api/v1/clients/{c_unassigned}/commitments", {"json": {"title": "x"}}),
            ("POST", f"/api/v1/clients/{c_unassigned}/documents", {"files": {"file": ("a.txt", b"abc")}}),
            ("POST", f"/api/v1/clients/{c_unassigned}/ask", {"json": {"query": "hi"}}),
            ("GET", f"/api/v1/clients/{c_unassigned}/memories", {}),
            ("POST", "/api/v1/memory/recall", {"json": {"client_id": c_unassigned, "query": "hi"}}),
            ("POST", "/api/v1/memory/reflect", {"json": {"client_id": c_unassigned, "query": "hi"}}),
            ("GET", f"/api/v1/memory/audit?client_id={c_unassigned}", {}),
        ]:
            assert (
                http.request(method, path, headers=_headers(tok_emp, biz_a), **kwargs).status_code
                == 403
            ), f"Expected 403 for unassigned employee on {method} {path}"

        # --- Client portal: shared info only, internal info denied or stripped ---
        portal_client = http.get(f"/api/v1/clients/{c_assigned}", headers=_headers(tok_cli, biz_a))
        assert portal_client.status_code == 200
        assert portal_client.json()["notes"] is None

        portal_activity = http.get(
            f"/api/v1/clients/{c_assigned}/activity", headers=_headers(tok_cli, biz_a)
        ).json()
        assert set(portal_activity.keys()) == {"interactions", "commitments", "documents"}
        assert portal_activity["documents"] == []
        assert [i["content"] for i in portal_activity["interactions"]] == ["SHARED milestone update"]
        assert [c["title"] for c in portal_activity["commitments"]] == ["SHARED deliverable"]

        portal_summary = http.get(
            f"/api/v1/clients/{c_assigned}/summary", headers=_headers(tok_cli, biz_a)
        ).json()
        assert portal_summary["interactions"] == 1
        assert portal_summary["open"] == 1

        portal_memories = http.get(
            f"/api/v1/clients/{c_assigned}/memories", headers=_headers(tok_cli, biz_a)
        ).json()
        assert all("portal_visible:true" in item["tags"] for item in portal_memories["items"])
        assert all("INTERNAL margin" not in item["text"] for item in portal_memories["items"])

        assert (
            http.post(
                "/api/v1/memory/retain",
                headers=_headers(tok_cli, biz_a),
                json={
                    "client_id": c_assigned,
                    "source_type": "portal",
                    "is_shared_with_client": True,
                    "content": "Portal client shared feedback",
                },
            ).status_code
            == 200
        )

        base = f"/api/v1/clients/{c_assigned}"
        shared_doc = http.post(base + "/documents", headers=_headers(tok_a, biz_a),
                               files={"file": ("shared.txt", b"unreviewed version")}).json()
        assert http.get(base + "/activity", headers=_headers(tok_cli, biz_a)).json()["documents"] == []
        response = http.post(base + "/documents/" + shared_doc["id"] + "/approve",
                             headers=_headers(tok_a, biz_a),
                             json={"content": "Approved text only", "is_shared_with_client": True})
        assert response.status_code == 200
        visible = http.get(base + "/activity", headers=_headers(tok_cli, biz_a)).json()["documents"]
        assert len(visible) == 1 and visible[0]["extracted_text"] == "Approved text only"
        assert set(visible[0]) <= {"id", "file_name", "file_type", "verified_at", "extracted_text"}

        # Client denied on internal/staff endpoints & other clients
        for method, path, kwargs in [
            ("GET", f"/api/v1/clients/{c_unassigned}", {}),
            ("PATCH", f"/api/v1/clients/{c_assigned}", {"json": {"name": "Hack", "status": "active"}}),
            ("POST", f"/api/v1/clients/{c_assigned}/interactions", {"json": {"content": "x"}}),
            ("POST", f"/api/v1/clients/{c_assigned}/commitments", {"json": {"title": "x"}}),
            ("PATCH", f"/api/v1/clients/{c_assigned}/commitments/{internal_task['id']}?status=completed", {}),
            ("POST", f"/api/v1/clients/{c_assigned}/documents", {"files": {"file": ("a.txt", b"abc")}}),
            ("POST", f"/api/v1/clients/{c_assigned}/documents/{doc['id']}/approve", {"json": {"content": "x"}}),
            ("POST", f"/api/v1/clients/{c_assigned}/ask", {"json": {"query": "secret"}}),
            (
                "POST",
                "/api/v1/memory/retain",
                {
                    "json": {
                        "client_id": c_assigned,
                        "source_type": "manual",
                        "is_shared_with_client": False,
                        "content": "internal",
                    }
                },
            ),
            ("GET", "/api/v1/memory/audit", {}),
            ("GET", "/api/v1/businesses/current/members", {}),
            ("POST", "/api/v1/businesses/current/invitations", {"json": {"email": "x@y.com", "role": "employee"}}),
        ]:
            assert (
                http.request(method, path, headers=_headers(tok_cli, biz_a), **kwargs).status_code
                == 403
            ), f"Expected 403 for client role on {method} {path}"

        # --- Cross-business isolation: Business A cannot access Business B ---
        for method, path, headers, kwargs in [
            ("GET", "/api/v1/clients", _headers(tok_a, biz_b), {}),
            ("GET", "/api/v1/businesses/current", _headers(tok_a, biz_b), {}),
            ("GET", "/api/v1/businesses/current/members", _headers(tok_a, biz_b), {}),
            ("GET", f"/api/v1/clients/{c_b}", _headers(tok_a, biz_a), {}),
            ("GET", f"/api/v1/clients/{c_b}/activity", _headers(tok_a, biz_a), {}),
            ("GET", f"/api/v1/clients/{c_b}/summary", _headers(tok_a, biz_a), {}),
            ("POST", f"/api/v1/clients/{c_b}/interactions", _headers(tok_a, biz_a), {"json": {"content": "x"}}),
            ("POST", f"/api/v1/clients/{c_b}/documents", _headers(tok_a, biz_a), {"files": {"file": ("x.txt", b"abc")}}),
            ("POST", f"/api/v1/clients/{c_b}/ask", _headers(tok_a, biz_a), {"json": {"query": "secret"}}),
            ("GET", f"/api/v1/clients/{c_b}/memories", _headers(tok_a, biz_a), {}),
            ("POST", "/api/v1/memory/recall", _headers(tok_a, biz_a), {"json": {"client_id": c_b, "query": "secret"}}),
            ("POST", "/api/v1/memory/reflect", _headers(tok_a, biz_a), {"json": {"client_id": c_b, "query": "secret"}}),
            ("GET", f"/api/v1/memory/audit?client_id={c_b}", _headers(tok_a, biz_a), {}),
        ]:
            assert (
                http.request(method, path, headers=headers, **kwargs).status_code == 403
            ), f"Expected 403 for cross-business {method} {path}"
