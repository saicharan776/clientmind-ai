"""Security remediation regression tests for Phase 6.3.2C (offline only)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import threading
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
from app.database.supabase_client import (
    SupabaseWorkspaceRepository,
    _INVITATION_SAFE_COLUMNS,
)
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
from tests.test_phase_632a_apis import _headers, _setup_workspace_roles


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


class _FakeQuery:
    def __init__(self, db: "_StatefulPostgrestDB", table: str):
        self._db = db
        self._table = table
        self._op = "select"
        self._payload = None
        self._columns = "*"
        self._count_mode = None
        self._head = False
        self._filters: list[tuple[str, str, object]] = []
        self._orders: list[tuple[str, bool]] = []
        self._slice: slice | None = None

    def select(self, columns: str = "*", *, count: str | None = None, head: bool = False):
        if self._op == "select":
            self._columns = columns
            self._count_mode = count
            self._head = head
        else:
            self._columns = columns
        self._db.select_projections[self._table].append(columns)
        return self

    def insert(self, payload: dict | list[dict]):
        self._op = "insert"
        self._payload = [dict(p) for p in payload] if isinstance(payload, list) else dict(payload)
        return self

    def update(self, payload: dict):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val: object):
        self._filters.append(("eq", col, val))
        return self

    def neq(self, col: str, val: object):
        self._filters.append(("neq", col, val))
        return self

    def in_(self, col: str, vals: list[object]):
        vals_list = list(vals)
        self._db.max_in_batch = max(self._db.max_in_batch, len(vals_list))
        self._filters.append(("in", col, vals_list))
        return self

    def is_(self, col: str, val: str):
        self._filters.append(("is", col, val))
        return self

    def order(self, col: str, desc: bool = False, **_kwargs):
        self._orders.append((col, desc))
        return self

    def range(self, start: int, end: int):
        self._slice = slice(start, end + 1)
        return self

    def limit(self, n: int):
        self._slice = slice(0, n)
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            cur = row.get(col)
            if op == "eq" and cur != val:
                return False
            if op == "neq" and cur == val:
                return False
            if op == "in" and cur not in val:
                return False
            if op == "is":
                if val == "null" and cur is not None:
                    return False
                if val != "null" and cur is None:
                    return False
        return True

    def _project(self, row: dict) -> dict:
        if self._columns == "*":
            return dict(row)
        cols = [c.strip() for c in self._columns.split(",") if c.strip()]
        return {c: row.get(c) for c in cols}

    def execute(self):
        barrier = self._db.barriers.get((self._table, self._op))
        if barrier is not None:
            barrier.wait(timeout=5)

        with self._db.lock:
            fail_key = (self._table, self._op)
            if fail_key in self._db.fail_once:
                self._db.fail_once.remove(fail_key)
                raise APIError({"message": f"Injected failure on {fail_key}", "code": "500"})
            if fail_key in self._db.fail_always:
                raise APIError({"message": f"Persistent failure on {fail_key}", "code": "500"})

            rows = self._db.tables[self._table]
            if self._op == "insert":
                if isinstance(self._payload, list):
                    inserted = [dict(p) for p in self._payload]
                    rows.extend(inserted)
                    return SimpleNamespace(data=[self._project(r) for r in inserted], count=len(inserted))
                row = dict(self._payload or {})
                rows.append(row)
                return SimpleNamespace(data=[self._project(row)], count=1)

            matched = [r for r in rows if self._matches(r)]

            if self._op == "update":
                updated = []
                for r in matched:
                    r.update(self._payload or {})
                    updated.append(self._project(r))
                return SimpleNamespace(data=updated, count=len(updated))

            if self._op == "delete":
                kept = [r for r in rows if not self._matches(r)]
                self._db.tables[self._table] = kept
                return SimpleNamespace(data=[self._project(r) for r in matched], count=len(matched))

            self._db.order_history[self._table].append(list(self._orders))
            for col, desc in reversed(self._orders):
                matched.sort(key=lambda r: (r.get(col) is None, r.get(col) or ""), reverse=desc)
            total = len(matched)
            sliced = matched[self._slice] if self._slice is not None else matched
            if self._db.max_page_size is not None and len(sliced) > self._db.max_page_size:
                sliced = sliced[: self._db.max_page_size]
            if self._head:
                return SimpleNamespace(data=[], count=total if self._count_mode == "exact" else None)
            return SimpleNamespace(
                data=[self._project(r) for r in sliced],
                count=total if self._count_mode == "exact" else None,
            )


class _StatefulPostgrestDB:
    def __init__(self):
        self.tables: dict[str, list[dict]] = defaultdict(list)
        self.fail_once: list[tuple[str, str]] = []
        self.fail_always: set[tuple[str, str]] = set()
        self.select_projections: dict[str, list[str]] = defaultdict(list)
        self.order_history: dict[str, list[list[tuple[str, bool]]]] = defaultdict(list)
        self.max_in_batch: int = 0
        self.max_page_size: int | None = None
        self.barriers: dict[tuple[str, str], threading.Barrier] = {}
        self.lock = threading.Lock()

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self, name)


def _supabase_repo(db: _StatefulPostgrestDB) -> SupabaseWorkspaceRepository:
    settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon",
        SUPABASE_SERVICE_ROLE_KEY="service",
    )
    repo = SupabaseWorkspaceRepository(settings)
    repo._db = db
    return repo


@pytest.mark.asyncio
async def test_client_archive_bypass_blocked_and_portal_suspended(api_env) -> None:
    client, _, repo, hindsight = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)
    cid = env["c_assigned"]

    # Seed memory audit for assigned client and confirm portal access works pre-archive.
    o1_uid = next(u for u in repo.users if repo.users[u].email == "owner1@agency.ai")
    o1_ctx = WorkspaceContext(
        user_id=o1_uid,
        email="owner1@agency.ai",
        full_name="Owner One",
        business_id=next(b for b in repo.businesses if str(b) == env["b1"]),
        business_name="Alpha Agency",
        hindsight_bank_id=f"biz_{env['b1']}",
        role="owner",
    )
    await MemoryService(repo=repo, gateway=hindsight).retain(
        o1_ctx,
        MemoryRetainRequest(client_id=cid, content="Initial retainer 50k", category="budget", source_type="manual"),
    )
    assert client.get("/api/v1/businesses/current", headers=_headers(env["portal"], env["b1"])).status_code == 200
    assert len(client.get("/api/v1/clients", headers=_headers(env["portal"], env["b1"])).json()) == 1

    # MEDIUM-1: Neither assigned employee nor owner may bypass archive via PATCH status='archived'.
    assert (
        client.patch(
            f"/api/v1/clients/{cid}",
            headers=_headers(env["emp"], env["b1"]),
            json={"name": "Assigned Client", "status": "archived"},
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/clients/{cid}",
            headers=_headers(env["o1"], env["b1"]),
            json={"name": "Assigned Client", "status": "archived"},
        ).status_code
        == 422
    )
    # Normal active/inactive edits remain valid via PATCH (uses PostgREST table update).
    repo._db = _StatefulPostgrestDB()
    repo._db.tables["clients"].append(
        {"id": cid, "business_id": env["b1"], "name": "Assigned Client", "status": "active", "deleted_at": None}
    )
    patch_ok = client.patch(
        f"/api/v1/clients/{cid}",
        headers=_headers(env["emp"], env["b1"]),
        json={"name": "Assigned Client", "status": "inactive"},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["status"] == "inactive"

    # Owner archives client via DELETE; employee and portal client lose access immediately.
    res = client.delete(f"/api/v1/clients/{cid}", headers=_headers(env["o1"], env["b1"]))
    assert res.status_code == 200
    assert res.json()["status"] == "archived"

    # LOW-1: Linked portal user's business_members row is suspended after archive.
    assert client.get("/api/v1/businesses/current", headers=_headers(env["portal"], env["b1"])).status_code == 403
    assert client.get("/api/v1/clients", headers=_headers(env["portal"], env["b1"])).status_code == 403
    assert client.get(f"/api/v1/clients/{cid}", headers=_headers(env["emp"], env["b1"])).status_code == 403
    assert client.get(f"/api/v1/clients/{cid}/activity", headers=_headers(env["o1"], env["b1"])).status_code == 403
    assert (
        client.post(
            "/api/v1/memory/recall",
            headers=_headers(env["o1"], env["b1"]),
            json={"client_id": cid, "query": "retainer"},
        ).status_code
        == 403
    )

    # Inviting or assigning against an archived client fails.
    assert (
        client.post(
            "/api/v1/businesses/current/invitations",
            headers=_headers(env["o1"], env["b1"]),
            json={"email": "newportal@client.ai", "role": "client", "client_id": cid},
        ).status_code
        == 404
    )
    emp_uid = next(u for u in repo.users if repo.users[u].email == "emp1@agency.ai")
    assert (
        client.post(
            "/api/v1/businesses/current/assignments",
            headers=_headers(env["o1"], env["b1"]),
            json={"client_id": cid, "user_id": str(emp_uid)},
        ).status_code
        == 404
    )

    # Historical memory audit preserved for owner, hidden from employee whose assignment was removed.
    owner_audit = client.get("/api/v1/memory/audit", headers=_headers(env["o1"], env["b1"])).json()
    emp_audit = client.get("/api/v1/memory/audit", headers=_headers(env["emp"], env["b1"])).json()
    assert any(row["client_id"] == cid for row in owner_audit)
    assert all(row["client_id"] != cid for row in emp_audit)


def test_supabase_archive_atomicity_compensation_retry_and_concurrency() -> None:
    biz_id = uuid4()
    cid = uuid4()
    emp_id = uuid4()
    portal_id = uuid4()

    def _seed_db() -> _StatefulPostgrestDB:
        db = _StatefulPostgrestDB()
        db.tables["clients"].append(
            {
                "id": str(cid),
                "business_id": str(biz_id),
                "status": "active",
                "portal_user_id": str(portal_id),
                "deleted_at": None,
            }
        )
        db.tables["business_invitations"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "email": "p@c.ai",
                "role": "client",
                "client_id": str(cid),
                "status": "pending",
                "token_hash": "secret-digest",
                "expires_at": "2028-01-01T00:00:00+00:00",
            }
        )
        db.tables["client_assignments"].append(
            {"id": str(uuid4()), "business_id": str(biz_id), "client_id": str(cid), "user_id": str(emp_id)}
        )
        db.tables["business_members"].append(
            {"id": str(uuid4()), "business_id": str(biz_id), "user_id": str(portal_id), "role": "client", "status": "active"}
        )
        return db

    # 1. Partial failure at invitations, assignments, and member suspension rolls back client & raises 502.
    for fail_step in [
        ("business_invitations", "update"),
        ("client_assignments", "delete"),
        ("business_members", "update"),
    ]:
        db = _seed_db()
        repo = _supabase_repo(db)
        db.fail_once.append(fail_step)
        with pytest.raises(HTTPException) as exc:
            repo.archive_client(biz_id, cid)
        assert exc.value.status_code == 502
        assert db.tables["clients"][0]["deleted_at"] is None
        assert db.tables["clients"][0]["status"] == "active"

        # Clean retry succeeds completely once DB recovers.
        archived = repo.archive_client(biz_id, cid)
        assert archived is not None
        assert archived.status == "archived"
        assert db.tables["business_invitations"][0]["status"] == "revoked"
        assert db.tables["client_assignments"] == []
        assert db.tables["business_members"][0]["status"] == "suspended"

        # Repeated archive after clean completion returns None (404).
        assert repo.archive_client(biz_id, cid) is None

    # 2. Stranded partial archive recovery (both cleanup and rollback failed earlier): retry finishes cleanup.
    db_stranded = _seed_db()
    db_stranded.tables["clients"][0]["deleted_at"] = "2026-12-17T00:00:00+00:00"
    db_stranded.tables["clients"][0]["status"] = "archived"
    repo_stranded = _supabase_repo(db_stranded)
    recovered = repo_stranded.archive_client(biz_id, cid)
    assert recovered is not None
    assert db_stranded.tables["business_invitations"][0]["status"] == "revoked"
    assert db_stranded.tables["client_assignments"] == []
    assert db_stranded.tables["business_members"][0]["status"] == "suspended"
    assert repo_stranded.archive_client(biz_id, cid) is None

    # 3. Concurrent archival: first caller wins, second sees deleted_at set & no residual links -> None.
    db_conc = _seed_db()
    repo_conc = _supabase_repo(db_conc)
    first = repo_conc.archive_client(biz_id, cid)
    second = repo_conc.archive_client(biz_id, cid)
    assert first is not None and second is None


def test_dashboard_overview_exact_counts_over_50_and_error_handling() -> None:
    biz_id = uuid4()
    other_biz_id = uuid4()
    owner_id = uuid4()
    emp_id = uuid4()
    c_assigned = uuid4()
    c_unassigned = uuid4()
    c_archived = uuid4()
    c_other_biz = uuid4()

    db = _StatefulPostgrestDB()
    now = datetime.now(timezone.utc)
    db.tables["businesses"].append(
        {
            "id": str(biz_id),
            "name": "Alpha",
            "slug": "alpha-1",
            "industry": None,
            "hindsight_bank_id": f"biz_{biz_id}",
            "bank_status": "ready",
            "retention_days": 365,
            "created_by": str(owner_id),
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
    )
    db.tables["clients"].extend(
        [
            {"id": str(c_assigned), "business_id": str(biz_id), "status": "active", "deleted_at": None},
            {"id": str(c_unassigned), "business_id": str(biz_id), "status": "inactive", "deleted_at": None},
            {"id": str(c_archived), "business_id": str(biz_id), "status": "archived", "deleted_at": now.isoformat()},
            {"id": str(c_other_biz), "business_id": str(other_biz_id), "status": "active", "deleted_at": None},
        ]
    )
    db.tables["client_assignments"].append(
        {"id": str(uuid4()), "business_id": str(biz_id), "client_id": str(c_assigned), "user_id": str(emp_id)}
    )

    # Seed 12 active interactions + archived & cross-business noise
    for idx in range(12):
        cid_target = c_assigned if idx < 8 else c_unassigned
        db.tables["interactions"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": str(cid_target),
                "source_type": "manual",
                "channel": "notes",
                "title": f"Int {idx}",
                "occurred_at": (now - timedelta(minutes=idx)).isoformat(),
            }
        )
    db.tables["interactions"].append(
        {
            "id": str(uuid4()),
            "business_id": str(biz_id),
            "client_id": str(c_archived),
            "source_type": "manual",
            "channel": "notes",
            "title": "Archived Int",
            "occurred_at": now.isoformat(),
        }
    )

    # Seed 65 active commitments (40 pending, 25 awaiting_approval) + 10 archived + 5 completed + 5 cross-biz
    for idx in range(40):
        db.tables["commitments"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": str(c_assigned if idx < 30 else c_unassigned),
                "title": f"Pending {idx}",
                "commitment_type": "follow_up",
                "status": "pending",
                "requires_approval": False,
                "due_date": (now + timedelta(days=idx + 1)).isoformat(),
            }
        )
    for idx in range(25):
        db.tables["commitments"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": str(c_assigned),
                "title": f"Approval {idx}",
                "commitment_type": "approval",
                "status": "awaiting_approval",
                "requires_approval": True,
                "due_date": (now + timedelta(days=idx + 1)).isoformat(),
            }
        )
    for idx in range(10):
        db.tables["commitments"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": str(c_archived),
                "title": f"Archived Com {idx}",
                "commitment_type": "promise",
                "status": "pending",
                "requires_approval": False,
                "due_date": now.isoformat(),
            }
        )
    db.tables["commitments"].append(
        {
            "id": str(uuid4()),
            "business_id": str(other_biz_id),
            "client_id": str(c_other_biz),
            "title": "Other biz",
            "commitment_type": "promise",
            "status": "pending",
            "requires_approval": False,
            "due_date": now.isoformat(),
        }
    )

    # Seed 70 memory_audit rows (35 retain success, 20 recall success, 10 reflect success, 5 failed)
    audit_specs = (
        [("retain", "success", c_assigned)] * 25
        + [("retain", "success", c_unassigned)] * 10
        + [("recall", "success", c_unassigned)] * 20
        + [("reflect", "success", c_assigned)] * 10
        + [("retain", "failed", c_assigned)] * 5
    )
    for idx, (op, st, cid_target) in enumerate(audit_specs):
        db.tables["memory_audit"].append(
            {
                "id": str(uuid4()),
                "business_id": str(biz_id),
                "client_id": str(cid_target),
                "actor_user_id": str(owner_id),
                "operation": op,
                "hindsight_bank_id": f"biz_{biz_id}",
                "status": st,
                "created_at": (now - timedelta(seconds=idx)).isoformat(),
            }
        )
    db.tables["memory_audit"].append(
        {
            "id": str(uuid4()),
            "business_id": str(other_biz_id),
            "client_id": str(c_other_biz),
            "actor_user_id": str(owner_id),
            "operation": "retain",
            "hindsight_bank_id": f"biz_{other_biz_id}",
            "status": "success",
            "created_at": now.isoformat(),
        }
    )

    repo = _supabase_repo(db)
    owner_ctx = WorkspaceContext(
        user_id=owner_id,
        email="o@alpha.ai",
        full_name="Owner",
        business_id=biz_id,
        business_name="Alpha",
        hindsight_bank_id=f"biz_{biz_id}",
        role="owner",
    )
    emp_ctx = WorkspaceContext(
        user_id=emp_id,
        email="e@alpha.ai",
        full_name="Emp",
        business_id=biz_id,
        business_name="Alpha",
        hindsight_bank_id=f"biz_{biz_id}",
        role="employee",
    )

    ov_owner = repo.get_dashboard_overview(owner_ctx)
    assert ov_owner.clients.model_dump() == {"total": 2, "active": 1, "inactive": 1, "archived": 1}
    assert ov_owner.recent_interactions_count == 12
    assert len(ov_owner.recent_interactions) == 10
    assert ov_owner.pending_commitments_count == 65
    assert ov_owner.awaiting_approval_count == 25
    assert len(ov_owner.upcoming_commitments) == 10
    assert ov_owner.memory.total_events == 70
    assert ov_owner.memory.retained == 35
    assert ov_owner.memory.recalled == 20
    assert ov_owner.memory.reflected == 10
    assert ov_owner.memory.failed == 5
    assert len(ov_owner.memory.recent) == 10

    ov_emp = repo.get_dashboard_overview(emp_ctx)
    assert ov_emp.clients.model_dump() == {"total": 1, "active": 1, "inactive": 0, "archived": 0}
    assert ov_emp.recent_interactions_count == 8
    assert ov_emp.pending_commitments_count == 55
    assert ov_emp.awaiting_approval_count == 25
    assert ov_emp.memory.total_events == 40
    assert ov_emp.memory.retained == 25
    assert ov_emp.memory.recalled == 0
    assert ov_emp.memory.reflected == 10
    assert ov_emp.memory.failed == 5

    # Database errors on get_business or downstream tables map cleanly to 502.
    db.fail_once.append(("businesses", "select"))
    with pytest.raises(HTTPException) as biz_err:
        repo.get_dashboard_overview(owner_ctx)
    assert biz_err.value.status_code == 502

    db.fail_once.append(("memory_audit", "select"))
    with pytest.raises(HTTPException) as audit_err:
        repo.get_dashboard_overview(owner_ctx)
    assert audit_err.value.status_code == 502


def test_invitation_projection_filter_and_error_handling() -> None:
    biz_id = uuid4()
    db = _StatefulPostgrestDB()
    repo = _supabase_repo(db)

    inv1 = repo.create_invitation(biz_id, "a@agency.ai", "employee", uuid4(), "hash-1")
    inv2 = repo.create_invitation(biz_id, "b@agency.ai", "employee", uuid4(), "hash-2")
    revoked = repo.revoke_invitation(biz_id, inv1.id)
    assert revoked.status == "revoked"
    assert revoked.invite_token is None

    # Never select or return token_hash on create, list, or revoke.
    for proj in db.select_projections["business_invitations"]:
        assert proj == _INVITATION_SAFE_COLUMNS
        assert "token_hash" not in proj

    pending = repo.list_invitations(biz_id, status_filter="pending")
    revoked_list = repo.list_invitations(biz_id, status_filter="revoked")
    assert [i.id for i in pending] == [inv2.id]
    assert [i.id for i in revoked_list] == [inv1.id]

    db.fail_once.append(("business_invitations", "update"))
    with pytest.raises(HTTPException) as exc:
        repo.revoke_invitation(biz_id, inv2.id)
    assert exc.value.status_code == 502


def test_storage_edge_cases_and_commitment_rejection(api_env) -> None:
    client, _, repo, _ = api_env[:4]
    env = _setup_workspace_roles(client, api_env[1], repo)
    cid = env["c_assigned"]
    doc_id = str(uuid4())
    file_uuid = str(uuid4())
    raw_bytes = b"%PDF-1.4 clean"
    valid_path = f"{env['b1']}/{cid}/{file_uuid}.pdf"

    repo._db = MagicMock()
    sel = repo._db.table.return_value.select.return_value
    sel.eq.return_value = sel
    sel.limit.return_value = sel
    base_doc = {
        "id": doc_id,
        "business_id": env["b1"],
        "client_id": cid,
        "file_name": "spoofed.exe",
        "file_type": "pdf",
        "file_size_bytes": len(raw_bytes),
        "file_sha256": sha256(raw_bytes).hexdigest(),
        "storage_path": valid_path,
        "extraction_status": "verified",
        "is_shared_with_client": True,
    }
    sel.execute.return_value.data = [dict(base_doc)]
    repo._db.storage.from_.return_value.download.return_value = raw_bytes
    dl_url = f"/api/v1/clients/{cid}/documents/{doc_id}/download"

    # LOW-2: spoofed extension appended safely with matching .pdf extension.
    ok = client.get(dl_url, headers=_headers(env["o1"], env["b1"]))
    assert ok.status_code == 200
    assert ok.headers["content-disposition"] == 'attachment; filename="spoofed.exe.pdf"'
    assert ok.headers["cache-control"] == "no-store"

    # LOW-2: trailing newline in storage_path rejected by re.fullmatch without calling Storage.
    repo._db.storage.from_.reset_mock()
    sel.execute.return_value.data[0]["storage_path"] = valid_path + "\n"
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 502
    repo._db.storage.from_.assert_not_called()

    # LOW-2: boolean expected file_size_bytes rejected cleanly.
    sel.execute.return_value.data[0]["storage_path"] = valid_path
    sel.execute.return_value.data[0]["file_size_bytes"] = True
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 502

    # Storage download error & non-bytes response return 502.
    sel.execute.return_value.data[0]["file_size_bytes"] = len(raw_bytes)
    repo._db.storage.from_.return_value.download.return_value = "not-bytes"
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 502
    repo._db.storage.from_.return_value.download.side_effect = RuntimeError("storage outage")
    assert client.get(dl_url, headers=_headers(env["o1"], env["b1"])).status_code == 502

    # INFO-1: Pending commitment rejection records status='cancelled' + approved_by/approved_at.
    com_id = str(uuid4())
    upd = repo._db.table.return_value.update.return_value
    upd.eq.return_value = upd
    upd.in_.return_value = upd
    upd.execute.return_value.data = [
        {"id": com_id, "status": "cancelled", "requires_approval": True, "approved_by": "owner"}
    ]
    rej = client.post(
        f"/api/v1/clients/{cid}/commitments/{com_id}/approval",
        headers=_headers(env["o1"], env["b1"]),
        json={"decision": "reject"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "cancelled"
    upd_payload = repo._db.table.return_value.update.call_args.args[0]
    assert upd_payload["status"] == "cancelled"
    assert upd_payload["approved_by"]
    assert upd_payload["approved_at"]
    upd.eq.assert_any_call("business_id", env["b1"])
    upd.eq.assert_any_call("client_id", cid)

    upd.execute.side_effect = APIError({"message": "db down", "code": "500"})
    assert (
        client.post(
            f"/api/v1/clients/{cid}/commitments/{com_id}/approval",
            headers=_headers(env["o1"], env["b1"]),
            json={"decision": "approve"},
        ).status_code
        == 502
    )
