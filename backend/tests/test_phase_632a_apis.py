"""Offline tests for Phase 6.3.2A endpoints (zero DB migrations, zero live calls)."""

from __future__ import annotations

from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
import pytest

from app.api.deps import (
    get_auth_gateway,
    get_optional_hindsight_gateway,
    get_workspace_repo,
)
from app.core.config import Settings, get_settings
from app.database.supabase_client import SupabaseWorkspaceRepository
from app.main import app
from app.schemas.auth import WorkspaceContext
from app.schemas.memory import MemoryRecallRequest, MemoryRetainRequest
from app.services.hindsight_service import MemoryService
from tests.fakes import (
    FakeHindsightGateway,
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
)


@pytest.fixture()
def api_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    hindsight = FakeHindsightGateway()
    settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="service-test-key",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
        HINDSIGHT_API_KEY="hsk-test-key",
        HINDSIGHT_BASE_URL="https://api.hindsight.vectorize.io",
    )

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_gateway] = lambda: auth
    app.dependency_overrides[get_workspace_repo] = lambda: repo
    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: hindsight

    with TestClient(app) as client:
        yield client, auth, repo, hindsight, settings

    app.dependency_overrides.clear()


def _headers(token: str, business_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if business_id:
        headers["X-Business-Id"] = business_id
    return headers


def _setup_workspace_roles(client: TestClient, auth: InMemoryAuthGateway, repo: InMemoryWorkspaceRepository):
    reg1 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner1@agency.ai",
            "password": "Password123!",
            "full_name": "Owner One",
            "business_name": "Alpha Agency",
        },
    ).json()
    b1_id = reg1["workspace"]["business_id"]
    o1_tok = reg1["access_token"]

    # Second isolated business
    reg2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner2@peer.ai",
            "password": "Password123!",
            "full_name": "Owner Two",
            "business_name": "Beta Peer",
        },
    ).json()
    b2_id = reg2["workspace"]["business_id"]
    o2_tok = reg2["access_token"]

    # Clients in Business 1: client_assigned & client_unassigned
    c_assigned = client.post(
        "/api/v1/clients",
        headers=_headers(o1_tok, b1_id),
        json={"name": "Assigned Client", "notes": "Internal owner note"},
    ).json()
    c_unassigned = client.post(
        "/api/v1/clients",
        headers=_headers(o1_tok, b1_id),
        json={"name": "Unassigned Client", "notes": "Confidential B1"},
    ).json()

    # Employee in Business 1 assigned ONLY to c_assigned
    auth.seed_user("emp1@agency.ai", "Password123!", "Emp One")
    emp_login = client.post("/api/v1/auth/login", json={"email": "emp1@agency.ai", "password": "Password123!"}).json()
    emp_tok = emp_login["access_token"]
    inv_emp = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(o1_tok, b1_id),
        json={"email": "emp1@agency.ai", "role": "employee"},
    ).json()
    client.post(
        "/api/v1/businesses/invitations/accept",
        headers=_headers(emp_tok),
        json={"token": inv_emp["invite_token"]},
    )
    client.post(
        "/api/v1/businesses/current/assignments",
        headers=_headers(o1_tok, b1_id),
        json={"client_id": c_assigned["id"], "user_id": emp_login["user"]["id"]},
    )

    # Portal user linked to c_assigned
    auth.seed_user("portal@client.ai", "Password123!", "Portal User")
    port_login = client.post("/api/v1/auth/login", json={"email": "portal@client.ai", "password": "Password123!"}).json()
    port_tok = port_login["access_token"]
    inv_port = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(o1_tok, b1_id),
        json={"email": "portal@client.ai", "role": "client", "client_id": c_assigned["id"]},
    ).json()
    client.post(
        "/api/v1/businesses/invitations/accept",
        headers=_headers(port_tok),
        json={"token": inv_port["invite_token"]},
    )

    return {
        "b1": b1_id,
        "b2": b2_id,
        "o1": o1_tok,
        "o2": o2_tok,
        "emp": emp_tok,
        "portal": port_tok,
        "c_assigned": c_assigned["id"],
        "c_unassigned": c_unassigned["id"],
    }


