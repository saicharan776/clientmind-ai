"""Synthetic tests only. SQL is inspected as text, never submitted."""
import asyncio
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException
from jwt.exceptions import PyJWKClientConnectionError

from app.core import security
from app.core.config import Settings
from app.database.supabase_client import SupabaseWorkspaceRepository
from app.services.hindsight_service import provision_bank_for_new_business
from tests.fakes import register_and_approve_workspace
from tests.test_memory import memory_env, _headers
from tests.test_migrations import REQUIRED_TABLES

DB = Path(__file__).resolve().parents[2] / "database"
MIG = DB / "migrations"


@pytest.fixture(scope="module", params=["ES256", "RS256"])
def signing(request):
    def generate():
        if request.param == "ES256":
            return ec.generate_private_key(ec.SECP256R1())
        return rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return request.param, generate(), generate()


@pytest.mark.parametrize("case,code", [
    ("valid", 200), ("wrong", 401), ("missing", 401), ("expired", 401),
    ("signature", 401), ("jwks", 503), ("wrong_audience", 401),
])
def test_project_issuer(monkeypatch, signing, case, code):
    alg, key, other = signing
    project = "https://offline-project.supabase.co"
    settings = Settings(_env_file=None, APP_ENV="test", SUPABASE_URL=project + "/",
                        SUPABASE_ANON_KEY="fixture", SUPABASE_SERVICE_ROLE_KEY="fixture-admin")
    now = datetime.now(timezone.utc)
    claims = dict(iss=project + "/auth/v1", sub=str(uuid4()), email="owner@example.test",
                  aud="authenticated", exp=now + timedelta(minutes=1))
    if case == "missing":
        del claims["iss"]
    if case == "wrong":
        claims["iss"] = "https://other.supabase.co/auth/v1"
    if case == "wrong_audience":
        claims["aud"] = "other"
    if case == "expired":
        claims["exp"] = now - timedelta(seconds=10)
    mock = MagicMock()
    mock.get_signing_key_from_jwt.return_value = SimpleNamespace(key=key.public_key())
    if case == "jwks":
        mock.get_signing_key_from_jwt.side_effect = PyJWKClientConnectionError("offline")
    lookup = MagicMock(return_value=mock)
    monkeypatch.setattr(security, "_get_jwk_client", lookup)
    token = jwt.encode(claims, other if case == "signature" else key, algorithm=alg)
    if code == 200:
        assert str(security.verify_supabase_jwt(token, settings).user_id) == claims["sub"]
    else:
        with pytest.raises(HTTPException) as error:
            security.verify_supabase_jwt(token, settings)
        assert error.value.status_code == code
    lookup.assert_called_once_with(project + "/auth/v1/.well-known/jwks.json")


def test_workspace_creation_uses_one_rpc():
    repo = object.__new__(SupabaseWorkspaceRepository)
    repo._db = MagicMock()
    now = datetime.now(timezone.utc)
    def rpc(name, args):
        assert name == "create_workspace_with_owner"
        row = dict(id=args["p_id"], name=args["p_name"], slug=args["p_slug"],
                   hindsight_bank_id="biz_" + args["p_id"], created_by=args["p_owner"],
                   created_at=now, updated_at=now, retention_days=365, bank_status="pending")
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=[row]))
    repo._db.rpc.side_effect = rpc
    owner = uuid4()
    business, membership = repo.create_business_with_owner(owner, "a@example.test", "Owner", "Studio")
    assert membership.business_id == business.id and business.created_by == owner
    assert business.bank_status == membership.bank_status == "pending"
    repo._db.rpc.assert_called_once()
    repo._db.table.assert_not_called()


def test_invite_conflict_does_not_write_membership_separately():
    repo = object.__new__(SupabaseWorkspaceRepository)
    repo._db = MagicMock()
    repo._db.rpc.return_value.execute.return_value.data = []
    with pytest.raises(HTTPException) as exc:
        repo.accept_invitation(uuid4(), "a@example.test", "Test", "synthetic")
    assert exc.value.status_code == 409
    repo._db.rpc.assert_called_once()
    repo._db.table.assert_not_called()


def test_bank_failure_and_retry(memory_env):
    http, auth, repo, gateway = memory_env
    gateway.should_fail = True
    registration = register_and_approve_workspace(http, auth, repo, email="test@studio.ai",
        password="TestPass123!", full_name="Test Owner", business_name="Studio")
    workspace = registration["workspace"]
    assert workspace["bank_status"] == "failed"
    assert repo.memory_audits[0].status == "failed"
    headers = _headers(registration["access_token"], workspace["business_id"])
    gateway.should_fail = False
    url = "/api/v1/businesses/current/retry-bank"
    for _ in range(2):
        answer = http.post(url, headers=headers)
        assert answer.status_code == 200 and answer.json()["bank_status"] == "ready"
    assert len(repo.businesses) == len(repo.members) == len(gateway.banks) == 1
    assert list(gateway.banks) == [workspace["hindsight_bank_id"]]
    assert [a.status for a in repo.memory_audits] == ["success", "failed"]


