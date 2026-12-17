from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.deps import (
    get_auth_gateway,
    get_hindsight_gateway,
    get_optional_hindsight_gateway,
    get_workspace_repo,
)
from app.core.config import Settings, get_settings
from app.main import app
from tests.fakes import (
    FakeHindsightGateway,
    InMemoryAuthGateway,
    InMemoryWorkspaceRepository,
    TEST_JWT_SECRET,
    mint_test_jwt,
)


@pytest.fixture()
def memory_env():
    auth = InMemoryAuthGateway()
    repo = InMemoryWorkspaceRepository()
    hindsight = FakeHindsightGateway()
    test_settings = Settings(
        APP_ENV="test",
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_ANON_KEY="anon-test-key",
        SUPABASE_SERVICE_ROLE_KEY="service-test-key",
        SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
        HINDSIGHT_API_KEY="hsk-test-key",
        HINDSIGHT_BASE_URL="https://api.hindsight.vectorize.io",
    )

    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_auth_gateway] = lambda: auth
    app.dependency_overrides[get_workspace_repo] = lambda: repo
    app.dependency_overrides[get_hindsight_gateway] = lambda: hindsight
    app.dependency_overrides[get_optional_hindsight_gateway] = lambda: hindsight

    with TestClient(app) as client:
        yield client, auth, repo, hindsight

    app.dependency_overrides.clear()


def _headers(token: str, business_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if business_id:
        headers["X-Business-Id"] = business_id
    return headers


def test_business_registration_provisions_hindsight_bank_and_audits(memory_env) -> None:
    client, _, repo, hindsight = memory_env

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@nova.ai",
            "password": "Password123!",
            "full_name": "Nova Owner",
            "business_name": "Nova Agency",
            "industry": "Marketing",
        },
    )
    assert reg.status_code == 201
    biz_id = reg.json()["workspace"]["business_id"]
    bank_id = reg.json()["workspace"]["hindsight_bank_id"]
    assert bank_id == f"biz_{biz_id}"
    assert bank_id in hindsight.banks

    audits = [a for a in repo.memory_audits if a.operation == "create_bank"]
    assert len(audits) == 1
    assert audits[0].status == "success"
    assert audits[0].hindsight_bank_id == bank_id