def test_delete_client_soft_archive_and_rbac(api_env) -> None:
    client, _, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)
    cid = env["c_assigned"]

    # Create a pending portal invite for c_unassigned to verify revocation on deletion
    pending_inv = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(env["o1"], env["b1"]),
        json={"email": "pending-portal@client.ai", "role": "client", "client_id": env["c_unassigned"]},
    ).json()

    # Missing auth / invalid ID / non-owner roles / cross-business denied
    assert client.delete(f"/api/v1/clients/{cid}").status_code == 401
    assert client.delete("/api/v1/clients/not-a-uuid", headers=_headers(env["o1"], env["b1"])).status_code == 422
    assert client.delete(f"/api/v1/clients/{cid}", headers=_headers(env["emp"], env["b1"])).status_code == 403
    assert client.delete(f"/api/v1/clients/{cid}", headers=_headers(env["portal"], env["b1"])).status_code == 403
    assert client.delete(f"/api/v1/clients/{cid}", headers=_headers(env["o2"], env["b2"])).status_code == 404
    assert client.delete(f"/api/v1/clients/{cid}", headers=_headers(env["o2"], env["b1"])).status_code == 403

    # Owner soft-deletes c_unassigned and verifies pending invite revoked
    del_res = client.delete(f"/api/v1/clients/{env['c_unassigned']}", headers=_headers(env["o1"], env["b1"]))
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "archived"
    assert del_res.json()["deleted_at"] is not None

    # Repeated delete returns 404 safely
    assert client.delete(f"/api/v1/clients/{env['c_unassigned']}", headers=_headers(env["o1"], env["b1"])).status_code == 404
    # Pending portal invite for deleted client was revoked
    invs = client.get("/api/v1/businesses/current/invitations", headers=_headers(env["o1"], env["b1"])).json()
    matched = [i for i in invs if i["id"] == pending_inv["id"]]
    assert matched[0]["status"] == "revoked"

    # Owner soft-deletes c_assigned -> removes assignment, preserves audit history
    assert client.delete(f"/api/v1/clients/{cid}", headers=_headers(env["o1"], env["b1"])).status_code == 200
    assert client.get(f"/api/v1/clients/{cid}", headers=_headers(env["o1"], env["b1"])).status_code == 403
    assert client.get(f"/api/v1/clients/{uuid4()}", headers=_headers(env["o1"], env["b1"])).status_code == 403