@pytest.mark.parametrize("response", [None, {}, {"bank_id": "different"}, {"bank_id": "offline", "success": False}])
def test_unconfirmed_bank_does_not_report_ready(response):
    gateway = SimpleNamespace(ensure_bank=AsyncMock(return_value=response))
    repo = MagicMock()
    state = asyncio.run(provision_bank_for_new_business(
        repo, gateway, uuid4(), "offline", "Test", uuid4()))
    assert state == "failed"
    assert repo.record_memory_audit.call_args.kwargs["status"] == "failed"


def test_no_gateway_keeps_pending():
    assert asyncio.run(provision_bank_for_new_business(
        MagicMock(), None, uuid4(), "offline", "Studio", uuid4())) == "pending"


def sql(name):
    return (MIG / name).read_text(encoding="utf8").lower()


def test_scope_and_retention_contract():
    text = sql("0006_tenant_integrity.sql")
    assert "audit_client foreign key(client_id,business_id) references public.clients(id,business_id) on delete restrict" in text
    assert "notification_client foreign key(client_id,business_id) references public.clients(id,business_id) on delete set null (client_id)" in text
    assert text.count("foreign key(interaction_id,business_id,client_id)") == 2
    assert "deferrable initially deferred" in text and "one_owner_per_business" in text
    assert "document_path check" in text and "alter column file_sha256 set not null" in text
    assert "audit_bank foreign key(business_id,hindsight_bank_id)" in text


def test_role_and_rpc_contract():
    lock = sql("0001a_lock_application_tables.sql")
    helpers = sql("0002a_lock_helpers.sql")
    service = sql("0007_service_operations.sql")
    for table in REQUIRED_TABLES:
        assert "public." + table in lock.split("from public, anon")[0]
    assert lock.count("enable row level security") == 1
    assert helpers.count("set search_path = ''") == 5
    assert service.count("security invoker set search_path = ''") == 5
    assert "grant delete on public.client_assignments to service_role" in service
    assert "p_share boolean default false" in service
    assert "and extraction_status='extracted'" in service
    assert "trg_bank_state after insert" in service
    assert "on conflict(id)" in service and "for update" in service
    assert not re.search(r"grant[^;]+\bto\s+(public|authenticated|anon)\b", service)


def test_sql_files_lexical_balance_and_read_only_checks():
    for path in [*MIG.glob("*.sql"), *DB.glob("*staging.sql"), *DB.glob("check-6.2C*.sql")]:
        text = re.sub(r"--[^\n]*", "", path.read_text(encoding="utf8")).strip()
        assert text.endswith(";"), path.name
        for tag in set(re.findall(r"\$\w*\$", text)):
            assert text.count(tag) % 2 == 0, path.name
        stripped = re.sub(r"'(?:''|[^'])*'", "", text)
        assert "'" not in stripped and stripped.count("(") == stripped.count(")"), path.name
        if path.parent == DB:
            assert not re.search(r"\b(insert|delete|update|truncate|grant|revoke|alter|drop|create|execute)\b", stripped, re.I), path.name


def test_verifier_matches_migration_inventory():
    baseline_files = [p for p in sorted(MIG.glob("*.sql")) if p.name[:4] <= "0010"]
    definitions = "\n".join(p.read_text(encoding="utf8").lower() for p in baseline_files)
    checkpoint = (DB / "verify-staging.sql").read_text(encoding="utf8")
    after = (DB / "check-6.2C-after-0005.sql").read_text(encoding="utf8")
    final = (DB / "check-6.2C-final.sql").read_text(encoding="utf8")
    policies = set(re.findall(r"create policy (\w+) on public", definitions))
    assert len(policies) == 23
    for script in [checkpoint, after, final]:
        expected = policies if script == checkpoint else policies - {"businesses_insert_authenticated"}
        policy_list = script.split("policies(name,tbl) as (values")[1].split("), triggers")[0]
        assert set(re.findall(r"\('([a-z_]+)',", policy_list)) == expected
        assert "has_any_column_privilege" in script and "storage RLS" in script
    for kind, pattern, count in [
        ("table", r"create table if not exists public\.(\w+)", 12),
        ("index", r"create (?:unique )?index (?:if not exists )?(\w+)", 22),
        ("function", r"create (?:or replace )?function public\.(\w+)", 12),
    ]:
        names = set(re.findall(pattern, definitions))
        assert len(names) == count
        assert names == set(re.findall(r"\('" + kind + r"',\s*'(\w+)'\)", final))
    for fname in ("0006_tenant_integrity.sql", "0008_inviter_lifecycle_and_atomic_ops.sql"):
        corrective = sql(fname)
        for name in re.findall(r"(?<!drop )constraint (\w+)", corrective):
            assert "'" + name + "'" in final
    assert "confdelsetcols" in final and "condeferred" in final
    assert "service column update" in final and "old signature" in final