def test_retain_recall_and_preference_evolution_reflect_flow(memory_env) -> None:
    client, _, repo, _ = memory_env

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@studio.ai",
            "password": "Password123!",
            "full_name": "Studio Owner",
            "business_name": "Design Studio",
        },
    ).json()
    token = reg["access_token"]
    biz_id = reg["workspace"]["business_id"]
    bank_id = reg["workspace"]["hindsight_bank_id"]

    c_res = client.post(
        "/api/v1/clients",
        headers=_headers(token, biz_id),
        json={"name": "Aarav Mehta"},
    ).json()
    client_id = c_res["id"]

    interaction_1 = str(uuid4())
    interaction_2 = str(uuid4())

    # 1. Retain initial budget & preference
    retain_1 = client.post(
        "/api/v1/memory/retain",
        headers=_headers(token, biz_id),
        json={
            "client_id": client_id,
            "content": "My website budget is ₹25,000. I prefer minimal designs.",
            "category": "budget",
            "source_type": "manual",
            "interaction_id": interaction_1,
            "occurred_at": "2026-10-01T10:00:00Z",
            "extra_tags": ["client:spoofed-other-id", "website-redesign"],
        },
    )
    assert retain_1.status_code == 200
    r1_body = retain_1.json()
    assert r1_body["bank_id"] == bank_id
    assert f"client:{client_id}" in r1_body["tags"]
    assert "client:spoofed-other-id" not in r1_body["tags"]
    assert "website-redesign" in r1_body["tags"]
    assert r1_body["metadata"]["interaction_id"] == interaction_1

    # 2. Recall budget & original preference
    recall_res = client.post(
        "/api/v1/memory/recall",
        headers=_headers(token, biz_id),
        json={
            "client_id": client_id,
            "query": "What is the client's budget?",
            "budget": "mid",
        },
    )
    assert recall_res.status_code == 200
    recall_body = recall_res.json()
    assert len(recall_body["results"]) == 1
    assert "25,000" in recall_body["results"][0]["text"]
    assert recall_body["results"][0]["interaction_id"] == interaction_1
    assert recall_body["results"][0]["source_type"] == "manual"

    # 3. Retain updated preference without overwriting historical context
    retain_2 = client.post(
        "/api/v1/memory/retain",
        headers=_headers(token, biz_id),
        json={
            "client_id": client_id,
            "content": "I want to change the design. I prefer a more professional appearance.",
            "category": "preference",
            "source_type": "manual",
            "interaction_id": interaction_2,
            "occurred_at": "2026-11-15T14:30:00Z",
        },
    )
    assert retain_2.status_code == 200

    # List memories shows both preserved interactions
    listed = client.get(
        f"/api/v1/clients/{client_id}/memories",
        headers=_headers(token, biz_id),
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 2

    # 4. Reflect across both interactions to trace preference evolution
    reflect_res = client.post(
        "/api/v1/memory/reflect",
        headers=_headers(token, biz_id),
        json={
            "client_id": client_id,
            "query": "What does this client currently prefer and what was their original preference?",
            "budget": "high",
        },
    )
    assert reflect_res.status_code == 200
    reflect_body = reflect_res.json()
    assert "minimal designs" in reflect_body["answer"]
    assert "professional appearance" in reflect_body["answer"]
    assert len(reflect_body["supporting_memories"]) == 2
    assert {m["interaction_id"] for m in reflect_body["supporting_memories"]} == {
        interaction_1,
        interaction_2,
    }

    # Verify audit trail captured create_bank, retain (x2), recall, list, reflect
    audit_res = client.get("/api/v1/memory/audit", headers=_headers(token, biz_id))
    assert audit_res.status_code == 200
    ops = [entry["operation"] for entry in audit_res.json()]
    assert "create_bank" in ops
    assert ops.count("retain") == 2
    assert "recall" in ops
    assert "reflect" in ops
    assert "list" in ops
    assert len(repo.memory_audits) >= 6


def test_employee_and_client_memory_permissions_enforced(memory_env) -> None:
    client, auth, repo, _ = memory_env

    owner_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@rbac-mem.com",
            "password": "Password123!",
            "full_name": "Owner",
            "business_name": "RBAC Agency",
        },
    ).json()
    owner_token = owner_reg["access_token"]
    biz_id = owner_reg["workspace"]["business_id"]

    c_assigned = client.post(
        "/api/v1/clients",
        headers=_headers(owner_token, biz_id),
        json={"name": "Assigned Client"},
    ).json()
    c_unassigned = client.post(
        "/api/v1/clients",
        headers=_headers(owner_token, biz_id),
        json={"name": "Unassigned Secret Client"},
    ).json()

    # Retain one internal memory and one shared portal memory for c_assigned, plus memory for c_unassigned
    assert (
        client.post(
            "/api/v1/memory/retain",
            headers=_headers(owner_token, biz_id),
            json={
                "client_id": c_assigned["id"],
                "content": "Internal margin strategy: keep 35% margin.",
                "category": "decision",
                "is_shared_with_client": False,
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/memory/retain",
            headers=_headers(owner_token, biz_id),
            json={
                "client_id": c_assigned["id"],
                "content": "Deliverable milestone 1 approved by client.",
                "category": "approval" if False else "decision",
                "is_shared_with_client": True,
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/memory/retain",
            headers=_headers(owner_token, biz_id),
            json={
                "client_id": c_unassigned["id"],
                "content": "Unassigned client budget is ₹90,000.",
                "category": "budget",
            },
        ).status_code
        == 200
    )

    # Onboard employee and assign ONLY to c_assigned
    emp_inv = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(owner_token, biz_id),
        json={"email": "emp@rbac-mem.com", "role": "employee"},
    ).json()
    emp_uid = auth.seed_user("emp@rbac-mem.com", "Password123!", "Emp")
    emp_token = mint_test_jwt(emp_uid, "emp@rbac-mem.com", "Emp")
    client.post(
        "/api/v1/businesses/invitations/accept",
        headers=_headers(emp_token),
        json={"token": emp_inv["invite_token"]},
    )
    client.post(
        "/api/v1/businesses/current/assignments",
        headers=_headers(owner_token, biz_id),
        json={"client_id": c_assigned["id"], "user_id": str(emp_uid)},
    )

    # Employee CAN recall assigned client memories
    emp_ok = client.post(
        "/api/v1/memory/recall",
        headers=_headers(emp_token, biz_id),
        json={"client_id": c_assigned["id"], "query": "milestone"},
    )
    assert emp_ok.status_code == 200

    # Employee CANNOT retain, recall, reflect, list, or view audit on unassigned client
    assert (
        client.post(
            "/api/v1/memory/retain",
            headers=_headers(emp_token, biz_id),
            json={"client_id": c_unassigned["id"], "content": "Unauthorized note"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/memory/recall",
            headers=_headers(emp_token, biz_id),
            json={"client_id": c_unassigned["id"], "query": "budget"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/memory/reflect",
            headers=_headers(emp_token, biz_id),
            json={"client_id": c_unassigned["id"], "query": "budget"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/clients/{c_unassigned['id']}/memories",
            headers=_headers(emp_token, biz_id),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/memory/audit?client_id={c_unassigned['id']}",
            headers=_headers(emp_token, biz_id),
        ).status_code
        == 403
    )

    # Denied attempts were logged in memory_audit
    denied_audits = [a for a in repo.memory_audits if a.status == "denied"]
    assert len(denied_audits) >= 4

    # Onboard portal client linked to c_assigned
    portal_inv = client.post(
        "/api/v1/businesses/current/invitations",
        headers=_headers(owner_token, biz_id),
        json={"email": "client@rbac-mem.com", "role": "client", "client_id": c_assigned["id"]},
    ).json()
    portal_uid = auth.seed_user("client@rbac-mem.com", "Password123!", "Client User")
    portal_token = mint_test_jwt(portal_uid, "client@rbac-mem.com", "Client User")
    client.post(
        "/api/v1/businesses/invitations/accept",
        headers=_headers(portal_token),
        json={"token": portal_inv["invite_token"]},
    )

    # Portal client sees ONLY portal_visible:true memories (never internal margin note)
    portal_list = client.get(
        f"/api/v1/clients/{c_assigned['id']}/memories",
        headers=_headers(portal_token, biz_id),
    )
    assert portal_list.status_code == 200
    texts = [item["text"] for item in portal_list.json()["items"]]
    assert any("Deliverable milestone 1" in t for t in texts)
    assert not any("Internal margin strategy" in t for t in texts)

    # Portal client cannot retain internal non-portal notes or access audit logs
    assert (
        client.post(
            "/api/v1/memory/retain",
            headers=_headers(portal_token, biz_id),
            json={
                "client_id": c_assigned["id"],
                "content": "Trying to write internal memory",
                "source_type": "manual",
                "is_shared_with_client": False,
            },
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/memory/audit", headers=_headers(portal_token, biz_id)).status_code
        == 403
    )


def test_cross_business_memory_access_is_denied(memory_env) -> None:
    client, _, _, hindsight = memory_env

    biz_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner-a@mem.io",
            "password": "Password123!",
            "full_name": "Owner A",
            "business_name": "Agency A",
        },
    ).json()
    biz_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner-b@mem.io",
            "password": "Password123!",
            "full_name": "Owner B",
            "business_name": "Agency B",
        },
    ).json()

    token_a = biz_a["access_token"]
    id_a = biz_a["workspace"]["business_id"]
    token_b = biz_b["access_token"]
    id_b = biz_b["workspace"]["business_id"]
    bank_b = biz_b["workspace"]["hindsight_bank_id"]

    client_b = client.post(
        "/api/v1/clients",
        headers=_headers(token_b, id_b),
        json={"name": "Business B VIP"},
    ).json()

    client.post(
        "/api/v1/memory/retain",
        headers=_headers(token_b, id_b),
        json={
            "client_id": client_b["id"],
            "content": "Confidential B2B merger budget ₹50,00,000",
            "category": "budget",
        },
    )

    # Business A owner attempts to retain/recall/reflect/list Business B's client
    assert (
        client.post(
            "/api/v1/memory/recall",
            headers=_headers(token_a, id_a),
            json={"client_id": client_b["id"], "query": "merger budget"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/memory/reflect",
            headers=_headers(token_a, id_a),
            json={"client_id": client_b["id"], "query": "budget"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/memory/retain",
            headers=_headers(token_a, id_a),
            json={"client_id": client_b["id"], "content": "Cross-tenant poison"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/clients/{client_b['id']}/memories",
            headers=_headers(token_a, id_a),
        ).status_code
        == 403
    )

    # Even attempting to pass Business B's X-Business-Id fails
    assert (
        client.post(
            "/api/v1/memory/recall",
            headers=_headers(token_a, id_b),
            json={"client_id": client_b["id"], "query": "merger budget"},
        ).status_code
        == 403
    )

    # Verify Business B's bank was never queried by Business A
    assert all(call["bank_id"] != bank_b for call in hindsight.last_recall_calls)
    assert all(call["bank_id"] != bank_b for call in hindsight.last_reflect_calls)


def test_hindsight_failure_records_failed_audit_and_returns_safe_502(memory_env) -> None:
    client, _, repo, hindsight = memory_env

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@outage.io",
            "password": "Password123!",
            "full_name": "Outage Owner",
            "business_name": "Outage Co",
        },
    ).json()
    token = reg["access_token"]
    biz_id = reg["workspace"]["business_id"]

    c = client.post(
        "/api/v1/clients",
        headers=_headers(token, biz_id),
        json={"name": "Test Client"},
    ).json()

    hindsight.should_fail = True
    res = client.post(
        "/api/v1/memory/recall",
        headers=_headers(token, biz_id),
        json={"client_id": c["id"], "query": "anything"},
    )
    assert res.status_code == 502
    assert "Simulated" not in res.json()["detail"]

    failed = [a for a in repo.memory_audits if a.status == "failed" and a.operation == "recall"]
    assert len(failed) == 1
    assert failed[0].error_message == "RuntimeError"
    assert "Simulated Hindsight recall error" not in failed[0].model_dump_json()