def test_invitations_list_and_revoke_security(api_env) -> None:
    client, _, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)

    # Create pending invite
    created = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(env["o1"], env["b1"]),
        json={"email": "newstaff@agency.ai", "role": "employee"},
    ).json()
    inv_id = created["id"]

    # Auth / RBAC / cross-business checks on list
    assert client.get("/api/v1/businesses/current/invitations").status_code == 401
    assert client.get("/api/v1/businesses/current/invitations", headers=_headers(env["emp"], env["b1"])).status_code == 403
    assert client.get("/api/v1/businesses/current/invitations", headers=_headers(env["portal"], env["b1"])).status_code == 403
    assert client.get("/api/v1/businesses/current/invitations", headers=_headers(env["o2"], env["b1"])).status_code == 403

    # Owner sees business-scoped list without secrets or token_hash
    b1_list = client.get("/api/v1/businesses/current/invitations", headers=_headers(env["o1"], env["b1"]))
    assert b1_list.status_code == 200
    assert all("token_hash" not in item and item["invite_token"] is None for item in b1_list.json())
    assert any(item["id"] == inv_id and item["status"] == "pending" for item in b1_list.json())

    # Business 2 does not see Business 1 invitations
    b2_list = client.get("/api/v1/businesses/current/invitations", headers=_headers(env["o2"], env["b2"])).json()
    assert b2_list == []

    # Invalid ID / missing / RBAC / cross-business on revoke
    assert client.post(f"/api/v1/businesses/current/invitations/{inv_id}/revoke").status_code == 401
    assert client.post(
        "/api/v1/businesses/current/invitations/bad-uuid/revoke",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 422
    assert client.post(
        f"/api/v1/businesses/current/invitations/{inv_id}/revoke",
        headers=_headers(env["emp"], env["b1"]),
    ).status_code == 403
    assert client.post(
        f"/api/v1/businesses/current/invitations/{inv_id}/revoke",
        headers=_headers(env["portal"], env["b1"]),
    ).status_code == 403
    assert client.post(
        f"/api/v1/businesses/current/invitations/{inv_id}/revoke",
        headers=_headers(env["o2"], env["b2"]),
    ).status_code == 404
    assert client.post(
        f"/api/v1/businesses/current/invitations/{uuid4()}/revoke",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 404

    # Cannot revoke already accepted invitation
    accepted_inv = next(i for i in b1_list.json() if i["status"] == "accepted")
    assert client.post(
        f"/api/v1/businesses/current/invitations/{accepted_inv['id']}/revoke",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 409

    # Owner revokes pending invitation; repeated revoke returns 409 safely
    revoked = client.post(
        f"/api/v1/businesses/current/invitations/{inv_id}/revoke",
        headers=_headers(env["o1"], env["b1"]),
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert revoked.json()["invite_token"] is None
    assert client.post(
        f"/api/v1/businesses/current/invitations/{inv_id}/revoke",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 409


@pytest.mark.asyncio
async def test_dashboard_overview_tenant_and_employee_scoping(api_env) -> None:
    client, _, repo, hindsight = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)

    # Seed memory audit records for assigned AND unassigned clients
    svc = MemoryService(repo=repo, gateway=hindsight)
    o1_ctx = WorkspaceContext(
        user_id=repo.members[(next(iter(repo.businesses)), next(u for u in repo.users if repo.users[u].email == "owner1@agency.ai"))]["user_id"],
        email="owner1@agency.ai",
        full_name="Owner One",
        business_id=next(b for b in repo.businesses if str(b) == env["b1"]),
        business_name="Alpha Agency",
        hindsight_bank_id=f"biz_{env['b1']}",
        role="owner",
    )
    await svc.retain(
        o1_ctx,
        MemoryRetainRequest(client_id=env["c_assigned"], content="Assigned budget 25000", category="budget", source_type="manual"),
    )
    await svc.retain(
        o1_ctx,
        MemoryRetainRequest(client_id=env["c_unassigned"], content="Secret unassigned budget", category="budget", source_type="manual"),
    )
    await svc.recall(o1_ctx, MemoryRecallRequest(client_id=env["c_unassigned"], query="budget"))

    # Archive c_unassigned so active + archived counts diverge cleanly
    client.delete(f"/api/v1/clients/{env['c_unassigned']}", headers=_headers(env["o1"], env["b1"]))

    assert client.get("/api/v1/dashboard/overview").status_code == 401
    assert client.get("/api/v1/dashboard/overview", headers=_headers(env["portal"], env["b1"])).status_code == 403
    assert client.get("/api/v1/dashboard/overview", headers=_headers(env["o2"], env["b1"])).status_code == 403

    owner_ov = client.get("/api/v1/dashboard/overview", headers=_headers(env["o1"], env["b1"]))
    assert owner_ov.status_code == 200
    owner_body = owner_ov.json()
    assert owner_body["clients"] == {"total": 1, "active": 1, "inactive": 0, "archived": 1}
    assert owner_body["memory"]["retained"] == 2
    assert owner_body["memory"]["recalled"] == 1

    # Employee sees ONLY assigned client and assigned memory audits (never unassigned!)
    emp_ov = client.get("/api/v1/dashboard/overview", headers=_headers(env["emp"], env["b1"]))
    assert emp_ov.status_code == 200
    emp_body = emp_ov.json()
    assert emp_body["clients"] == {"total": 1, "active": 1, "inactive": 0, "archived": 0}
    assert emp_body["memory"]["retained"] == 1
    assert emp_body["memory"]["recalled"] == 0

    # Cross-business owner sees 0 clients and ONLY Business 2's own create_bank audit (zero B1 leaks)
    b2_ov = client.get("/api/v1/dashboard/overview", headers=_headers(env["o2"], env["b2"])).json()
    assert b2_ov["clients"]["total"] == 0
    assert b2_ov["memory"]["total_events"] == 1
    assert b2_ov["memory"]["retained"] == 0
    assert b2_ov["memory"]["recalled"] == 0
    assert all(ev["business_id"] == env["b2"] for ev in b2_ov["memory"]["recent"])


def test_commitment_approval_and_task_creation(api_env) -> None:
    client, _, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)
    cid = env["c_assigned"]
    com_id = str(uuid4())

    repo._db = MagicMock()
    table = repo._db.table.return_value
    insert = table.insert.return_value
    insert.execute.return_value.data = [{"id": com_id, "status": "awaiting_approval", "requires_approval": True}]

    create_res = client.post(
        f"/api/v1/clients/{cid}/commitments",
        headers=_headers(env["emp"], env["b1"]),
        json={"title": "Send proposal", "description": "Revised deck", "requires_approval": True},
    )
    assert create_res.status_code == 200
    inserted_payload = table.insert.call_args.args[0]
    assert inserted_payload["requires_approval"] is True
    assert inserted_payload["status"] == "awaiting_approval"
    assert inserted_payload["description"] == "Revised deck"

    # RBAC, missing auth, bad UUID, extra field validation
    url = f"/api/v1/clients/{cid}/commitments/{com_id}/approval"
    assert client.post(url, json={"decision": "approve"}).status_code == 401
    assert client.post(
        f"/api/v1/clients/{cid}/commitments/bad/approval",
        headers=_headers(env["o1"], env["b1"]),
        json={"decision": "approve"},
    ).status_code == 422
    assert client.post(
        url,
        headers=_headers(env["o1"], env["b1"]),
        json={"decision": "approve", "extra": 1},
    ).status_code == 422
    assert client.post(url, headers=_headers(env["emp"], env["b1"]), json={"decision": "approve"}).status_code == 403
    assert client.post(url, headers=_headers(env["portal"], env["b1"]), json={"decision": "approve"}).status_code == 403
    assert client.post(
        f"/api/v1/clients/{env['c_unassigned']}/commitments/{com_id}/approval",
        headers=_headers(env["emp"], env["b1"]),
        json={"decision": "approve"},
    ).status_code == 403
    assert client.post(url, headers=_headers(env["o2"], env["b2"]), json={"decision": "approve"}).status_code == 403

    # Owner approve succeeds atomically
    upd = table.update.return_value
    upd.eq.return_value = upd
    upd.in_.return_value = upd
    upd.execute.return_value.data = [{"id": com_id, "status": "approved", "requires_approval": True}]
    ok_res = client.post(url, headers=_headers(env["o1"], env["b1"]), json={"decision": "approve"})
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "approved"
    assert table.update.call_args.args[0]["status"] == "approved"

    # Concurrent / duplicate approval returns 409 when update matches 0 rows & status already approved
    upd.execute.return_value.data = []
    sel = table.select.return_value
    sel.eq.return_value = sel
    sel.limit.return_value = sel
    sel.execute.return_value.data = [{"id": com_id, "status": "approved", "requires_approval": True}]
    assert client.post(url, headers=_headers(env["o1"], env["b1"]), json={"decision": "approve"}).status_code == 409

    # Reject on requires_approval=False returns 409; missing row returns 404
    sel.execute.return_value.data = [{"id": com_id, "status": "pending", "requires_approval": False}]
    assert client.post(url, headers=_headers(env["o1"], env["b1"]), json={"decision": "reject"}).status_code == 409
    sel.execute.return_value.data = []
    assert client.post(url, headers=_headers(env["o1"], env["b1"]), json={"decision": "reject"}).status_code == 404


def test_secure_document_download_rbac_and_integrity(api_env) -> None:
    client, _, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)
    cid = env["c_assigned"]
    doc_id = str(uuid4())
    file_uuid = str(uuid4())
    raw_bytes = b"%PDF-1.4 verified client brief"
    valid_path = f"{env['b1']}/{cid}/{file_uuid}.pdf"

    repo._db = MagicMock()
    sel = repo._db.table.return_value.select.return_value
    sel.eq.return_value = sel
    sel.limit.return_value = sel
    sel.execute.return_value.data = [
        {
            "id": doc_id,
            "business_id": env["b1"],
            "client_id": cid,
            "file_name": "../Secret; Brief.pdf",
            "file_type": "pdf",
            "file_size_bytes": len(raw_bytes),
            "file_sha256": sha256(raw_bytes).hexdigest(),
            "storage_path": valid_path,
            "extraction_status": "extracted",
            "is_shared_with_client": False,
        }
    ]
    repo._db.storage.from_.return_value.download.return_value = raw_bytes

    dl_url = f"/api/v1/clients/{cid}/documents/{doc_id}/download"
    assert client.get(dl_url).status_code == 401
    assert client.get(f"/api/v1/clients/{cid}/documents/bad-uuid/download", headers=_headers(env["o1"], env["b1"])).status_code == 422
    assert client.get(f"/api/v1/clients/{env['c_unassigned']}/documents/{doc_id}/download", headers=_headers(env["emp"], env["b1"])).status_code == 403
    assert client.get(dl_url, headers=_headers(env["o2"], env["b2"])).status_code == 403

    # Portal denied when not shared or not verified
    assert client.get(dl_url, headers=_headers(env["portal"], env["b1"])).status_code == 403
    sel.execute.return_value.data[0]["is_shared_with_client"] = True
    assert client.get(dl_url, headers=_headers(env["portal"], env["b1"])).status_code == 403  # still extraction_status='extracted'

    # Staff (owner & assigned employee) can download verified or extracted document safely
    res_emp = client.get(dl_url, headers=_headers(env["emp"], env["b1"]))
    assert res_emp.status_code == 200
    assert res_emp.content == raw_bytes
    assert res_emp.headers["x-content-type-options"] == "nosniff"
    assert ".." not in res_emp.headers["content-disposition"]

    # Portal succeeds ONLY once verified AND shared
    sel.execute.return_value.data[0]["extraction_status"] = "verified"
    res_portal = client.get(dl_url, headers=_headers(env["portal"], env["b1"]))
    assert res_portal.status_code == 200
    assert res_portal.content == raw_bytes

    # Path traversal or mismatched storage path fails closed with 502 without touching storage
    repo._db.storage.from_.reset_mock()
    sel.execute.return_value.data[0]["storage_path"] = f"{env['b2']}/{cid}/{file_uuid}.pdf"
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 502
    repo._db.storage.from_.assert_not_called()

    # SHA-256 or byte size corruption fails closed with 502
    sel.execute.return_value.data[0]["storage_path"] = valid_path
    repo._db.storage.from_.return_value.download.return_value = b"corrupted"
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 502

    # Missing document returns 404
    sel.execute.return_value.data = []
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 404


def test_supabase_repository_methods_and_error_handling() -> None:
    settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon",
        SUPABASE_SERVICE_ROLE_KEY="service",
    )
    repo = SupabaseWorkspaceRepository(settings)
    repo._db = MagicMock()
    table = repo._db.table.return_value

    # Verify list_invitations never selects token_hash
    sel = table.select.return_value
    sel.eq.return_value = sel
    sel.order.return_value = sel
    sel.limit.return_value = sel
    sel.execute.return_value.data = [
        {
            "id": str(uuid4()),
            "business_id": str(uuid4()),
            "email": "a@b.com",
            "role": "employee",
            "client_id": None,
            "status": "pending",
            "expires_at": "2027-01-01T00:00:00+00:00",
        }
    ]
    invs = repo.list_invitations(uuid4(), status_filter="pending")
    assert len(invs) == 1
    assert "token_hash" not in table.select.call_args.args[0]

    # DB APIError maps cleanly to 502 without leaking details
    sel.execute.side_effect = APIError({"message": "db down", "code": "500"})
    with pytest.raises(HTTPException) as exc_info:
        repo.list_invitations(uuid4())
    assert exc_info.value.status_code == 502
