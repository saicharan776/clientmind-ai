"""Phase 6.2C.3 regression tests: inviter integrity, verifier retention, final verifier, and partial-write recovery."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
import pytest

from app.core.config import Settings, get_settings
from app.api import deps
from app.database.supabase_client import SupabaseWorkspaceRepository
from app.main import create_application
from app.schemas.business import ClientCreateRequest
from app.services.hindsight_service import MemoryService, provision_bank_for_new_business
from tests.fakes import FakeHindsightGateway, InMemoryAuthGateway, InMemoryWorkspaceRepository, TEST_JWT_SECRET
from tests.test_memory import _headers

DB = Path(__file__).resolve().parents[2] / "database"
MIG = DB / "migrations"


def _sql(name: str) -> str:
    return (MIG / name).read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------------------
# 1. SQL Contracts: Inviter Integrity, Verifier Retention & Final Check
# ---------------------------------------------------------------------------


def test_inviter_integrity_and_verifier_retention_sql_contract() -> None:
    text = _sql("0008_inviter_lifecycle_and_atomic_ops.sql")
    assert "drop constraint if exists business_members_invited_by_fkey" in text
    assert (
        "add constraint membership_inviter foreign key (business_id, invited_by)\n"
        "  references public.business_members(business_id, user_id)\n"
        "  on delete set null (invited_by)"
        in text
    )
    assert "drop constraint if exists documents_verified_by_fkey" in text
    assert "drop constraint if exists document_verifier" in text
    assert (
        "add constraint document_verifier foreign key (business_id, verified_by)\n"
        "  references public.business_members(business_id, user_id)\n"
        "  on delete restrict"
        in text
    )
    assert "create function public.create_client_with_assignment(" in text
    assert "security invoker set search_path = ''" in text
    assert "from public, anon, authenticated, service_role" in text
    assert "grant execute on function public.create_client_with_assignment" in text
    assert not re.search(r"grant[^;]+\bto\s+(public|authenticated|anon)\b", text)


def test_final_verifier_covers_all_phase_623_requirements() -> None:
    final = (DB / "check-6.2C-final.sql").read_text(encoding="utf-8")
    for marker in (
        "'membership_inviter'",
        "'document_verifier'",
        "'service non-rpc execute'",
        "'auth trigger owner permissions'",
        "'service column access'",
        "'wrong trigger handler or timing'",
        "'generated column'",
        "'create_client_with_assignment'",
        "'business_members_invited_by_fkey'",
        "'documents_verified_by_fkey'",
        "p.proowner is distinct from",
        "p.prorettype=to_regtype(v.ret)",
        "p.proargnames=v.args",
        "pg_get_expr(indpred,indrelid) like '%role = ''owner''%'",
        "select 'public.notifications' where exists(select 1 from public.notifications)",
    ):
        assert marker in final, f"Missing marker in check-6.2C-final.sql: {marker}"


# ---------------------------------------------------------------------------
# 2. Inviter & Workspace Acceptance Contracts
# ---------------------------------------------------------------------------


def test_owner_creation_leaves_inviter_null_and_invite_keeps_inviter(monkeypatch) -> None:
    repo = InMemoryWorkspaceRepository()
    auth = InMemoryAuthGateway()
    test_app = create_application()
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon",
        SUPABASE_SERVICE_ROLE_KEY="service",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
    )
    test_app.dependency_overrides.update(
        {
            get_settings: lambda: settings,
            deps.get_auth_gateway: lambda: auth,
            deps.get_workspace_repo: lambda: repo,
            deps.get_optional_hindsight_gateway: lambda: None,
        }
    )

    with TestClient(test_app) as http:
        reg = http.post(
            "/api/v1/auth/register",
            json={
                "email": "owner@studio.io",
                "password": "Password123!",
                "full_name": "Initial Owner",
                "business_name": "Studio Zero",
            },
        ).json()
        owner_id = reg["user"]["id"]
        biz_id = reg["workspace"]["business_id"]
        tok_owner = reg["access_token"]

        from uuid import UUID

        owner_member = repo.members[(UUID(biz_id), UUID(owner_id))]
        assert owner_member.get("invited_by") is None

        inv = http.post(
            "/api/v1/businesses/current/invitations",
            headers=_headers(tok_owner, biz_id),
            json={"email": "staff@studio.io", "role": "employee"},
        ).json()
        assert inv["status"] == "pending"

        # Accept sets membership within the same business
        emp_reg_uid = auth.seed_user("staff@studio.io", "StaffPass123!", "Staff Member")
        login = http.post(
            "/api/v1/auth/login",
            json={"email": "staff@studio.io", "password": "StaffPass123!"},
        ).json()
        acc = http.post(
            "/api/v1/businesses/invitations/accept",
            headers=_headers(login["access_token"]),
            json={"token": inv["invite_token"]},
        )
        assert acc.status_code == 200
        assert acc.json()["business_id"] == biz_id
        emp_member = repo.members[(UUID(biz_id), emp_reg_uid)]
        assert emp_member["invited_by"] == UUID(owner_id)


# ---------------------------------------------------------------------------
# 3. Partial-Write Recovery: Client Creation, Upload Cleanup, Bank Retry
# ---------------------------------------------------------------------------


def test_create_client_uses_atomic_rpc_without_separate_assignment_call() -> None:
    repo = object.__new__(SupabaseWorkspaceRepository)
    repo._db = MagicMock()
    now = datetime.now(timezone.utc)
    biz_id = uuid4()
    actor_id = uuid4()

    def fake_rpc(name: str, params: dict):
        assert name == "create_client_with_assignment"
        assert params["p_business"] == str(biz_id)
        assert params["p_actor"] == str(actor_id)
        assert params["p_auto_assign"] is True
        row = {
            "id": params["p_id"],
            "business_id": str(biz_id),
            "name": params["p_name"],
            "email": params["p_email"],
            "phone": params["p_phone"],
            "company_name": params["p_company"],
            "industry": params["p_industry"],
            "status": "active",
            "portal_user_id": None,
            "notes": params["p_notes"],
            "created_by": str(actor_id),
            "created_at": now,
            "updated_at": now,
        }
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=[row]))

    repo._db.rpc.side_effect = fake_rpc
    created = repo.create_client(
        business_id=biz_id,
        created_by=actor_id,
        payload=ClientCreateRequest(name="Acme Corp", email="cto@acme.io"),
        auto_assign_creator=True,
    )
    assert created.name == "Acme Corp"
    repo._db.rpc.assert_called_once()
    repo._db.table.assert_not_called()


def test_create_client_rpc_failures_do_not_leave_orphans() -> None:
    repo = object.__new__(SupabaseWorkspaceRepository)
    repo._db = MagicMock()
    repo._db.rpc.return_value.execute.side_effect = APIError(
        {"message": "Staff membership required", "code": "42501"}
    )
    with pytest.raises(HTTPException) as err_403:
        repo.create_client(uuid4(), uuid4(), ClientCreateRequest(name="Blocked"), True)
    assert err_403.value.status_code == 403

    repo._db.rpc.return_value.execute.side_effect = None
    repo._db.rpc.return_value.execute.return_value.data = []
    with pytest.raises(HTTPException) as err_502:
        repo.create_client(uuid4(), uuid4(), ClientCreateRequest(name="Unknown"), True)
    assert err_502.value.status_code == 502


def test_document_upload_deterministic_path_orphan_reconcile_and_cleanup() -> None:
    repo = InMemoryWorkspaceRepository()
    auth = InMemoryAuthGateway()
    test_app = create_application()
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon",
        SUPABASE_SERVICE_ROLE_KEY="service",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
    )
    test_app.dependency_overrides.update(
        {
            get_settings: lambda: settings,
            deps.get_auth_gateway: lambda: auth,
            deps.get_workspace_repo: lambda: repo,
            deps.get_optional_hindsight_gateway: lambda: None,
        }
    )

    with TestClient(test_app) as http:
        reg = http.post(
            "/api/v1/auth/register",
            json={
                "email": "docs@studio.io",
                "password": "Password123!",
                "full_name": "Docs Owner",
                "business_name": "Docs Studio",
            },
        ).json()
        headers = _headers(reg["access_token"], reg["workspace"]["business_id"])
        cid = http.post("/api/v1/clients", headers=headers, json={"name": "Doc Client"}).json()["id"]

        repo._db = MagicMock()
        table = repo._db.table.return_value
        table.select.return_value.eq.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
        bucket = repo._db.storage.from_.return_value

        # Case 1: Transport failure during DB insert cleans up uploaded Storage object & returns 502
        table.insert.return_value.execute.side_effect = RuntimeError("db timeout")
        res_fail = http.post(
            f"/api/v1/clients/{cid}/documents",
            headers=headers,
            files={"file": ("retry.txt", b"Deterministic payload")},
        )
        assert res_fail.status_code == 502
        uploaded_path = bucket.upload.call_args.args[0]
        assert re.fullmatch(
            rf"{reg['workspace']['business_id']}/{cid}/[a-f0-9]{{8}}-[a-f0-9]{{4}}-[a-f0-9]{{4}}-[a-f0-9]{{4}}-[a-f0-9]{{12}}\.txt",
            uploaded_path,
        )
        bucket.remove.assert_called_once_with([uploaded_path])

        # Case 2: Retry encounters prior unreferenced Storage orphan (409 on upload) -> removes orphan, uploads same deterministic path, inserts DB row
        bucket.reset_mock()
        table.insert.return_value.execute.side_effect = None
        table.insert.return_value.execute.return_value.data = [{"extraction_status": "extracted"}]
        bucket.upload.side_effect = [RuntimeError("409 The resource already exists"), None]
        res_ok = http.post(
            f"/api/v1/clients/{cid}/documents",
            headers=headers,
            files={"file": ("retry.txt", b"Deterministic payload")},
        )
        assert res_ok.status_code == 200
        assert bucket.upload.call_count == 2
        retry_path = bucket.upload.call_args_list[0].args[0]
        assert retry_path == uploaded_path
        bucket.remove.assert_called_once_with([uploaded_path])


def test_bank_provisioning_reconciles_existing_remote_and_prevents_duplicate_retry() -> None:
    repo = InMemoryWorkspaceRepository()
    owner_id = uuid4()
    biz, _ = repo.create_business_with_owner(owner_id, "owner@bank.io", "Owner", "Bank Studio")
    gateway = FakeHindsightGateway()

    # Simulate remote Hindsight already created the bank earlier, while ensure_bank times out now
    gateway.banks[biz.hindsight_bank_id] = {"bank_id": biz.hindsight_bank_id, "name": biz.name}

    async def flaky_ensure(*args, **kwargs):
        raise TimeoutError("transient timeout after remote create")

    gateway.ensure_bank = flaky_ensure  # type: ignore[method-assign]

    status_after = asyncio.run(
        provision_bank_for_new_business(
            repo=repo,
            gateway=gateway,
            business_id=biz.id,
            bank_id=biz.hindsight_bank_id,
            business_name=biz.name,
            actor_user_id=owner_id,
        )
    )
    assert status_after == "ready"
    assert repo.businesses[biz.id].bank_status == "ready"
    assert repo.memory_audits[0].status == "success"

    # Once ready, concurrent/subsequent calls skip remote ensure_bank completely
    ensure_spy = AsyncMock()
    gateway.ensure_bank = ensure_spy  # type: ignore[method-assign]

    async def run_concurrent():
        svc = MemoryService(repo=repo, gateway=gateway)
        await asyncio.gather(
            svc.provision_business_bank(biz.id, biz.hindsight_bank_id, biz.name, owner_id),
            svc.provision_business_bank(biz.id, biz.hindsight_bank_id, biz.name, owner_id),
        )

    asyncio.run(run_concurrent())
    ensure_spy.assert_not_called()
