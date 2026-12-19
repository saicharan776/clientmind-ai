from datetime import datetime, timezone
from uuid import UUID, uuid4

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
def portal_env():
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


def test_independent_client_onboarding_and_strict_portal_allowlist_isolation(portal_env) -> None:
    client, auth, repo = portal_env
    founder = register_and_approve_workspace(
        client,
        auth,
        repo,
        email="owner@studio.io",
        password="Password123!",
        full_name="Studio Owner",
        business_name="Studio Alpha",
    )
    biz_id = founder["workspace"]["business_id"]
    biz_slug = founder["workspace"]["business_slug"]
    owner_headers = {"Authorization": f"Bearer {founder['access_token']}", "X-Business-Id": biz_id}

    # Create Client A (with confidential internal notes) and Client B
    c_a = client.post(
        "/api/v1/clients",
        headers=owner_headers,
        json={"name": "Alice Client", "company_name": "Alpha Goods", "notes": "INTERNAL MARGIN RISK SECRET"},
    ).json()
    c_b = client.post(
        "/api/v1/clients",
        headers=owner_headers,
        json={"name": "Bob Other", "company_name": "Beta Retail", "notes": "OTHER CLIENT SECRET"},
    ).json()

    now = datetime.now(timezone.utc)
    # Seed internal + shared interactions, commitments, documents for Client A & Client B
    repo.interactions.extend(
        [
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "channel": "notes",
                "title": "Internal Staff Pricing Discussion",
                "content": "DO NOT SHARE INTERNAL COST",
                "occurred_at": now,
                "is_shared_with_client": False,
            },
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "channel": "meeting",
                "title": "Kickoff Summary",
                "content": "Shared kickoff roadmap accepted.",
                "occurred_at": now,
                "is_shared_with_client": True,
            },
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_b["id"]),
                "channel": "meeting",
                "title": "Client B Kickoff",
                "content": "Belongs strictly to Client B",
                "occurred_at": now,
                "is_shared_with_client": True,
            },
        ]
    )
    repo.documents.extend(
        [
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "file_name": "internal-brief.txt",
                "file_type": "txt",
                "extraction_status": "verified",
                "is_shared_with_client": False,
                "extracted_text": "SECRET INTERNAL STAFF BRIEF",
                "verified_at": now,
            },
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "file_name": "unverified-shared.txt",
                "file_type": "txt",
                "extraction_status": "extracted",
                "is_shared_with_client": True,
                "extracted_text": "UNVERIFIED DRAFT",
                "verified_at": None,
            },
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "file_name": "approved-proposal.txt",
                "file_type": "txt",
                "extraction_status": "verified",
                "is_shared_with_client": True,
                "extracted_text": "Approved deliverable schedule.",
                "verified_at": now,
            },
        ]
    )
    repo.commitments.extend(
        [
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "title": "Private Staff Prep",
                "status": "pending",
                "is_shared_with_client": False,
            },
            {
                "id": uuid4(),
                "business_id": UUID(biz_id),
                "client_id": UUID(c_a["id"]),
                "title": "Deliver Brand Wireframes",
                "status": "in_progress",
                "is_shared_with_client": True,
            },
        ]
    )

    # Independent Client registers & submits connection request by company slug
    reg = client.post(
        "/api/v1/auth/register-member",
        json={
            "email": "alice.portal@example.com",
            "password": "Password123!",
            "full_name": "Alice Portal",
            "company_slug": biz_slug,
            "kind": "client",
            "message": "Please connect me to Alpha Goods portal",
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["workspace"] is None
    alice_tok = reg.json()["access_token"]
    alice_headers = {"Authorization": f"Bearer {alice_tok}"}

    # /auth/me routes unconnected member to /connections
    me_before = client.get("/api/v1/auth/me", headers=alice_headers)
    assert me_before.status_code == 200
    assert me_before.json()["recommended_destination"] == "/connections"

    # Admin inspects connection requests; approving client without client_id fails (422)
    inbox = client.get("/api/v1/businesses/current/requests?state=pending", headers=owner_headers)
    assert inbox.status_code == 200
    req_id = inbox.json()[0]["id"]
    missing_client = client.post(
        f"/api/v1/businesses/current/requests/{req_id}/decision",
        headers=owner_headers,
        json={"decision": "approve"},
    )
    assert missing_client.status_code == 422

    # Admin links request cleanly to Client A
    approved = client.post(
        f"/api/v1/businesses/current/requests/{req_id}/decision",
        headers=owner_headers,
        json={"decision": "approve", "client_id": c_a["id"]},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["client_id"] == c_a["id"]

    # Now /auth/me routes Alice directly to /portal
    me_after = client.get("/api/v1/auth/me", headers=alice_headers)
    assert me_after.status_code == 200
    assert me_after.json()["recommended_destination"] == "/portal"

    # Alice loads /portal/overview -> ONLY shared/verified Client A data, zero internal leaks
    portal = client.get(
        "/api/v1/portal/overview",
        headers={**alice_headers, "X-Business-Id": biz_id},
    )
    assert portal.status_code == 200, portal.text
    pdata = portal.json()
    assert "notes" not in pdata["client"]
    assert pdata["client"]["id"] == c_a["id"]
    assert [i["title"] for i in pdata["shared_interactions"]] == ["Kickoff Summary"]
    assert [d["file_name"] for d in pdata["shared_documents"]] == ["approved-proposal.txt"]
    assert [c["title"] for c in pdata["shared_commitments"]] == ["Deliver Brand Wireframes"]
    raw_dump = portal.text
    assert "INTERNAL MARGIN RISK SECRET" not in raw_dump
    assert "DO NOT SHARE INTERNAL COST" not in raw_dump
    assert "SECRET INTERNAL STAFF BRIEF" not in raw_dump
    assert "UNVERIFIED DRAFT" not in raw_dump
    assert "Beta Retail" not in raw_dump

    # Alice submits portal feedback -> saved & appears in shared interactions
    fb = client.post(
        "/api/v1/portal/feedback",
        headers={**alice_headers, "X-Business-Id": biz_id},
        json={"category": "requirement", "title": "Add Mobile View", "content": "Please include tablet sizing."},
    )
    assert fb.status_code == 201, fb.text
    assert fb.json()["title"] == "Add Mobile View"

    # Staff cannot impersonate client portal feedback endpoint or access client-only routes
    staff_fb = client.post(
        "/api/v1/portal/feedback",
        headers=owner_headers,
        json={"category": "feedback", "title": "Fake", "content": "Should be denied"},
    )
    assert staff_fb.status_code == 403
    assert client.get("/api/v1/portal/overview", headers=owner_headers).status_code == 403
    # Client cannot access internal team or staff dashboard
    assert client.get("/api/v1/dashboard/overview", headers={**alice_headers, "X-Business-Id": biz_id}).status_code == 403
    assert client.get("/api/v1/businesses/current/members", headers={**alice_headers, "X-Business-Id": biz_id}).status_code == 403
