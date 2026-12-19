"""Phase 6.3.2E final backend hardening tests (offline only)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import random
import threading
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
from app.main import app
from app.schemas.auth import WorkspaceContext
from tests.fakes import (
    FakeHindsightGateway,
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    mint_test_jwt,
    submit_and_approve_company,
)
from tests.test_phase_632a_apis import _headers, _setup_workspace_roles
from tests.test_phase_632c_remediation import _StatefulPostgrestDB, _supabase_repo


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


def test_portal_user_multiple_businesses_isolation(api_env) -> None:
    client, auth, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, auth, repo)

    # Same portal user owns a separate second business (and has an active client there).
    auth.seed_user("portal@client.ai", "Password123!", "Portal User") if "portal@client.ai" not in auth.users_by_email else None
    portal_login = client.post(
        "/api/v1/auth/login",
        json={"email": "portal@client.ai", "password": "Password123!"},
    ).json()
    p_tok = portal_login["access_token"]
    portal_uid = portal_login["user"]["id"]

    b_own = submit_and_approve_company(
        client,
        auth,
        repo,
        applicant_token=p_tok,
        business_name="Portal Own Studio",
    )
    b_own_id = b_own["id"]
    own_client = client.post(
        "/api/v1/clients",
        headers=_headers(p_tok, b_own_id),
        json={"name": "Own Business Client"},
    ).json()

    # Archive user's client record inside Business 1 ONLY.
    assert client.delete(
        f"/api/v1/clients/{env['c_assigned']}",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 200

    # Business 1 portal membership is suspended -> 403.
    assert client.get("/api/v1/businesses/current", headers=_headers(p_tok, env["b1"])).status_code == 403
    assert client.get("/api/v1/clients", headers=_headers(p_tok, env["b1"])).status_code == 403

    # Business 2 (other business membership) remains completely active!
    assert client.get("/api/v1/businesses/current", headers=_headers(p_tok, b_own_id)).status_code == 200
    b_own_clients = client.get("/api/v1/clients", headers=_headers(p_tok, b_own_id))
    assert b_own_clients.status_code == 200
    assert [c["id"] for c in b_own_clients.json()] == [own_client["id"]]

    # Verify same isolation in SupabaseWorkspaceRepository query predicates.
    db = _StatefulPostgrestDB()
    b1, b2, c1 = uuid4(), uuid4(), uuid4()
    db.tables["clients"].append(
        {"id": str(c1), "business_id": str(b1), "status": "active", "portal_user_id": portal_uid, "deleted_at": None}
    )
    db.tables["business_members"].extend(
        [
            {"id": str(uuid4()), "business_id": str(b1), "user_id": portal_uid, "role": "client", "status": "active"},
            {"id": str(uuid4()), "business_id": str(b2), "user_id": portal_uid, "role": "client", "status": "active"},
            {"id": str(uuid4()), "business_id": str(b2), "user_id": portal_uid, "role": "owner", "status": "active"},
        ]
    )
    supa_repo = _supabase_repo(db)
    assert supa_repo.archive_client(b1, c1) is not None
    statuses = {(m["business_id"], m["role"]): m["status"] for m in db.tables["business_members"]}
    assert statuses[(str(b1), "client")] == "suspended"
    assert statuses[(str(b2), "client")] == "active"
    assert statuses[(str(b2), "owner")] == "active"


def test_true_concurrent_archival_race() -> None:
    biz_id, cid, emp_id, portal_id = uuid4(), uuid4(), uuid4(), uuid4()
    db = _StatefulPostgrestDB()
    db.tables["clients"].append(
        {"id": str(cid), "business_id": str(biz_id), "status": "active", "portal_user_id": str(portal_id), "deleted_at": None}
    )
    db.tables["business_invitations"].append(
        {
            "id": str(uuid4()),
            "business_id": str(biz_id),
            "email": "p@c.ai",
            "role": "client",
            "client_id": str(cid),
            "status": "pending",
            "expires_at": "2028-01-01T00:00:00+00:00",
        }
    )
    db.tables["client_assignments"].append(
        {"id": str(uuid4()), "business_id": str(biz_id), "client_id": str(cid), "user_id": str(emp_id), "assigned_by": str(emp_id), "created_at": "2026-01-01T00:00:00+00:00"}
    )
    db.tables["business_members"].append(
        {"id": str(uuid4()), "business_id": str(biz_id), "user_id": str(portal_id), "role": "client", "status": "active"}
    )
    # Force both threads to read deleted_at=None simultaneously before either updates clients.
    db.barriers[("clients", "select")] = threading.Barrier(2)

    repo = _supabase_repo(db)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(repo.archive_client, biz_id, cid)
        f2 = pool.submit(repo.archive_client, biz_id, cid)
        results = [f1.result(), f2.result()]

    winners = [r for r in results if r is not None]
    losers = [r for r in results if r is None]
    assert len(winners) == 1
    assert len(losers) == 1
    assert winners[0].status == "archived"
    assert db.tables["clients"][0]["deleted_at"] is not None
    assert db.tables["business_invitations"][0]["status"] == "revoked"
    assert db.tables["client_assignments"] == []
    assert db.tables["business_members"][0]["status"] == "suspended"


def test_archive_rollback_restores_all_links_and_handles_rollback_failure() -> None:
    biz_id, cid, emp_id, portal_id = uuid4(), uuid4(), uuid4(), uuid4()
    inv_id = str(uuid4())
    asg_id = str(uuid4())

    def _seed() -> _StatefulPostgrestDB:
        db = _StatefulPostgrestDB()
        db.tables["clients"].append(
            {"id": str(cid), "business_id": str(biz_id), "status": "inactive", "portal_user_id": str(portal_id), "deleted_at": None}
        )
        db.tables["business_members"].append(
            {"id": str(uuid4()), "business_id": str(biz_id), "user_id": str(portal_id), "role": "client", "status": "active"}
        )
        db.tables["business_invitations"].append(
            {"id": inv_id, "business_id": str(biz_id), "email": "p@c.ai", "role": "client", "client_id": str(cid), "status": "pending", "expires_at": "2028-01-01T00:00:00+00:00"}
        )
        db.tables["client_assignments"].append(
            {"id": asg_id, "business_id": str(biz_id), "client_id": str(cid), "user_id": str(emp_id), "assigned_by": str(emp_id), "created_at": "2026-01-01T00:00:00+00:00"}
        )
        return db

    # 1. Failure at EVERY individual archive step restores ALL mutated tables cleanly!
    for fail_op in [
        ("clients", "update"),
        ("business_invitations", "select"),
        ("client_assignments", "select"),
        ("business_members", "update"),
        ("business_invitations", "update"),
        ("client_assignments", "delete"),
    ]:
        db = _seed()
        repo = _supabase_repo(db)
        db.fail_once.append(fail_op)
        with pytest.raises(HTTPException) as exc:
            repo.archive_client(biz_id, cid)
        assert exc.value.status_code == 502
        assert db.tables["clients"][0]["deleted_at"] is None
        assert db.tables["clients"][0]["status"] == "inactive"
        assert db.tables["business_members"][0]["status"] == "active"
        assert db.tables["business_invitations"][0]["status"] == "pending"
        assert db.tables["client_assignments"][0]["id"] == asg_id
        assert db.tables["client_assignments"][0]["user_id"] == str(emp_id)

    class _NthFailDB(_StatefulPostgrestDB):
        def __init__(self, nth_failures: dict[tuple[str, str], int]):
            super().__init__()
            self.nth_failures = dict(nth_failures)
            self.op_counts: dict[tuple[str, str], int] = {}

        def table(self, name: str):
            q = super().table(name)
            orig_execute = q.execute

            def _wrapped_execute():
                key = (q._table, q._op)
                self.op_counts[key] = self.op_counts.get(key, 0) + 1
                if self.nth_failures.get(key) == self.op_counts[key]:
                    raise APIError({"message": f"Injected nth failure on {key}", "code": "500"})
                return orig_execute()

            q.execute = _wrapped_execute  # type: ignore[method-assign]
            return q

    def _seed_nth(nth_failures: dict[tuple[str, str], int]) -> _NthFailDB:
        db = _NthFailDB(nth_failures)
        db.tables["clients"].append(
            {"id": str(cid), "business_id": str(biz_id), "status": "inactive", "portal_user_id": str(portal_id), "deleted_at": None}
        )
        db.tables["business_members"].append(
            {"id": str(uuid4()), "business_id": str(biz_id), "user_id": str(portal_id), "role": "client", "status": "active"}
        )
        db.tables["business_invitations"].append(
            {"id": inv_id, "business_id": str(biz_id), "email": "p@c.ai", "role": "client", "client_id": str(cid), "status": "pending", "expires_at": "2028-01-01T00:00:00+00:00"}
        )
        db.tables["client_assignments"].append(
            {"id": asg_id, "business_id": str(biz_id), "client_id": str(cid), "user_id": str(emp_id), "assigned_by": str(emp_id), "created_at": "2026-01-01T00:00:00+00:00"}
        )
        return db

    # 2. Failure during BOTH cleanup (client_assignments.delete #1) AND link rollback (business_members.update #2):
    #    leaves client fail-closed (archived) and recovers cleanly on retry!
    db_rb_fail = _seed_nth({("client_assignments", "delete"): 1, ("business_members", "update"): 2})
    repo_rb_fail = _supabase_repo(db_rb_fail)
    with pytest.raises(HTTPException) as exc:
        repo_rb_fail.archive_client(biz_id, cid)
    assert exc.value.status_code == 502
    assert db_rb_fail.op_counts[("business_members", "update")] == 2
    assert db_rb_fail.tables["clients"][0]["deleted_at"] is not None
    assert db_rb_fail.tables["clients"][0]["status"] == "archived"

    recovered = repo_rb_fail.archive_client(biz_id, cid)
    assert recovered is not None
    assert db_rb_fail.tables["business_invitations"][0]["status"] == "revoked"
    assert db_rb_fail.tables["client_assignments"] == []
    assert db_rb_fail.tables["business_members"][0]["status"] == "suspended"
    assert repo_rb_fail.archive_client(biz_id, cid) is None

    # 3. Failure in final clients.update (#2, during rollback) also stays fail-closed and recovers on retry!
    db_cli_rb_fail = _seed_nth({("client_assignments", "delete"): 1, ("clients", "update"): 2})
    repo_cli_rb_fail = _supabase_repo(db_cli_rb_fail)
    with pytest.raises(HTTPException) as exc2:
        repo_cli_rb_fail.archive_client(biz_id, cid)
    assert exc2.value.status_code == 502
    assert db_cli_rb_fail.op_counts[("clients", "update")] == 2
    assert db_cli_rb_fail.tables["clients"][0]["deleted_at"] is not None
    recovered2 = repo_cli_rb_fail.archive_client(biz_id, cid)
    assert recovered2 is not None
    assert db_cli_rb_fail.tables["client_assignments"] == []
    assert db_cli_rb_fail.tables["business_invitations"][0]["status"] == "revoked"
    assert db_cli_rb_fail.tables["business_members"][0]["status"] == "suspended"


def test_invitation_status_filtering_over_http(api_env) -> None:
    client, _, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)

    inv_p1 = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(env["o1"], env["b1"]),
        json={"email": "p1@agency.ai", "role": "employee"},
    ).json()
    inv_p2 = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(env["o1"], env["b1"]),
        json={"email": "p2@agency.ai", "role": "employee"},
    ).json()
    assert client.post(
        f"/api/v1/businesses/current/invitations/{inv_p2['id']}/revoke",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 200

    res_pending = client.get(
        "/api/v1/businesses/current/invitations?status=pending",
        headers=_headers(env["o1"], env["b1"]),
    )
    assert res_pending.status_code == 200
    assert [i["id"] for i in res_pending.json()] == [inv_p1["id"]]
    assert all("token_hash" not in i and i["invite_token"] is None for i in res_pending.json())

    res_revoked = client.get(
        "/api/v1/businesses/current/invitations?status=revoked",
        headers=_headers(env["o1"], env["b1"]),
    )
    assert res_revoked.status_code == 200
    assert [i["id"] for i in res_revoked.json()] == [inv_p2["id"]]

    res_accepted = client.get(
        "/api/v1/businesses/current/invitations?status=accepted",
        headers=_headers(env["o1"], env["b1"]),
    )
    assert res_accepted.status_code == 200
    assert len(res_accepted.json()) == 2

    res_expired = client.get(
        "/api/v1/businesses/current/invitations?status=expired",
        headers=_headers(env["o1"], env["b1"]),
    )
    assert res_expired.status_code == 200
    assert res_expired.json() == []

    assert client.get(
        "/api/v1/businesses/current/invitations?status=invalid",
        headers=_headers(env["o1"], env["b1"]),
    ).status_code == 422


def test_dashboard_over_1000_clients_deterministic_pagination_and_chunking() -> None:
    biz_id, owner_id, emp_id = uuid4(), uuid4(), uuid4()
    db = _StatefulPostgrestDB()
    # Simulate PostgREST's 1,000-row hard page limit to ensure pagination never drops rows.
    db.max_page_size = 1000
    now = datetime.now(timezone.utc)
    db.tables["businesses"].append(
        {
            "id": str(biz_id),
            "name": "Scale Agency",
            "slug": "scale-1",
            "industry": None,
            "hindsight_bank_id": f"biz_{biz_id}",
            "bank_status": "ready",
            "retention_days": 365,
            "created_by": str(owner_id),
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
    )

    # Seed 1,500 clients: 1,250 active + 150 inactive + 100 archived, shuffled!
    all_clients = []
    active_ids = []
    for idx in range(1500):
        cid = str(uuid4())
        if idx < 1250:
            st, d_at = "active", None
            active_ids.append(cid)
        elif idx < 1400:
            st, d_at = "inactive", None
        else:
            st, d_at = "archived", now.isoformat()
        all_clients.append({"id": cid, "business_id": str(biz_id), "status": st, "deleted_at": d_at})

    random.Random(42).shuffle(all_clients)
    db.tables["clients"].extend(all_clients)

    # Assign 250 active clients (>100 batch size!) to employee to test chunking + global merge.
    assigned_active = active_ids[:250]
    for cid in assigned_active:
        db.tables["client_assignments"].append(
            {"id": str(uuid4()), "business_id": str(biz_id), "client_id": cid, "user_id": str(emp_id)}
        )

    # Spread 30 interactions, 45 commitments, and 50 memory audits across multiple 100-client chunks!
    for idx in range(30):
        cid = assigned_active[(idx * 9) % 250]
        db.tables["interactions"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": cid,
                "source_type": "manual",
                "channel": "notes",
                "title": f"Int {idx}",
                "occurred_at": (now - timedelta(minutes=idx)).isoformat(),
            }
        )
    for idx in range(45):
        cid = assigned_active[(idx * 7) % 250]
        st = "awaiting_approval" if idx < 20 else "pending"
        db.tables["commitments"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": cid,
                "title": f"Com {idx}",
                "commitment_type": "follow_up",
                "status": st,
                "requires_approval": idx < 20,
                "due_date": (now + timedelta(days=idx + 1)).isoformat(),
            }
        )
    for idx in range(50):
        cid = assigned_active[(idx * 11) % 250]
        op = "retain" if idx < 30 else ("recall" if idx < 45 else "reflect")
        st = "failed" if idx >= 45 else "success"
        db.tables["memory_audit"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": cid,
                "actor_user_id": str(owner_id),
                "operation": op,
                "hindsight_bank_id": f"biz_{biz_id}",
                "status": st,
                "created_at": (now - timedelta(seconds=idx)).isoformat(),
            }
        )

    repo = _supabase_repo(db)
    owner_ctx = WorkspaceContext(
        user_id=owner_id,
        email="o@scale.ai",
        full_name="Owner",
        business_id=biz_id,
        business_name="Scale Agency",
        hindsight_bank_id=f"biz_{biz_id}",
        role="owner",
    )
    emp_ctx = WorkspaceContext(
        user_id=emp_id,
        email="e@scale.ai",
        full_name="Emp",
        business_id=biz_id,
        business_name="Scale Agency",
        hindsight_bank_id=f"biz_{biz_id}",
        role="employee",
    )

    ov_owner = repo.get_dashboard_overview(owner_ctx)
    assert ov_owner.clients.model_dump() == {"total": 1400, "active": 1250, "inactive": 150, "archived": 100}
    assert ov_owner.recent_interactions_count == 30
    assert ov_owner.pending_commitments_count == 45
    assert ov_owner.awaiting_approval_count == 20
    assert ov_owner.memory.total_events == 50
    assert ov_owner.memory.retained == 30
    assert ov_owner.memory.recalled == 15
    assert ov_owner.memory.failed == 5
    # Verify deterministic .order("id") applied to client pagination queries and chunk size <= 100!
    assert any(("id", False) in order_spec for order_spec in db.order_history["clients"])
    assert db.max_in_batch <= 100

    ov_emp = repo.get_dashboard_overview(emp_ctx)
    assert ov_emp.clients.model_dump() == {"total": 250, "active": 250, "inactive": 0, "archived": 0}
    assert ov_emp.recent_interactions_count == 30
    assert [i.title for i in ov_emp.recent_interactions] == [f"Int {idx}" for idx in range(10)]
    assert ov_emp.pending_commitments_count == 45
    assert ov_emp.awaiting_approval_count == 20
    assert [c.title for c in ov_emp.upcoming_commitments] == [f"Com {idx}" for idx in range(10)]
    assert ov_emp.memory.total_events == 50
    assert len(ov_emp.memory.recent) == 10
    assert db.max_in_batch <= 100
